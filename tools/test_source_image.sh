#!/usr/bin/env bash
# Compare the direct source path with already qualified independent pins.
set -euo pipefail
if (( $# != 4 )); then
    echo 'usage: test_source_image.sh COMPILER PLATFORM_DIR STD_PROCESS VM_CHILDREN' >&2
    exit 2
fi
driver=$(dirname "$0")/compile_sources.sh
if [[ ${MNCS_DIRECT_FILES:-0} == 1 ]]; then
    direct_files() { local exe=$1; shift; "$exe" "$@"; }
    driver=direct_files
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
while read -r module name expected; do
    case $module in
        fs_durable) files=("$2/fs_durable.mncs"); identity=mncs.platform.fs_durable.v1 ;;
        process_live) files=("$3" "$2/process_live.mncs"); identity=mncs.platform.process_live.v1 ;;
        children) files=("$3" "$4"); identity=mncs.vm.live.children ;;
    esac
    pin=$("$driver" "$1" "mncs:0.2:function:${identity}::$name" "$work/$name" "${files[@]}")
    [[ $pin == "$expected" ]] || { echo "$name digest mismatch" >&2; exit 1; }
    echo "$name passed"
done <<'PINS'
fs_durable fs_durable_create f5967828246b6c5efecfc71d8e89a7a40577b8cc04cc42a2cd343145cba756cb
fs_durable fs_read_regular_64 30585ece6cd1ea3ad5007266e55efed7603f3fe5e8a0a45e0765e8cd97669bbd
fs_durable fs_durable_replace ddddf7ea7229402b43895cdd960f0a5b4626c9f3fcb2c75d2b3a05d169c5ec13
fs_durable fs_durable_append_journal 33877de9881b0bff6b0358fa46b1f8e0695b21647498aad621d0592e2b9cd0a8
fs_durable fs_recover_journal 6937962f3486a2faa4e7f4067a59c6969a5f16be893aa901a83197f4a7d8bbcf
process_live run_one_arg 0c676bc4cff14c0555e03f46da78c573d9cf3fe6b104c2ef0ecd031e7823b302
process_live start_cancel_reap 2943b2dd184aa08b45b26a51866a9d036c92a143de54598629d6d8c0980d697b
children pair f2b86df55b23d74bc681b7e43da81c03a9f9aecabf839950f60d5f59498163e6
children binary edde441e1d36f87750856156fd38e7fe6b8d2be6576aac0bf995308ece94efda
PINS
if "$driver" "$1" missing "$work/bad" "$3"; then exit 1; fi
[[ ! -e $work/bad ]]
if "$driver" "$1" mncs:0.2:function:mncs.vm.live.children::pair "$work/pair" "$3" "$4"; then exit 1; fi

# The unsplit pair has 42 instructions but SSA IDs reach 74. It requires
# the compact slot profile even though the instruction count fits wide rows.
fixture=$(dirname "$0")/../tests/fixtures/gen10_process_pair.mncs
pin=$("$driver" "$1" mncs:0.2:function:mncs.vm.live.children::pair "$work/compact" "$3" "$fixture")
[[ $pin == e0a9c2e4eb7d223f975114135679ca7c1dc52be5b8a5bdc8cee76ef9c51943b3 ]]
echo 'compact pair passed'
