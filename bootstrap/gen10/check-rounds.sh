#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cc -O2 -Wall -Werror -DROUND_BYTES=2048 "$here/../../tools/process_runtime/progress.c" -o "$work/progress"
jq -n --arg target "$work/progress" --arg cwd "$work" '
  [$target,$cwd] | map({sequence:{values:(explode | map({byte:{value:.}}))}})' >"$work/args"
"$1" call "$here/rounds.mncs" --library "$2" --module mncs.compiler.bootstrap.rounds \
    --function collect --args "$work/args" --step-budget 100000000 \
    --grant-process "process_capability=$work/progress" >"$work/result" || { jq ".call.failure_reason" "$work/result"; exit 1; }
jq -e '.call | [.returned[0].integer.value,
    ([.effects[].provenance | select(contains("process_observe:status=Running"))] | length),
    ([.effects[].provenance | select(contains("process_reap:") and contains("cleanup=Some(true)"))] | length)]
    | . == [8192,12,2]' "$work/result"
