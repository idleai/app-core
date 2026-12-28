#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Idle Rust lint suite — the single canonical "done" check.
# ---------------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT"
if (( $# > 1 )) || [[ $# == 1 && $1 != --native && $1 != --wasm ]]; then
    echo "Usage: scripts/lint.sh [--native|--wasm]" >&2
    exit 2
fi
source scripts/released-dependencies.sh

# The standalone lint suite runs both targets. CI uses a separate Wasm job.
wasm_clippy=(cargo clippy --workspace --lib --all-features --locked --target wasm32-unknown-unknown -- -D warnings)
if [[ ${1:-} == --wasm ]]; then
    exec "${wasm_clippy[@]}"
fi

PASS=true
SUMMARY=""

check() {
    local name="$1"
    shift
    echo "==> $name"
    if "$@" 2>&1; then
        echo "  ✓ $name"
        SUMMARY+="  ✓ $name"$'\n'
    else
        echo "  ✗ $name — FAILED"
        SUMMARY+="  ✗ $name — FAILED"$'\n'
        PASS=false
    fi
    echo
}

# ---------------------------------------------------------------------------
# Tool detection
# ---------------------------------------------------------------------------
MISSING=()
command -v cargo-deny >/dev/null 2>&1 || MISSING+=("cargo-deny (install: cargo install cargo-deny --locked --version 0.20.2)")

if [ ${#MISSING[@]} -gt 0 ]; then
    echo "Missing required tools:"
    for tool in "${MISSING[@]}"; do
        echo "  - $tool"
    done
    exit 1
fi

# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
check "release automation" python3 -m unittest discover -s scripts -p "test*release*.py"

check "cargo fmt" cargo fmt --all -- --check

# ---------------------------------------------------------------------------
# Clippy also checks all targets; cargo test below includes doctests.
# ---------------------------------------------------------------------------
check "cargo clippy" cargo clippy --workspace --all-targets --all-features --locked -- -D warnings

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
check "cargo test" cargo test --workspace --all-features --locked

# ---------------------------------------------------------------------------
# Rustdoc lint checks
# ---------------------------------------------------------------------------
# Build documentation so the Rustdoc lint table is exercised beyond doctests.
check "cargo doc" cargo doc --workspace --all-features --no-deps --locked

# Browser libraries must satisfy the same policy on their actual compilation target.
if [[ ${1:-} != --native ]]; then
    check "cargo clippy (wasm32)" "${wasm_clippy[@]}"
fi

# ---------------------------------------------------------------------------
# Dependency policy
# ---------------------------------------------------------------------------
check "cargo deny" cargo deny check

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
echo "=========================================="
echo "  Lint suite results"
echo "=========================================="
echo "$SUMMARY"

if $PASS; then
    echo "  RESULT: PASS"
    exit 0
else
    echo "  RESULT: FAIL"
    exit 1
fi
