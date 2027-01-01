# Retained C11 and selected-callable construction

Use a trusted Fedora checkout of this commit and private, exclusive regular-file work directories. The current directory and the fs_root grant must be the same directory. Bind each process path and its digest grant to the same immutable executable. Process grants do not isolate hostile inputs, concurrent writers or swapped binaries. ROOT, LIB, CLI and ELF below are trusted absolute paths without spaces for the Compiler checkout, sibling Stdlib library, installed Gen 10 and regenerated stage3.elf. Use the same versions as the ledger. The two wrappers for application admission and file digest still require the patched Rust export. The compiler receiving project requests is the reconstructed ELF.

## Construction

From a new directory containing just the three bootstrap/*.c.gz copies run the following. For the whole compiler use a separate directory containing just the exact retained third/stage3.c from the convergence reconstruction and replace the final seeds argument with stage3. No historical reconstruction inputs or installed cache entries are overwritten.

```
"$CLI" run-app "$ROOT/tools/construction/controller/build.json" --no-cache --library "$LIB" \
  --grant-fs fs_root=. --grant-process reader="$CLI" --grant-process unpack=/usr/bin/gzip \
  --grant-process compiler=/usr/bin/gcc --step-budget 6000000 -- "$CLI" \
  "$ROOT/tools/construction/controller/digest.json" "$LIB" seeds <"$ROOT/tools/construction/controller/plan"
```

The MNCS controller admits a pinned ordered plan, checks compressed bytes before gzip, checks every generated C payload before GCC and every ELF before returning the corresponding plan rows. On a failure discard stdout. An interrupted valid prefix can be resumed. A partial or mismatched file requires a fresh directory. Never publish an in-progress directory. This is a cold start for the three circular projections and a retained-C rebuild for the compiler. The retained 32,053,766-byte file is external to Git. Full source renewal and default cache-miss bootstrap still use Python.

The original receipts are evidence/gen9-native-20261225/{artifact_decode,c11_codec_visit,c11_render}.json and evidence/gen10-native/checkout-rebuild.json. GNU gzip SHA-256 59c767f7ad2b5c7a5f337ea1219d7be73147005a729756bcded043de0348fbab and GCC f71c9b95b020cd56378a766e7f1cbfecc9818a4e12db831579ee0d0a5d148154 supplied external capabilities. The transcript binds resulting bytes, not the entire toolchain installation.

The cold, warm and one-helper-prefix runs emitted identical rows. Truncating the first archive to 77 bytes returned 4. Emptying its cached ELF returned 8. The reconstructed ELF matched the retained third stage with cmp. The three seed outputs were copied to a private .build/gen9 alongside the remaining qualified helpers. There were no archive projections in that checkout. Three existing backend tests exercised DAG decoding and the recursive C11 wire round trip there. See consumer.time for the exact tests. Times and maximum RSS are command observations. Separate process-provider scopes may exclude children. Do not infer aggregate peaks.

## Selected wire

Copy these files under their own basenames into a new directory and run there. Source order is bytewise filename order, one independent root per target. The supported input is one to ten ordinary files of up to 16 KiB each with names sorting before y. Supply one newline-terminated semantic identity per file (up to 512 bytes each, 1,024 bytes total). The request label is 00_ followed by the file name. Use an empty directory for each new batch.

| Index | Repository input | Functions | Blocks | Instructions |
|---|---|---:|---:|---:|
| 0 | mncs-test/native/mncs/test/assertions.mncs | 1 | 2 | 8 |
| 1 | mncs-control-mcp/src/control/continuation.mncs | 0 | 0 | 0 |
| 2 | mncs-atlas/src/atlas/edge.mncs | 1 | 20 | 44 |
| 3 | mncs-doctor/src/doctor/projection_health.mncs | 1 | 17 | 53 |
| 4 | mncs-control-mcp/src/control/residency.mncs | 1 | 2 | 19 |
| 5 | mncs-harness/src/harness/routing.mncs | 1 | 11 | 12 |
| 6 | mncs-fabric/src/fabric/service.mncs | 1 | 107 | 235 |
| 7 | mncs-debug/native/mncs/debug/trace_selection.mncs | 2 | 13 | 66 |
| 8 | mncs-environment/src/environment/workspace.mncs | 1 | 11 | 49 |

The first operation verifies the concatenated SHA-256 values for 15 ordered inputs, both reviewed lineage files and the executable. Substituting parser for lexer returned 2 before any request creation. The application uses the existing native project snapshot and stages exact source pages from the same read. It dispatches sequentially and echoes the requested targets on transport completion only. Files y0 through y8 are requests, z0 through z8 are raw replies. **Transport success can include compiler diagnostics.** Index 1 returns ok=false, phase 1, error 1 for diagnostic_window. The cause remains open. The other eight return ok=true. The second operation admits the entire reviewed batch including that specific rejection. Replacing z8 with z0 returned 3. The expected review digest is c664adb20a349e06939d1f81082c5c6428cf3715e0c1fbcffdb59d4a11f7c451. Both runs matched all 27 pins in reviewed.sha256. For new targets require separate semantic review before accepting any output. Raw replies are not VM artifacts.

```
mncs-gen10 run-app $ROOT/tools/construction/entry/entry.json --no-cache --library $ROOT/src --library $LIB --grant-fs fs_root=. --grant-process process_capability=$ELF \
  --grant-sha256 producer=$ROOT/bootstrap/stdlib/utf8_primitives.mncs \
  --grant-sha256 producer=$ROOT/bootstrap/stdlib/utf8_scalar.mncs \
  --grant-sha256 producer=$ROOT/bootstrap/stdlib/text_utf8.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/source.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/decl_lex.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/lexer.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/parser.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/decl.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/decl_prove.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/segment.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/flow.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/ssa.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/project.mncs \
  --grant-sha256 producer=$ROOT/src/compiler/vm_emit.mncs \
  --grant-sha256 producer=$ROOT/bootstrap/10_vm_emit_4096_compiler_caller.mncs \
  --grant-sha256 producer=$ROOT/evidence/convergence/rebuild-proof.json \
  --grant-sha256 producer=$ROOT/evidence/gen10-native/checkout-rebuild.json \
  --grant-sha256 producer=$ELF --step-budget 128000000 -- $ELF <"$ROOT/tools/construction/entry/targets"
mncs-gen10 run-app $ROOT/tools/construction/entry/review.json --library $LIB --no-cache --step-budget 6000000 \
  --grant-sha256 inputs=assertions.mncs \
  --grant-sha256 inputs=continuation.mncs \
  --grant-sha256 inputs=edge.mncs \
  --grant-sha256 inputs=projection_health.mncs \
  --grant-sha256 inputs=residency.mncs \
  --grant-sha256 inputs=routing.mncs \
  --grant-sha256 inputs=service.mncs \
  --grant-sha256 inputs=trace_selection.mncs \
  --grant-sha256 inputs=workspace.mncs \
  --grant-sha256 inputs=y0 \
  --grant-sha256 inputs=y1 \
  --grant-sha256 inputs=y2 \
  --grant-sha256 inputs=y3 \
  --grant-sha256 inputs=y4 \
  --grant-sha256 inputs=y5 \
  --grant-sha256 inputs=y6 \
  --grant-sha256 inputs=y7 \
  --grant-sha256 inputs=y8 \
  --grant-sha256 inputs=z0 \
  --grant-sha256 inputs=z1 \
  --grant-sha256 inputs=z2 \
  --grant-sha256 inputs=z3 \
  --grant-sha256 inputs=z4 \
  --grant-sha256 inputs=z5 \
  --grant-sha256 inputs=z6 \
  --grant-sha256 inputs=z7 \
  --grant-sha256 inputs=z8
```

The independent Harness CLI receipt in lane.receipt used tools/gen9.py with the same compiler and the canonical VM. The compiler received the real routing source and target. Using that external comparison does not extend the native entry to sealing, application execution, or arbitrary CLI operations. Check inputs.sha256 from tools/construction.
