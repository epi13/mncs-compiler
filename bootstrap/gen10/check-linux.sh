#!/usr/bin/env bash
# Run from a patched bootstrap checkout. Keep the system runner unchanged.
set -euo pipefail
if (( $# != 1 )); then
    echo 'usage: check-linux.sh STDLIB_LIBRARY' >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
library=$(realpath -e "$1")
for probe in literal_process_arguments_and_environment fast_exit_after_verified_start_gate concurrent_reaps_retain_one_drained_capture; do
    cargo test --locked -p mncs-model --lib "process_runtime::tests::$probe" -- --ignored --exact |
        grep -F 'test result: ok. 1 passed; 0 failed; 0 ignored;'
done
cargo build --locked -p mncs-cli
target=$(cargo metadata --locked --no-deps --format-version=1 | jq -er .target_directory)
python3 "$here/check_decoder.py" "$target/debug/mncs"
python3 "$here/check_bit_ranges.py" "$target/debug/mncs"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
printf '[]\n' >"$work/args"
"$target/debug/mncs" call "$here/literal.mncs" --library "$library" \
    --module mncs.compiler.bootstrap.literal --function verify --args "$work/args" \
    --grant-process process_capability=/usr/bin/printf >"$work/result"
jq -e '.call.returned[0].boolean.value == true' "$work/result"
