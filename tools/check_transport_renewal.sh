#!/usr/bin/env bash
# Qualify both bootstrap boundaries without touching the installed transport.
set -euo pipefail
if [[ $# != 4 ]]; then
    echo "usage: $0 CHECKOUT_ELF VM STD NEW_WORK_DIRECTORY" >&2
    exit 2
fi
seed=$(realpath "$1")
vm=$(realpath "$2")
std=$(realpath "$3")
mkdir "$4"
work=$(realpath "$4")
cd "$(dirname "$0")/.."
helpers=(
    artifact_compact artifact_dag artifact_decode artifact_digest artifact_identity
    artifact_instruction artifact_json artifact_layout artifact_order artifact_provenance
    artifact_schema artifact_symbol artifact_type artifact_walk c11_body c11_codec_visit
    c11_constant c11_declaration c11_driver c11_frame c11_integer c11_register
    c11_render c11_rule c11_scalar c11_schedule c11_transfer project_input
)
for mode in cold installed; do
    root="$work/$mode"
    mkdir "$root"
    cp --parents tools/*.py src/compiler/*.mncs \
        evidence/gen{9-native-20261225,10-native}/*.json "$root/"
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
        cp --parents bootstrap/{c11_backend_policy,c11_bind,c11_flow,c11_runtime,scalar_ops}.json "$root/"
        mkdir -p "$root/.build/gen9"
        for name in "${helpers[@]}"; do
            cp "$work/cold-tools/$name.elf" "$root/.build/gen9/"
        done
    fi
    (
        cd "$root"
        env -u PYTHONPATH python3 -B -s tools/rebuild_decimal.py --transport \
            --seed "$seed" --vm "$vm" --std "$std" --work "$work/$mode-tools"
    )
    echo "499fc5ad335d9e6e522833e479cef9047d2a29b1cf98b67a9e2ac1151a32e85d  $work/$mode-tools/proof.json" | sha256sum -c -
    test "$(find "$root/.build/gen9" -name '*.elf' | wc -l)" -eq 28
done
cmp "$work/cold-tools/proof.json" "$work/installed-tools/proof.json"
for exe in "$work"/cold-tools/*.elf; do
    cmp "$exe" "$work/installed-tools/${exe##*/}"
done
