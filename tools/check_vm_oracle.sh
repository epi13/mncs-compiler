#!/usr/bin/env bash
# Retain the old module-import pressure test at its original source revision.
set -euo pipefail
cd "$(dirname "$0")/.."
tools/bootstrap_vm_oracle.sh
cargo test --locked --manifest-path ../mncs-language-stage0/Cargo.toml \
    -p mncs-compiler --test module_imports
