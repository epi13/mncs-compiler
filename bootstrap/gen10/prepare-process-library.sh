#!/usr/bin/env bash
# Apply only to a disposable export of the pinned standard library.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${1:?expected an exported Stdlib library root}"
git apply "$here/paged-process-stdlib.patch"
git apply "$here/stream-process-stdlib.patch"
git apply "$here/interactive-process-stdlib.patch"
