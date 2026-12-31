#!/usr/bin/env bash
# Run at the root of a fresh, pinned Language export.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
for patch in windows-publication linux-literal-process owned-admission paged-observation application-stdin static-proofs native-call-files native-cache-lock inventory-closure test-receipt exclusive-status named-mutations tcp-exchange tcp-frame iteration-steps literal-range terminal windows-file-sync stream-observation ordered-libraries generic-span prefix-view wasm-digest process-digest jit-digest object-digest thread-arenas artifact-hex parallel-admission session-fingerprint surviving-divisor checked-index float-vectors lane-ranges lane-flow lane-reuse binary64-math binary64-power module-constants finite-default intrinsic-success checked-offsets ordered-differences selected-suffix interactive-input expr-elaboration-stack structured-grant-root fast-native-cache; do
    git apply "$here/$patch.patch"
done
