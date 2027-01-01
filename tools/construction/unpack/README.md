# Unpack registration outputs

This application reads the canonical JSON stdout of the reviewed table or definitions entry and writes its compact byte stream. The two inputs have distinct verified hashes and sizes. No JSON utility, process grant, earlier C file or expected output is needed.

Use absolute paths for ROOT (Compiler), LIB (Stdlib library), CLI (the Gen 10 application runner), RESULT (captured stdout, including the final LF) and WORK (a new private directory). Use one directory per input. The digest grant and filesystem entry must measure the same immutable file. Run

```
cp -- "$RESULT" "$WORK/a"
(cd "$WORK" && "$CLI" run-app "$ROOT/tools/construction/unpack/app.json" --no-cache \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root=. --grant-sha256 inputs=a)
```

Require exit zero and OK followed by LF. Table output is WORK/t. Definition output is WORK/p1. Supply only the generated file at the next stage and keep its independent measurement check. A different build, line ending or JSON layout requires fresh review. Discard partial directories on interruption.

The table contains 917 rows of little-endian node ID, one-byte name length and C type name. The definition stream contains 893 groups of 3 through 356 lines, each ending in LF. Every group after the first carries its own leading record separator. The parser preserves it exactly once. The input grammar accepts one through three canonical decimal digits per byte and no optional whitespace.

Use controls.json with the same library, cache and budget settings and no grants to check decimal encoding, row bounds, names, node IDs, record markers and line ends. See [measurements and refusals](../../../evidence/convergence/scale/unpack/README.md).
