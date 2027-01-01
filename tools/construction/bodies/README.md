# Lower Gen 10 function bodies from the compact DAG

The entry `mncs:0.2:function:mncs.compiler.bodies.v1::main` renders a half-open range of functions in a reviewed SSA graph. It consumes the measured DAG, a native offset directory, the native C type table, a formatting catalogue and two ordinals. It has no filesystem access or general-purpose host callbacks. No rendered function, prototype, C file, ELF or lowering trace is an input.

The graph dictionary is resolved at execution time. The [four-graph validation](../../../evidence/convergence/onward/bodies/README.md) covers the compiler and three independent modules. Each new input requires an authenticated graph, matching index and matching type table. Use a new private directory with immutable regular files for every filesystem operation. Bind the SHA-256 grants to those same files. Do not accept user-provided unverified graphs, offset directories, type tables or templates. Renew review for another graph, dictionary, compiler, target or template set.

## Checkout index example

For each letter a through x, place only the 79,568,401-byte section b into a fresh directory. Run this application once per directory with the letter as the sole argument. ROOT, CLI, LIB, CACHE and WORK denote absolute compiler, runner, Stdlib library, runner cache and private directory paths. The cache must be outside the private directory.

```
"$CLI" run-app "$ROOT/tools/construction/bodies/index.json" --cache-dir "$CACHE" \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root="$WORK" \
  --grant-sha256 inputs="$WORK/b" -- a </dev/null
```

Require exit zero and OK for every part. Concatenate ia through ix in letter order to i. Each part scans at most 51 × 1,024 windows of 64 bytes. Every object opening marks a node in this measured DAG. The sole quoted null variant occupies a single window and contributes a node as well. The last part adds a sentinel. Check i before use. There are 1,052,085 little-endian u32 values. Entry k is the offset of node k and the next offset minus one is its exclusive end. This format also serves the type registration pass.

## Native lowering

Use these ordered project sources with the same qualified bootstrap as the other Gen 10 projections. Their snapshot labels use the prefixes 00_ through 05_ respectively.

1. [reader.mncs](../registration/reader.mncs) reads the two measured sections.
2. [stream.mncs](stream.mncs) renders numbered [forms](forms). A dollar sign and digit insert one argument verbatim. A final at-sign suppresses the newline and logical line increment, allowing long signatures and calls to cross rows.
3. [layout.mncs](layout.mncs) binds the call table, graph identities and C names. Slot order follows inputs, then parameters and instruction results in block order. Block parameter ordinals can differ from the printed identity suffix.
4. [flow.mncs](flow.mncs) marks all branch targets, handles nested bounded iteration resets, and preserves simultaneous argument assignment by capturing every incoming value before publishing any of them.
5. [instruction.mncs](instruction.mncs) selects scalar, aggregate, finite, sequence, conversion and call rules for this artifact. Temporary names use the logical line before the first emitted instruction fragment.
6. [bodies.mncs](bodies.mncs) drives function and block traversal and reports the next ordinal and failure code.

Use the existing gen9._compile_snapshot API with retained SSA and the qualified checkout ELF. Project the admitted helper with the existing C11Emitter bootstrap compatibility mode and emit_runtime_binary with strict input, then build with GCC using -std=c11 -O1 and -lm. This step still requires the existing bootstrap. The projected executable accepts a binary input path and an optional JSON output path.

The input is the output of [graph framing](../registration/frame.json) followed by [suffix framing](../registration/suffix.json). The first operation uses b and i as the ordered digest grants. The second uses t and forms in that grant order, with the decimal first and exclusive end ordinals as arguments. Both use the same runner flags as the index. Each produces z in a separate private directory. Each of b, i, t and forms is a sequence of blocks with up to 4,096 pages of up to 4,096 bytes. All counts and ordinals are little-endian u64. The last two words contain the requested function range.

The output envelope contains a status and a value with error, next_id and batches. Require process success, status ok, error zero and next_id equal to the requested end. Decode the bounded byte rows in order. For example, for the first range the existing transport tools can check and extract the result as follows.

```
jq -e '.status=="ok" and .value.error==0 and .value.next_id==48' answer.json
jq -j '.value.batches[].pages[].rows[]|implode' answer.json >first.final.out
```

Use the contiguous ranges in [the execution record](../../../evidence/convergence/scale/bodies/README.md). Concatenate only in ordinal order. Every nonzero function ordinal owns its two leading line feeds. Compare p5 to the full 31,517,517-byte reference digest before handing it to [construction](../chain/README.md). A worker can retry independently with identical inputs. Discard partial results after interruption, any trap, an unsuccessful range or a digest mismatch. The graph, index, table, source closure, templates, bootstrap identity and range jointly determine reuse.

The profile has room for 4,096 functions, 8,192 local slots, 1,024 blocks and 1,024 instructions per block. The driver accepts at most 1,024 functions and 524,287 output fragments per invocation. The qualified ranges keep the projected arena bounded. The authenticated type layout, known operation set, printable identifiers, unique definitions and exact final measurement are necessary assumptions. The helper does not validate arbitrary SSA or confer authority to change the compiler.

## Dynamic dictionary

The index must contain a little-endian u32 start for every node in order and a final exclusive sentinel. The root object is the last node. Field lookup compares the exact length, string kind and every byte of the referenced key. In the checkout the root key functions occurs at node 2,769. In the interner modules it occurs at node zero. Zero is a valid key. Only a zero cursor denotes the exhausted position when iterating children.

Function count is obtained by walking the root functions array. Each callee is resolved by its semantic identity and the runtime type table carries its own row lengths. Up to 1,024 type rows with nonempty names up to 96 bytes are supported. A partial row, an out-of-range endpoint or an unbound callee causes refusal. Only complete nonempty outputs passing the requested end, error and independent digest checks are usable. The scalar extension adds checked unsigned 16-bit narrowing and lexicographic byte-sequence comparison. Empty sequence construction uses a null data pointer. The base forms file stays byte-identical.

This is a bounded lowering profile. It assumes trusted compact SSA 0.5, postorder nodes, object fields fitting the 32-entry search, short unescaped names, a single result per callable and supported scalar, record, finite, sequence and control operations. Integer arithmetic here uses the 64-bit form. A distinct target, width or operation set needs further qualification. Run the dictionary regression without a process grant from the Compiler checkout.

```
"$CLI" run-app tools/construction/bodies/controls.json --no-cache \
  --library "$LIB" --step-budget 128000000
```
