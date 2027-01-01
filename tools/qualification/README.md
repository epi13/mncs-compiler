# Replay reviewed native Test receipts

Run from Compiler with the qualified sibling launchers, libraries and
Gen 10 runtime. Use a private empty result directory, trusted executable
and descriptor paths, and the Linux process provider. The compiler grant
can access the checkout and write results. It does not isolate untrusted
code. This invocation passes no environment entries to the child.

```
cli=$(realpath "$(command -v mncs-gen10)")
out=$(mktemp -d)
"$cli" run-app tools/qualification/batch.json --no-cache --library ../mncs-stdlib/library \
  --grant-process process_capability="$cli" --step-budget 6000000 -- \
  "$cli" "$PWD" "$(realpath ../mncs-test/bin/mncs-test)" "$out" <tools/qualification/plan
```

The plan uses SHA-256, two spaces, a relative suite path and a newline per
row. Each hash covers the exact short stdout receipt including its newline.
The evidence ID in that receipt binds the full result in the corresponding
numbered output file. The approved suite names, order and digests are bound
together. The launcher runs one suite at a time with a five-minute child
deadline. A changed plan exits 2, child failure exits 3 and receipt drift
exits 4. Earlier files can remain after failure. Only a complete pass
qualifies the batch. Review changed closures and new full receipts before
authorizing new digests. Do not regenerate expected results on failure.
See evidence/convergence/integrated/receipts for individual invocations,
costs and complete receipts. This gate is a replay of a reviewed selection.
General test discovery and the Test launcher's binding checks remain active.
