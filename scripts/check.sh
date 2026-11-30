#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/released-dependencies.sh
bash scripts/lint.sh
cargo build --workspace --locked
cargo build --workspace --locked --target wasm32-unknown-unknown
cargo run --locked -p app-core --example bootstrap
if [[ "${IDLE_CHECK_NATIVE_BINDINGS:-true}" == true ]]; then
    bash scripts/check-native-bindings.sh
fi
