#!/usr/bin/env bash
# Run in the patched Language workspace. All workers share one fresh cache.
set -euo pipefail
test_bin=$(cargo test --locked -p mncs-cli --test host_generic_entrypoints \
    --no-run --message-format=json | jq -ser '
    [.[] | select(.reason == "compiler-artifact" and
        .target.name == "host_generic_entrypoints" and .executable != null) | .executable]
    | if length == 1 then .[0] else error("expected one host generic test binary") end')
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
pids=()
for i in {1..8}; do
    TMPDIR="$work" "$test_bin" --exact repeated_instantiation_calls_agree_without_cross_talk \
        >"$work/$i.log" 2>&1 &
    pids+=("$!")
done
failed=0
for i in "${!pids[@]}"; do
    log="$work/$((i+1)).log"
    if ! wait "${pids[i]}" || ! grep -qF 'test result: ok. 1 passed; 0 failed; 0 ignored;' "$log"; then
        cat "$log" >&2
        failed=1
    fi
done
if compgen -G "$work/mncs-call-*.bin" >/dev/null; then
    echo "leaked native call input" >&2
    failed=1
fi
if (( failed )); then exit 1; fi
echo '8 concurrent generic executions passed with one cold cache'
