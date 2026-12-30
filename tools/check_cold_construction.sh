#!/usr/bin/env bash
# Qualify the archived route without inheriting installed compiler helpers.
set -euo pipefail
variant=subnormal
receipt=cold-construction
options=()
if [[ ${1:-} == --paged-index ]]; then
    shift
    variant=paged-index
    receipt=cold-paged-index
    options=(--paged-index)
elif [[ ${1:-} == --provider-stack ]]; then
    shift
    variant=provider-stack
    receipt=cold-provider-stack
    options=(--provider-stack)
fi
if [[ $# != 2 ]]; then
    echo "usage: $0 [--provider-stack|--paged-index] VM NEW_WORK_DIRECTORY" >&2
    exit 2
fi
vm=$(realpath "$1")
mkdir "$2"
work=$(realpath "$2")
cd "$(dirname "$0")/.."
root="$work/fresh"
mkdir "$root"
cp --parents tools/*.py src/compiler/*.mncs bootstrap/stdlib/*.mncs \
    bootstrap/*.json bootstrap/*.c.gz bootstrap/*.inc bootstrap/*.mncs \
    bootstrap/divmod.patch bootstrap/provider-stack.patch evidence/gen{9-native-20261225,10-native}/*.json \
    artifacts/gen9/compiler.artifact.json.gz "$root/"
PYTHONPATH=tools python3 -B -s - "$root" <<'PY'
from pathlib import Path
import shutil
import sys
import bootstrap_gen9 as b

for name in b.COLD_PARENTS:
    if name not in b.C_SEEDS:
        path = Path("artifacts/gen9") / (name + ".artifact.json.gz")
        shutil.copyfile(path, Path(sys.argv[1]) / path)
PY
cd "$root"
unset PYTHONPATH
python3 -B -s tools/bootstrap_gen10.py "${options[@]}" --vm "$vm" --work "$work/full"
cmp "$work/full/renewed/proof.json" evidence/gen10-native/divmod-transport.json
cmp "$work/full/proof.json" "evidence/gen10-native/$receipt.json"
for file in stage3.c stage3.elf; do
    cmp "$work/full/$variant/$file" "$work/full/self/$file"
done
if [[ $variant == paged-index ]]; then exit 0; fi
# Reopen just the source parents for binary64 wire checks and range construction.
PYTHONPATH=tools python3 -B -s - "$work/full" "$variant" <<'PY'
from pathlib import Path
import sys
import bootstrap_gen9 as b
import build_cold_ranges
import check_subnormal
import check_cold_provider

full = Path(sys.argv[1])
target = Path(".build/gen9")
build_cold_ranges.stage_helpers(full / "renewed", target)
token = b._renewed.set(b._SourceTransport(target))
try:
    compiler = full / "self/stage3.elf"
    check_subnormal.check(compiler)
    if sys.argv[2] == "provider-stack":
        check_cold_provider.check(compiler)
finally:
    b._renewed.reset(token)
PY
