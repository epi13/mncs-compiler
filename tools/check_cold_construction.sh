#!/usr/bin/env bash
# Qualify the archived route without inheriting installed compiler helpers.
set -euo pipefail
if [[ $# != 2 ]]; then
    echo "usage: $0 VM NEW_WORK_DIRECTORY" >&2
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
    bootstrap/divmod.patch evidence/gen{9-native-20261225,10-native}/*.json \
    artifacts/gen9/compiler.artifact.json.gz "$root/"
PYTHONPATH=tools python3 -B -s - "$root" <<'PY'
from pathlib import Path
import shutil
import sys
import bootstrap_gen9 as b

for name in b.SOURCE_PARENTS + b.SOURCE_EMITTERS + ("c11_cycles", "specialization"):
    if name not in b.C_SEEDS:
        path = Path("artifacts/gen9") / (name + ".artifact.json.gz")
        shutil.copyfile(path, Path(sys.argv[1]) / path)
PY
cd "$root"
unset PYTHONPATH
python3 -B -s tools/bootstrap_gen10.py --vm "$vm" --work "$work/full"
cmp "$work/full/proof.json" evidence/gen10-native/cold-construction.json
cmp "$work/full/"{subnormal,self}/stage3.c
cmp "$work/full/"{subnormal,self}/stage3.elf
python3 -B -s tools/check_subnormal.py "$work/full/self/stage3.elf"
