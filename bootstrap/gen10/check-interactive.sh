#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cc -O2 -Wall -Werror "$here/interactive-writer.c" -o "$work/writer"
jq -n --arg target "$work/writer" --arg cwd "$work" '
    [$target,$cwd] | map({sequence:{values:(explode|map({byte:{value:.}}))}})' >"$work/args"
args=(call "$here/interactive.mncs" --library "$2" --module mncs.compiler.bootstrap.interactive
      --function collect --args "$work/args" --step-budget 100000000)
if "$1" "${args[@]}" >"$work/denied"; then exit 1; else test "$?" = 3; fi
jq -e '.call | .status == "unsupported" and (.failure_reason | contains("matching grant"))
       and (.effects | length) == 0' "$work/denied" >/dev/null
# A different executable grant may not authorize an interactive launch.
if "$1" "${args[@]}" --grant-process "process_capability=/usr/bin/false" >"$work/wrong"; then
    exit 1
fi
jq -e '.call | (.failure_reason | contains("does not authorize")) and (.effects | length) == 0' "$work/wrong" >/dev/null
echo "Verified absent and mismatched executable grants"
sed '1s/0.19/0.18/' "$2/std/process.mncs" >"$work/older.mncs"
if "$1" canonicalize "$work/older.mncs" >"$work/profile" 2>&1; then exit 1; fi
grep -q 'interactive stdin requires profile 0.19' "$work/profile"
sed 's/return process_input(ProcessInput { handle: handle, data: data });/return process_input(handle);/' \
    "$2/std/process.mncs" >"$work/wrong-input.mncs"
if "$1" canonicalize "$work/wrong-input.mncs" >"$work/type" 2>&1; then exit 1; fi
grep -q 'MNE286' "$work/type"
echo "Verified profile and nominal input rejection"
if [[ ${3:-} == --deny-only ]]; then exit 0; fi
"$1" "${args[@]}" --grant-process "process_capability=$work/writer" >"$work/result" || {
    jq '.call.failure_reason' "$work/result" >&2
    exit 1
}
jq -e '
  .call | .returned[0].integer.value == 8192 and
  ([.effects[] | select(.kind=="process_open")] | length) == 2 and
  ([.effects[] | select(.kind=="process_input") | .provenance] ==
     ([range(4) | "process:input:requested=2048:result=2048"] +
      ["process:input:requested=0:result=0","process:input:requested=1:result=4097",
       "process:input:requested=0:result=0"])) and
  ([.effects[] | select(.provenance=="process:process_reap:status=Exited:cleanup=Some(true)")] | length) == 2
' "$work/result" >/dev/null
echo "Verified four live binary replies, explicit EOF, closed input and two clean reaps"
