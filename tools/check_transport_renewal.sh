#!/usr/bin/env bash
# Qualify three bootstrap boundaries without touching the installed transport.
set -euo pipefail
if [[ $# != 3 && $# != 4 ]]; then
    echo "usage: $0 CHECKOUT_OR_SUBNORMAL_ELF VM [STD] NEW_WORK_DIRECTORY" >&2
    exit 2
fi
seed=$(realpath "$1")
vm=$(realpath "$2")
std=()
if [[ $# == 4 ]]; then
    std=(--std "$(realpath "$3")")
fi
case $(sha256sum "$seed" | cut -d' ' -f1) in
    c4c797ec0d32fdd62114f13703a100c4503f4b2d47be540ab8f8a0aa4a603d7d)
        expected=499fc5ad335d9e6e522833e479cef9047d2a29b1cf98b67a9e2ac1151a32e85d ;;
    7f89352986aadf453185d2645db5575d3b33c19616c2d4314073d05b0955f5fc)
        expected=cf6484dfcdad1f0538d0ceea6b8e9b3a3b936129b5e31ebd01dfd922adce0300 ;;
    *) echo "unqualified renewal replay seed" >&2; exit 2 ;;
esac
mkdir "${!#}"
work=$(realpath "${!#}")
cd "$(dirname "$0")/.."
mapfile -t parents < <(PYTHONPATH=tools python3 -B -s -c 'import bootstrap_gen9 as b; print(*b.SOURCE_PARENTS, sep="\n")')
mapfile -t emitters < <(PYTHONPATH=tools python3 -B -s -c 'import bootstrap_gen9 as b; print(*b.SOURCE_EMITTERS, sep="\n")')
[[ ${#parents[@]} == 11 && ${#emitters[@]} == 11 ]]
for mode in cold installed source; do
    root="$work/$mode"
    mkdir "$root"
    cp --parents tools/*.py src/compiler/*.mncs bootstrap/stdlib/*.mncs \
        evidence/gen{9-native-20261225,10-native}/*.json "$root/"
    variant=--transport
    helpers=(artifact_decode artifact_digest artifact_schema artifact_layout artifact_type artifact_instruction "${parents[@]}" "${emitters[@]}")
    if [[ $mode == cold ]]; then
        cp --parents bootstrap/*.json "$root/"
        for name in "${helpers[@]}"; do
            case $name in
                artifact_decode|c11_render|c11_codec_visit)
                    cp --parents "bootstrap/$name.c.gz" "$root/" ;;
                *) cp --parents "artifacts/gen9/$name.artifact.json.gz" "$root/" ;;
            esac
        done
    else
        if [[ $mode == source ]]; then
            variant=--source-transport
            helpers=("${parents[@]}")
            cp --parents bootstrap/*.json "$root/"
        else
            cp --parents bootstrap/{c11_backend_policy,c11_bind,c11_flow,c11_runtime,scalar_ops}.json "$root/"
        fi
        mkdir -p "$root/.build/gen9"
        for name in "${helpers[@]}"; do
            cp "$work/cold-tools/$name.elf" "$root/.build/gen9/"
        done
    fi
    (
        cd "$root"
        env -u PYTHONPATH python3 -B -s tools/rebuild_decimal.py "$variant" \
            --seed "$seed" --vm "$vm" "${std[@]}" --work "$work/$mode-tools"
    )
    echo "$expected  $work/$mode-tools/proof.json" | sha256sum -c -
    test "$(find "$root/.build/gen9" -name '*.elf' | wc -l)" -eq "${#helpers[@]}"
    if [[ $mode != cold ]]; then
        cmp "$work/cold-tools/proof.json" "$work/$mode-tools/proof.json"
        for exe in "$work"/cold-tools/*.elf; do
            cmp "$exe" "$work/$mode-tools/${exe##*/}"
        done
    fi
done
