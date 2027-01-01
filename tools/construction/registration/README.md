# Lower the checkout DAG to C types

These transformations are specific to the [measured successor](../../../evidence/convergence/scale/graph/README.md). They consume the new DAG directly. They do not read a C file, an existing type list or an executable under construction. The standalone executables have no host calls or filesystem operations in their MNCS code. The CLI adapter provides the binary argument and JSON return transports.

## Build

Use the same verified successor compiler, entry, Gen 9 helpers, VM, bootstrap C11 backend and GCC as the [full DAG build](../../../evidence/convergence/scale/graph/README.md). Give gen9._compile_snapshot the ordered source pairs 00_reader.mncs from reader.mncs and 01_registration.mncs from registration.mncs. Select mncs:0.2:function:mncs.compiler.registration.v1::definitions and then mncs:0.2:function:mncs.compiler.registration.v1::table independently. For each, enable retain_ssa, require VM admission and use C11Emitter with bootstrap_compat and emit_runtime_binary with strict_input. Compile the resulting definitions.c and table.c with gcc -std=c11 -O2 and -lm. The host backend bootstraps the small transformations. Only the resulting MNCS programs register the target compiler types and emit the target p1.

## Run

Use fresh private directories with exclusive access, immutable inputs, and grants to the same regular files measured by the supervisor. ROOT, STD, CLI and BIN are absolute paths to the Compiler checkout, Stdlib library, patched Gen 10 runner and compiled helpers. In a directory with only the generated DAG b and its [node directory](../bodies/README.md) i, run

```
"$CLI" run-app "$ROOT/tools/construction/registration/frame.json" --no-cache \
  --library "$STD" --grant-fs fs_root=. --grant-sha256 inputs=b \
  --grant-sha256 inputs=i --step-budget 128000000
"$BIN/definitions" z definitions.out
"$BIN/table" z table.out
```

Require a zero exit at each step and OK from the framing command. The file z is a pair of [paged sequences](../../dag_producer/scale.md#trust-and-framing), DAG first. Pass only this trusted measured argument to the executables. Each result must be successful and nonempty. Use [native unpack](../unpack/README.md) separately to create p1 and t. Keep p1 for the [final chain](../chain/README.md). The type table t holds a little-endian u32 DAG ordinal, one unsigned length byte and the C name for each registered type, in discovery order.

For each nonempty function range, place only t and the body generator's forms in a new directory. In that directory, set FIRST and END to canonical decimal ordinals with the end exclusive. Run

```
"$CLI" run-app "$ROOT/tools/construction/registration/suffix.json" --no-cache \
  --library "$STD" --grant-fs fs_root=. --grant-sha256 inputs=t \
  --grant-sha256 inputs=forms --step-budget 128000000 -- "$FIRST" "$END"
```

The resulting z is the suffix. Concatenate the original graph argument and this suffix in that order as the [function generator](../bodies/README.md) input. The suffix carries paged t, paged forms and two little-endian u64 ordinals. A failed process, refusal, empty result, mismatched digest or partial output invalidates the entire work directory. Start over in a new directory. Do not consume prefixes after interruption.

## Registration rules and limits

The graph reader indexes the verified compact spelling by byte offset. The keys, scalar nodes, root, array order, variant discriminants, schema sizes, spelling limits and member representation belong to this measured dictionary. The reader is not a validator for arbitrary graphs. Changes require reviewing those assumptions and the input and output digests together. A grant pointing at a different file from the one read violates the contract.

Visit signatures before block parameters and instruction outputs, retaining the first use of each node. Collect record and finite declarations by interned identity. A finite type is boxed if a nonempty dependency path reaches itself. Reserve each such pointer before descending, then emit definitions in dependency order. Intern sequences by element C representation, even across different source bounds. Numeric type codes below 1024 are scalars. The upper bands identify records, finite values, sequences and boxed finite values in that order.

The bounded traversal has 2,048 type slots, 512 direct dependencies per type, a 1,024-entry work stack and 1,024 definition slots. The measured graph fits those bounds. Correctness depends on the fixed input identity and exact downstream checks, including the eleven-group manifest. Never approve another input by editing the digest alone. Runs share no mutable state. Reuse requires identical ordered inputs, code, tools and target. The controls.json application covers element aliasing and pointer reservation versus definition order without a process grant.
