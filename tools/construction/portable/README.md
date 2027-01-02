# Standalone lowering from expanded SSA

This route takes a verified [expanded module argument](../expanded/README.md) and emits the two upstream inputs to the [checkout construction chain](../chain/README.md). The graph, type and body programs are compiled MNCS. They do not read reference outputs, look up a source-specific dictionary or invoke a child program. A prepared tool set needs the platform C runtime. Building the tools themselves still needs the bootstrap described below.

## Execute

Use fresh private directories, absolute paths and previously authenticated regular files. Check the executable and input hashes before execution. The C11 readers allocate by declared lengths. Do not expose them to arbitrary argument files. Use an external budget for memory, disk and time. The [checkout measurements](../../../evidence/convergence/onward/portable/README.md) include the authorized inputs and results.

```
"$BIN/wire.elf" "$FRAMED" "$WORK/graph"
# Compare the graph measurement with the independent reference before continuing.
"$BIN/p1raw.elf" "$WORK/graph" "$GROUPS_DIR/p1" &&
"$BIN/whole.elf" "$WORK/graph" "$GROUPS_DIR/p5"
```

Run the graph step first and verify graph against an independent measurement before invoking either lowerer. Verify both resulting groups, then supply only p1 and p5 to the chain. Use the original artifact, proof and GCC grants for checkout reconstruction. A graph with a different dictionary may be used for a lowering comparison only after independent review. The checkout assembly manifest applies to one compiler. Require zero exits, complete files and external identity checks throughout. Only a verified scalar-only module may have an empty p1. See the [nine direct comparisons](../../../evidence/convergence/sprint/direct/README.md) for the updated p1raw measurement. The checkout always requires nonempty p1 and p5. A trap may write a diagnostic and a short write may leave a prefix. Discard the working directory on interruption or failure.

* [wire.mncs](wire.mncs) calls the [DAG parser and renderer](../../dag_producer/scale.md) and traverses its internal chunk list. It counts node starts outside quoted strings, records a sentinel and checks the count against the intern table. It walks spans in reverse to insert page and group lengths, splitting spans at page boundaries. The result is the graph followed by its u32 offset directory, both in paged binary format. The bounded packet writer allows 4,096 groups of 512 spans. Refusal precedes output if the count or capacity check fails.
* [raw_types.mncs](raw_types.mncs) exposes definitions and the optional type table directly through typed byte pages. Use traw.elf with the graph argument when the separate table is needed. The complete body path requires no table file.
* [whole.mncs](whole.mncs) derives the C name map in memory using the same registration code. It walks functions in groups of 128 and preserves separators and order across groups. Up to 4,096 batches of 512 fragments fit in the result, with at most 524,287 fragments in a segment. The [embedded catalogue](catalogue.mncs) is a byte representation of [forms](../bodies/forms). Run controls.json with the Stdlib library and fs_root set to tools/construction/bodies to compare every byte. If the forms change, update the catalogue, invalidate the helper and rerun all comparisons.
* The [registration](../registration/README.md) and [body](../bodies/README.md) profiles still apply. The one-shot path requires registered definitions, a nonempty supported function list and successful lowering. The [range path](../transport/README.md) remains useful for lower peak memory. Results assume the upstream SSA verifier's semantic guarantees.

## Build the helpers

Use the [existing bootstrap procedure](../../../evidence/convergence/scale/graph/README.md#build-the-executable) for each ordered source list. Prefix the basename of each file with its consecutive two-digit ordinal and an underscore, beginning at 00. Use the qualified checkout compiler, retained SSA, independent canonical VM and strict-input bootstrap C11 projection. For each plaintext driver a use the [checked binary writer projector](../transport/README.md) with the listed kind and corresponding lowercase SHA-256 grant from the [measurements](../../../evidence/convergence/onward/portable/). Treat a changed driver or terminal printer as requiring review. Do not execute the intermediate JSON driver as the binary helper.

| Binary | MNCS module and entry | Ordered sources relative to tools/construction | Kind | GCC |
|---|---|---|---|---|
| wire.elf | mncs.compiler.wire.v1::main | ../dag_producer/full_dag.mncs, transport/graph.mncs, portable/wire.mncs | graph | -O2 |
| p1raw.elf | mncs.compiler.raw_types.v1::definitions | registration/reader.mncs, registration/registration.mncs, portable/raw_types.mncs | types | -O2 |
| traw.elf | mncs.compiler.raw_types.v1::table | same as p1raw | types | -O2 |
| whole.elf | mncs.compiler.whole.v1::main | registration/reader.mncs, registration/registration.mncs, bodies/stream.mncs, bodies/layout.mncs, bodies/flow.mncs, bodies/instruction.mncs, bodies/bodies.mncs, portable/catalogue.mncs, portable/whole.mncs | types | -O1 |

The full entry identity begins with mncs:0.2:function:. The projection step uses the type of the single graph argument for the types printer. Compile out.c with -std=c11, the listed optimization and -lm. Rebuild on changes to any source, source label, dictionary interpretation, runtime fragment, driver, toolchain or target. No reuse of mutable intermediate state is required.

## Independent component checks

For an authenticated compact graph b of at most 1 MiB, the standalone index.json app takes only b, its inputs digest grant and the approved lowercase SHA-256 on stdin. It creates i and returns the node count. It checks the top-level framing and root count of trusted producer output. It does not verify SSA semantics. In a fresh directory with b and i, use registration/graph.json with both grants in that order, and their two approved hex digests concatenated on stdin. Its z must match the compiled wire output. For the optional separate body path, registration/range.json takes t and forms in that grant order and the same two-digest convention. Add first and exclusive end ordinals after --. Both apps require fs_root for the private directory. Keep the old single-checkout entries for historical replay.
