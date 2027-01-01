# Compile a selected callable to a normalized producer record

Use a trusted Fedora workspace. The controller performs source hashing, project encoding, native compilation and incremental reply parsing. It requires both a successful process and an explicit top-level true ok with zero error_code. It returns the normalized emitter record for the existing package_native_vm_artifact consumer. A record still needs typed packaging, target membership checking, independent canonical VM admission and behavioral review before use.

Use a private directory containing exactly one regular source file. Names must fit in 64 bytes and sort before y. No concurrent writers or untrusted tools. Set ROOT to the absolute unmodified Compiler repository, LIB to the sibling Stdlib library, TREE to the separate verified tree from bootstrap/successor/README.md, PROOF to its full proof.json, ELF to its third/stage3.elf and TARGET to the exact semantic callable. Bind the same immutable executable to both grants and argv. The supervisor owns this invariant. SOURCE_PIN is the independently established lowercase hex SHA-256 of the source with no newline. Capture stdout outside this directory and discard all files on failure.

```
printf %s "$SOURCE_PIN" | mncs-gen10 run-app "$ROOT/tools/selected/compile.json" \
  --no-cache --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process process_capability="$ELF" \
  --grant-sha256 producer="$TREE/bootstrap/stdlib/utf8_primitives.mncs" \
  --grant-sha256 producer="$TREE/bootstrap/stdlib/utf8_scalar.mncs" \
  --grant-sha256 producer="$TREE/bootstrap/stdlib/text_utf8.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/source.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/decl_lex.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/lexer.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/parser.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/decl.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/decl_prove.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/segment.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/flow.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/ssa.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/project.mncs" \
  --grant-sha256 producer="$TREE/src/compiler/vm_emit.mncs" \
  --grant-sha256 producer="$TREE/bootstrap/10_vm_emit_4096_compiler_caller.mncs" \
  --grant-sha256 producer="$PROOF" --grant-sha256 producer="$ELF" \
  -- "$ELF" candidate "$TARGET"
```

To test rollback, set TREE to ROOT, PROOF to ROOT/evidence/convergence/rebuild-proof.json, ELF to the prior c4c797ec executable and use the argument rollback. The old Control diagnostic_window invocation must exit 13 without normalized output. The raw z0 remains available for diagnostics. Wrong lineage exits 3, changed source exits 6. Source input is bounded at 16 KiB, target at 512 bytes and raw reply at 512 KiB. The child deadline is 180 seconds.

## Batch mode

Use one to ten regular source files sorting before x. Append one more producer SHA-256 grant per source in bytewise filename order before the argument separator. Omit TARGET and replace the initial printf with stdin from one LF-terminated semantic target per source, at most 1,024 bytes in total. Each source is an independent root. The same source pages supply the hash and the request named with the 00_ prefix. In this mode x0 is the first normalized result, y0 the binary request and z0 the original reply. Never reuse a directory or accept a partial prefix. Require exit zero and stdout exactly equal to the input plan. Check target membership and bind each input digest and producer identity when consuming the output.

For the reviewed batch use the nine roots in evidence/convergence/clusters/construction/README.md and tools/construction/entry/targets. The separate review.json application takes --library src and the Stdlib library, with one --grant-sha256 inputs=PATH per row of evidence/convergence/successor/selected/reviewed.sha256 in order. Names denote logical positions. The first grant can be any verified byte-identical successor ELF. The second is the target plan. The last nine are independently packaged and admitted canonical artifacts in index order, with j denoting Control at index 1. Compare stdout with the recorded digest. The historical entry/review.json intentionally expects the old failure. Keep both reviews.
