#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
bash scripts/build-bindings.sh
swift run --package-path dist/native SwiftSmoke
bash scripts/smoke-kotlin.sh
