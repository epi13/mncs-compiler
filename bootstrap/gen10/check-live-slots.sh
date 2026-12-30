#!/usr/bin/env bash
# Exercise the installed Linux CLI and its own standard library.
set -euo pipefail
prefix=${1:?pass an absolute installation prefix}
here=$(cd "$(dirname "$0")" && pwd)
fixtures="$here/../../tools/process_runtime"
cli="$prefix/bin/mncs-gen10"
library="$prefix/lib/mncs-gen10/mncs-stdlib/library"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cc -Wall -Werror -O2 "$fixtures/four.c" -o "$work/writer"
jq -n --arg f "$work/writer" --arg cwd "$work" '
    ([$f,"tag",$cwd] | map({sequence:{values:(explode|map({byte:{value:.}}))}}))
    + [{integer:{type:{signed:false,bits:64},value:30000}}]' >"$work/args"
args=(call "$fixtures/dynamic.mncs" --library "$library" --module mncs.compiler.live.dynamic
      --function collect --args "$work/args" --step-budget 100000000)
if "$cli" "${args[@]}" >"$work/denied"; then
    echo "unexpected ungranted process execution" >&2
    exit 1
else
    test "$?" = 3
fi
jq -e '.call.failure_reason | contains("matching grant")' "$work/denied" >/dev/null
"$cli" "${args[@]}" --grant-process "process_capability=$work/writer" >"$work/result" || {
    jq '.call.failure_reason' "$work/result" >&2
    exit 1
}
jq -e '
  .call | .returned[0].integer.value == 1723 and
  ([.effects[].provenance] |
    length == 22 and
    (map(select(startswith("process:start:status=Running:has_handle=true:"))) | length) == 5 and
    (map(select(startswith("process:exit=Some(0):"))) | length) == 4 and
    (map(select(. == "process:process_observe:status=Running:cleanup=Some(false)")) | length) == 8 and
    (map(select(. == "process:process_reap:status=Exited:cleanup=Some(true)")) | length) == 5)
' "$work/result" >/dev/null
for marker in a b c d0 d1; do
    printf '\001' | cmp - "$work/done-$marker"
done
printf '\000' | cmp - "$work/stdin-0"
printf '\001' | cmp - "$work/stdin-1"
echo 'Verified grant refusal, eight live stream reads, two generations and five clean reaps'
