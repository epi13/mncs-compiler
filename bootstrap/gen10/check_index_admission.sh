#!/usr/bin/env bash
# Linux performance probe. Supply two release executables and local repositories.
set -euo pipefail
if (( $# != 3 && $# != 4 )); then
    echo "usage: $0 BASELINE_MNCS CANDIDATE_MNCS PROJECTS [1|4]" >&2
    exit 64
fi
before=$(realpath "$1")
after=$(realpath "$2")
projects=$(realpath "$3")
compiler=$(realpath "$(dirname "$0")/../..")
width=${4:-1}
[[ $width == 1 || $width == 4 ]] || exit 64
umask 077
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export MNCS_TIMINGS=1
export MNCS_NATIVE_APPLICATION_CACHE_DIR="$work/cache"
stage() {
    mkdir "$1"
    git -C "$projects/mncs-$1" archive "$2" "${@:3}" | tar -x -C "$1"
}
stage index a2c1d433f8912b00b611e2de324482f91f506b20 apps programs scripts src
stage platform bee2a978d9b1e5c94e05cfba3e056265018cdcea src
stage stdlib 6006ca2dd34b58bb40a0d4ee2b78bc23cc71addc library
extra=()
if [[ $width == 4 ]]; then
    stage vm f707b0853752e66c3020973c591611eb79584f71 src
    extra=(vm)
fi
mkdir -p lib/mncs/{index/native,platform} corpus/{a,b} view/.tree-view
cp index/src/*.mncs lib/mncs/index/
cp index/src/native/*.mncs lib/mncs/index/native/
cp platform/src/platform/*.mncs lib/mncs/platform/
for i in {1..4}; do
    for d in a b; do
        printf 'module demo.%s%s;\nfn sym%s%s() -> (r: u64) { return %s; }\n' \
            "$d" "$i" "$d" "$i" "$i" >"corpus/$d/test$i.mncs"
    done
done
for name in before after; do
    mkdir "$name"
    ln -s "${!name}" "$name/mncs-gen10"
    PATH="$work/$name:$PATH" bash index/scripts/build-leased-tree.sh \
        "$compiler" stdlib/library lib "$work/$name/leased" "${extra[@]}"
done
./before/leased "$work/view" "$work/corpus" 1 build tree >initial.json
jq -e '.ok and .generation==0 and .files==8 and .symbols==16 and .sync_barriers==4' initial.json >/dev/null
cp view/.idx-gen-0000.dat saved
cp view/.idx-head.dat head
mkdir -p candidate/.tree-view
./after/leased "$work/candidate" "$work/corpus" "$width" build tree >candidate.json
cmp initial.json candidate.json
cmp saved candidate/.idx-gen-0000.dat
cmp head candidate/.idx-head.dat
echo 'variant,validation_ms,decode_ms,application_ms,identity_wall_ms,parallel_checks,session_ms'
for variant in before after before after after before before after; do
    "./$variant/leased" "$work/view" "$work/corpus" "$width" watch-step tree 0 >result 2>timing || { cat timing >&2; exit 1; }
    jq -e '.ok and .generation==0 and .reused==8 and .changed==false and .sync_barriers==0' result >/dev/null
    if [[ ! -f reference ]]; then cp result reference; fi
    cmp reference result
    cmp saved view/.idx-gen-0000.dat
    cmp head view/.idx-head.dat
    if [[ ! -f "$variant/warm" ]]; then touch "$variant/warm"; continue; fi
    awk -F= -v name="$variant" '
        /stage=native-app-cache-hit-load / { hits++ }
        /phase=backend-artifact-parallel-validation$/ { parallel++ }
        /stage=backend-artifact-identity-validation / && !a++ { identity=$NF }
        /stage=backend-artifact-bytes-digest-validation / && !v++ { validation=$NF }
        /stage=research-bytecode-payload-stream-decode / && !d++ { decode=$NF }
        /stage=research-bytecode-session-build / && !s++ { session=$NF }
        /stage=native-app-total / { total=$NF }
        END {
            if (hits != 2 || !v || !d || !total || !a || !s) exit 1
            print name "," validation "," decode "," total "," identity "," (parallel+0) "," session
        }
    ' timing
done
