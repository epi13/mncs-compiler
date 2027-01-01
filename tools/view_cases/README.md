# Selected producer comparison and Control execution

Use a fresh private directory WORK and immutable, absolute CLI (patched mncs-gen10), VM (canonical mncs-vm), LIB (Stdlib library) and producer paths. Pass WORK without parent references. The process provider must be available. This MNCS controller compares independent installed CLI execution and canonical VM execution of the candidate packages with explicit expected field values and exact VM artifact IDs. No installed compiler is treated as the candidate.

Stage exactly 20 regular files in WORK.

- The original eight .mncs files from evidence/convergence/clusters/comparison/inputs.
- The unchanged mncs-control-mcp/src/control/continuation.mncs.
- The words file here.
- Seven admitted packages named a c e f h j k. The first five select pressure.compare::equal. The last two select diagnostic_window and valid_help in mncs.control.continuation.v1.
- Raw candidate rejection replies named b d g. These are complete byte-for-byte controls, including the offending RHS spans, error 1 and phase 1. A future diagnostic improvement requires independent review.

Supply a separate pinned file PINS with seven lowercase 64-digit artifact IDs without the sha256: prefix, ordered a c e f h j k, then the candidate executable SHA-256. Use LF after each of the eight rows. Obtain the IDs from independently admitted results. Hash the executable independently and check its construction receipt.

```
"$CLI" run-app tools/view_cases/app.json --no-cache --library "$LIB" \
  --grant-process oracle="$CLI" --grant-process vm="$VM" --grant-fs fs_root="$WORK" \
  --step-budget 128000000 -- "$CLI" "$VM" "$WORK" <"$PINS"
```

The checked input digest covers the sources, words and raw b d g replies. For sorted compact native packages the last 2,048 bytes must contain the source digest and producer digest before any calls. This consistency check assumes the trusted packager. Each live VM result must report the admitted artifact identity. Exact source bytes matter. A package of an equivalent source with a changed declaration is rejected. Do not reuse a partially executed directory.

Thirty byte-view cases cover empty and equal values, exact and shorter prefixes, embedded NUL, high bytes, unequal first or last byte, and a length of 16. The four diagnostic windows span 0, 2048, 2049 and u64 maximum. Seven valid_help cases exercise both placeholder orders, missing newline, short input, repeated placeholder, NUL and high byte. A plus indicates agreement with both the independent implementation and explicit expected output. b d g require installed diagnostic codes MNE117 and MNE119 in addition to the pinned native refusals. The historical native diagnostics preserve the first failing span but differ from the installed diagnostic representation.
