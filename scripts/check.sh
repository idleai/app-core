#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if (( $# > 1 )) || [[ $# == 1 && $1 != --native && $1 != --wasm ]]; then
    echo "Usage: scripts/check.sh [--native|--wasm]" >&2
    exit 2
fi
source scripts/released-dependencies.sh
bash scripts/lint.sh "$@"

if [[ ${1:-} != --wasm ]]; then
    cargo build --workspace --locked
fi
if [[ ${1:-} != --native ]]; then
    cargo build --workspace --locked --target wasm32-unknown-unknown
fi
if [[ ${1:-} != --wasm ]]; then
    cargo run --locked -p app-core --example bootstrap
    if [[ "${IDLE_CHECK_NATIVE_BINDINGS:-true}" == true ]]; then
        bash scripts/check-native-bindings.sh
    fi
fi
