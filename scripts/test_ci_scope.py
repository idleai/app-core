import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ci_scope
from ci_scope import BROWSERS, select


class ScopeTests(unittest.TestCase):
    def test_docs_retain_only_the_main_checks(self):
        plan = select(["README.md"])
        self.assertFalse(plan["windows_dependencies"])
        self.assertFalse(plan["native_bindings"])
        self.assertFalse(plan["consumers"])
        self.assertEqual(plan["browser"], [])

    def test_shared_dependency_changes_require_repository_checks(self):
        plan = select(["Cargo.lock"])
        self.assertTrue(plan["windows_dependencies"])
        self.assertTrue(plan["native_bindings"])
        self.assertFalse(plan["consumers"])
        self.assertEqual(plan["browser"], list(BROWSERS))

    def test_dependency_script_changes_keep_windows_validation(self):
        self.assertTrue(select(["scripts/release_dependencies.py"])["windows_dependencies"])

    def test_native_ffi_changes_select_native_checks(self):
        plan = select(["crates/app-core-bindings/src/ffi.rs"])
        self.assertTrue(plan["native_bindings"])
        self.assertFalse(plan["consumers"])

    def test_core_payload_changes_check_native_types_without_a_consumer_release(self):
        plan = select(["crates/app-core/src/history/model.rs"])
        self.assertFalse(plan["consumers"])
        self.assertTrue(plan["native_bindings"])

    def test_shared_web_components_run_all_browser_suites(self):
        self.assertEqual(select(["crates/web-ui/src/lib.rs"])["browser"], list(BROWSERS))

    def test_shared_geometry_runs_browser_suites(self):
        self.assertEqual(select(["crates/history-geometry/src/lib.rs"])["browser"], list(BROWSERS))

    def test_fixture_change_selects_one_browser_suite(self):
        self.assertEqual(select(["crates/web-ui/examples/sessions.rs"])["browser"], ["sessions"])

    def test_css_selects_every_fixture_that_copies_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            for suite in ("history", "navigation"):
                (root / f"scripts/build-{suite}.sh").write_text("cp crates/web-ui/assets/history.css out/\n")
            plan = select(["crates/web-ui/assets/history.css"], root=root)
            self.assertEqual(plan["browser"], ["history", "navigation"])

    def test_release_and_integration_runs_are_full(self):
        self.assertEqual(select([], full=True)["browser"], list(BROWSERS))

    def test_pr_defers_bindings_until_full_validation(self):
        paths = ["crates/app-core/src/history/model.rs"]
        quick = select(paths, quick=True)
        self.assertFalse(quick["native_bindings"])
        self.assertFalse(quick["consumers"])
        complete = select(paths, quick=True, full=True)
        self.assertTrue(complete["native_bindings"])
        self.assertFalse(complete["consumers"])

    def test_released_consumers_are_selected_only_when_requested(self):
        for paths, full in ((["Cargo.lock"], False), ([], True)):
            with self.subTest(paths=paths, full=full):
                self.assertFalse(select(paths, full=full)["consumers"])
                self.assertTrue(select(paths, full=full, check_consumers=True)["consumers"])

    def test_requested_consumer_selection_reaches_workflow_outputs(self):
        for requested in ("false", "true"):
            with self.subTest(requested=requested), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "outputs"
                with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "FULL_CI": "true",
                                             "BASE_SHA": "", "PR_CI": "false",
                                             "CHECK_RELEASED_CONSUMERS": requested}):
                    ci_scope.main()
                values = dict(line.split("=", 1) for line in output.read_text().splitlines())
                self.assertEqual(values["consumers"], requested)
                self.assertEqual(values["native_bindings"], "true")

    def test_consumer_opt_in_is_restricted_to_manual_workflows(self):
        workflow = (Path(__file__).resolve().parent.parent / ".github/workflows/ci.yml").read_text()
        dispatch = workflow.split("  workflow_dispatch:\n", 1)[1].split("  workflow_call:\n", 1)[0]
        consumer = dispatch.split("      check_consumers:\n", 1)[1]
        self.assertIn("        type: boolean\n        default: false\n", consumer)
        self.assertIn("CHECK_RELEASED_CONSUMERS: ${{ github.event_name == 'workflow_dispatch' && inputs.check_consumers }}", workflow)


class CheckScriptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        scripts = self.root / "scripts"
        scripts.mkdir()
        for name in ("lint.sh", "check.sh"):
            (scripts / name).write_text(Path(__file__).with_name(name).read_text())
        (scripts / "released-dependencies.sh").write_text("true\n")
        (scripts / "check-native-bindings.sh").write_text("echo bindings >> commands\n")
        for command in ("cargo", "cargo-deny", "python3"):
            stub = self.root / command
            stub.write_text('#!/bin/bash\ncmd="${0##*/} $*"\necho "$cmd" >> commands\n[[ $cmd != "$FAIL_ON" ]]\n')
            stub.chmod(0o755)

    def check(self, *args, fail_on="", status=0):
        log = self.root / "commands"
        log.write_text("")
        env = dict(os.environ, PATH=f"{self.root}{os.pathsep}{os.environ['PATH']}", FAIL_ON=fail_on,
                   IDLE_CHECK_NATIVE_BINDINGS="true")
        run = subprocess.run(["bash", "scripts/check.sh", *args], cwd=self.root, env=env,
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, status, run.stdout + run.stderr)
        return log.read_text().splitlines()

    def test_split_checks_cover_the_full_suite_once(self):
        native = self.check("--native")
        wasm = self.check("--wasm")
        self.assertCountEqual(self.check(), native + wasm)
        self.assertIn("cargo test --workspace --all-features --locked", native)
        self.assertIn("cargo build --workspace --locked", native)
        self.assertIn("bindings", native)
        self.assertFalse(any("wasm32" in command for command in native))
        self.assertEqual(wasm, [
            "cargo clippy --workspace --lib --all-features --locked --target wasm32-unknown-unknown -- -D warnings",
            "cargo build --workspace --locked --target wasm32-unknown-unknown",
        ])

    def test_reject_unknown_or_combined_modes(self):
        self.assertEqual(self.check("--unknown", status=2), [])
        self.assertEqual(self.check("--native", "--wasm", status=2), [])

    def test_failure_of_either_target_is_fatal(self):
        self.check("--native", fail_on="cargo build --workspace --locked", status=1)
        for command in self.check("--wasm"):
            self.check("--wasm", fail_on=command, status=1)


class NativeBindingsTests(unittest.TestCase):
    def run_smoke(self, fail):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scripts = root / "scripts"
            scripts.mkdir()
            name = "check-native-bindings.sh"
            (scripts / name).write_text(Path(__file__).with_name(name).read_text())
            (scripts / "build-bindings.sh").write_text(
                '[[ $FAIL != build ]] || exit 3\necho built >> generated\n')
            # Both processes must reach the barrier before either may finish.
            for path, check, peer in [(root / "swift", "swift", "kotlin"),
                                      (scripts / "smoke-kotlin.sh", "kotlin", "swift")]:
                path.write_text(f"""#!/bin/bash
set -eu
test -f generated
touch {check}.started
until test -f {peer}.started; do
    (( SECONDS < 5 )) || exit 5
    sleep 0.02
done
touch {check}.done
[[ $FAIL != {check} ]] || exit 4
""")
                path.chmod(0o755)
            env = dict(os.environ, PATH=f"{root}{os.pathsep}{os.environ['PATH']}", FAIL=fail)
            run = subprocess.run(["bash", scripts / name], cwd=root, env=env, timeout=10)
            if fail == "build":
                self.assertFalse((root / "swift.started").exists())
                self.assertFalse((root / "kotlin.started").exists())
            else:
                self.assertEqual((root / "generated").read_text(), "built\n")
                self.assertTrue((root / "swift.done").exists())
                self.assertTrue((root / "kotlin.done").exists())
            return run.returncode

    def test_single_generation_parallel_checks_and_failures(self):
        self.assertEqual(self.run_smoke(""), 0)
        self.assertEqual(self.run_smoke("build"), 3)
        for language in ("swift", "kotlin"):
            with self.subTest(language=language):
                self.assertEqual(self.run_smoke(language), 4)


if __name__ == "__main__":
    unittest.main()
