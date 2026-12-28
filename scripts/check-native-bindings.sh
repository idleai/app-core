#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/build-bindings.sh

# Both checks read the same generated bindings and write separate outputs.
swift run --package-path dist/native SwiftSmoke &
swift_pid=$!
bash scripts/smoke-kotlin.sh &
kotlin_pid=$!

# Collect both results even if one compiler or smoke test fails.
status=0
wait "$swift_pid" || status=$?
wait "$kotlin_pid" || status=$?
exit "$status"
