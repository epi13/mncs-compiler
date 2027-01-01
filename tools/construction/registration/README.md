# Lower compact SSA graphs to C types

The same compiled entries handle the [measured successor](../../../evidence/convergence/scale/graph/README.md) and [three other compiler graphs](../../../evidence/convergence/onward/types/README.md). They consume the indexed DAG directly. They do not read a C file, an existing type list or an executable under construction. The standalone executables have no host calls or filesystem operations in their MNCS code. The CLI adapter provides the binary argument and JSON return transports.

## Build

Use the same verified successor compiler, entry, Gen 9 helpers, VM, bootstrap C11 backend and GCC as the [full DAG build](../../../evidence/convergence/scale/graph/README.md). Give gen9._compile_snapshot the ordered source pairs 00_reader.mncs from reader.mncs and 01_registration.mncs from registration.mncs. Select mncs:0.2:function:mncs.compiler.registration.v1::definitions and then mncs:0.2:function:mncs.compiler.registration.v1::table independently. For each, enable retain_ssa, require VM admission and use C11Emitter with bootstrap_compat and emit_runtime_binary with strict_input. Compile the resulting definitions.c and table.c with gcc -std=c11 -O2 and -lm. The host backend bootstraps the small transformations. Only the resulting MNCS programs register the target compiler types and emit the target p1.

## Run with the reviewed checkout grants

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

Use a trusted, admitted compact SSA 0.5 graph and the matching little-endian offset directory. The last directory entry is one byte past the closing bracket of nodes. The entry checks the root suffix against that directory and derives keys by exact string spelling. Node zero is a valid key. The schema arrays are optional for modules without declarations of that kind. Scalar types cover bool, byte and signed or unsigned integers of widths 1 through 64, rounded up to the first portable storage width. The reader relies on canonical normalized field and variant order, unescaped ASCII and the existing pair representation of fields and payloads. Admission and the supervisor must still authenticate the full graph and each offset. These transformation routines cannot validate arbitrary untrusted graphs.

Visit signatures before block parameters and instruction outputs, retaining the first use of each node. Collect record and finite declarations by interned identity. A finite type is boxed if a nonempty dependency path reaches itself. Reserve each such pointer before descending, then emit definitions in dependency order. Intern sequences by element C representation, even across different source bounds. Numeric type codes below 1024 are scalars. The upper bands identify records, finite values, sequences and boxed finite values in that order.

The bounded traversal supports up to 2,000,000 indexed nodes, 4,096 functions, 1,024 items per block or signature list, 1,024 schemas of each kind, 512 dependencies or variants per type, 1,024 work entries and steps per top-level type, and 1,024 table and definition rows. Field names must fit 96 bytes, discriminants four decimal places and each emitted line 128 bytes including LF. A trap or empty result is a refusal in this workflow. Scalar-only modules without any definitions need a separate success convention. Check the exact expected results for each input independently. The digest grants in the commands above are specific to the checkout. Runs share no mutable state. Reuse requires identical ordered inputs, code, tools and target. The controls.json application covers ordinal zero, root mismatch, field spelling, scalar storage, element aliasing and pointer reservation versus definition order without a process grant.
