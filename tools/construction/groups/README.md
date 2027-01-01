# Produce the checkout compiler’s C11 groups

For a single invocation starting with p1 and p5, use the [two-input controller](../chain/README.md). The separate applications below support isolated checks.

Two MNCS applications reduce the [unit controller](../unit/README.md) handoff to two upstream groups. They target the reviewed Gen 10 compiler entry only. The lowerer still supplies type definitions and function bodies. Neither application reads an assembled C file, an executable, an expected output group, or a list of offsets.

| Input | Native operation | Output |
|---|---|---|
| p1 | Register boxed names in numeric order and bind c11_types templates | p0 |
| p1 | Reconstruct the entry graph and traverse c11_codec_visit with c11_render bindings | p2, p4, r0 through r3, s0 |
| p5 | Locate function boundaries, validate the opening line and declare each signature in order | p3 |

The definition pass uses the reviewed type numbering, field syntax, argument roots, result root and initial driver position. Only IDs 0 through 37 belong to the entry graph. The three scalar nodes at 38 through 40 are private graph indices. The pass inspects the rest of the definitions only to register boxed names. Reader line numbers advance with emitted lines and intervening declarations. A boxed helper publishes its prototype when opened and writes its body when closed. Suspended bodies, expression slots and previously published nodes survive page boundaries. This preserves helper dependency order and avoids duplicate recursive descent.

The prototype pass searches for LF, right brace, LF, LF. A 64-byte window advances by 60, covering all starts exactly once. A probe at every fourth byte must encounter LF or a right brace for any match. The scan checks those candidates against the whole delimiter. Unrolled probes keep the full compiler within the execution budget. The first function starts at zero. Each opening line fits in 512 bytes, and the reviewed body layout has no two boundaries within a single window. A different layout, grammar, compiler or ABI requires renewed measurement and review of these invariants.

## Reproduce

Use absolute paths for ROOT (compiler), CLI (Gen 10 runner), LIB (stdlib library), CACHE (runner cache), TYPES, BODIES and WORK (three separate fresh private directories). Put only p1 in TYPES and only p5 in BODIES. Use the two regular files from [upstream lowering](../../../evidence/convergence/wave/c11/bridge.md). Keep inputs immutable, exclude concurrent writers and bind each digest grant to the actual file in its own filesystem root. The runner supervisor owns this binding. Each pass has filesystem and digest access only. The two independent passes may run concurrently.

```
"$CLI" run-app "$ROOT/tools/construction/groups/app.json" --cache-dir "$CACHE" \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root="$TYPES" --grant-sha256 inputs="$TYPES/p1" </dev/null
"$CLI" run-app "$ROOT/tools/construction/groups/prototypes.json" --cache-dir "$CACHE" \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root="$BODIES" --grant-sha256 inputs="$BODIES/p5" </dev/null
```

Both commands must return zero and print OK. A failed or interrupted pass can leave partial files. Discard that output and start in a fresh directory. Reuse completed groups only after checking every digest. To stage a successful run, copy both sets into WORK and compare against the ordered [reference manifest](../../../evidence/convergence/wave/c11/inputs.sha256).

```
cp "$TYPES"/p? "$TYPES"/r? "$TYPES"/s0 "$BODIES"/p? "$WORK/"
cd "$WORK"
head -11 "$ROOT/evidence/convergence/wave/c11/inputs.sha256" | sha256sum -c -
```

Run the [unchanged controller](../unit/README.md#reproduce) in WORK with the original compiler and proof grants. It independently checks the complete group vector, C file and executable. [Qualification](../../../evidence/convergence/advance/c11/README.md) covers the two new passes, their handoff and scope.
