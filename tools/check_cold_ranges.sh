#!/usr/bin/env bash
# Build and exercise the standalone range constructor without sibling checkouts.
set -euo pipefail
reuse=false
if [[ ${1:-} == --from-cold ]]; then
    reuse=true
    shift
fi
if [[ $# != 2 ]]; then
    echo "usage: $0 [--from-cold] VM WORK_DIRECTORY" >&2
    exit 2
fi
vm=$(realpath "$1")
work=$(realpath -m "$2")
cd "$(dirname "$0")/.."
unset PYTHONPATH
if [[ $reuse == false ]]; then
    bash tools/check_cold_construction.sh --provider-stack "$vm" "$work"
fi
# The application build has no compiler or helper archives to fall back on.
# Only executables materialized by the preceding cold build cross this boundary.
root="$work/application"
mkdir "$root"
cp --parents tools/*.py src/compiler/*.mncs bootstrap/stdlib/*.mncs \
    bootstrap/*.json bootstrap/*.inc bootstrap/*.mncs bootstrap/{divmod,provider-stack}.patch \
    evidence/gen{9-native-20261225,10-native}/*.json \
    tools/source_files.c tools/process_runtime/release.h \
    tools/native_image/{emit.mncs,source.mncs,source_stage.h,source_stage.c,standalone.c,link_standalone.sh} \
    tools/native_image/{check,check_values,check_returns,check_ranges}.py \
    bootstrap/gen10/{stream-intent,compact-literals,compact-slots,compact-frame,compact-fields,compact-blocks}.patch \
    bootstrap/ranges/src/vm/{types,bytecode,dag,loader}.mncs bootstrap/ranges/std/{application,hex}.mncs bootstrap/ranges/utf8.patch \
    tests/fixtures/native_{ranges,intervals,operands,residues,divisors,edges}.mncs "$root/"
cd "$root"
python3 -B -s tools/build_cold_ranges.py "$vm" "$work"
