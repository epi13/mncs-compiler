# Generation 9 experimental compiler

## Default native bootstrap

The default bootstrap uses the [compressed VM seed](../artifacts/gen9/compiler.artifact.json.gz)
and [two independent native outputs](../evidence/gen9-native-20261225/isolated-rebuild.json).
Its SHA-256 is `6cbe1fa03ce043a3d39aac834f2d44bd3fb68a8e1d8559f49de8c8ad8fab229f`.
This seed records the native entry and source closure. The older experimental
candidate below includes historical Stage-0 lowering references. Both emit
the same C11 and the same ELF on the qualified host. The seed's different
provenance changes its sealed VM identity.

From a clean checkout with Python, GCC and an installed canonical VM, run

```bash
set -eu
tools/bootstrap.sh
vm=../mncs-vm/target/release/mncs-vm
python3 tools/gen9.py --vm "$vm" --output .build/add3.json \
    --target mncs:0.2:function:mncs.vmcorpus.arith.v1::add3 \
    ../mncs-vm/tests/corpus/arith.mncs
# For this historical source rebuild use the Gen 9 checkout at a543560.
python3 tools/rebuild_gen9.py --seed .build/gen9/stage3.elf \
    --std ../mncs-stdlib/library/std --vm "$vm" --work .build/reproduction
```

Use fresh output paths. The driver accepts up to 64 sources in dependency
order with the root last, up to 1024 pages per source and 4096 pages total.
It prefixes names with an ordinal so snapshot identities sort in dependency
order. It refuses unknown seed bytes and missing callable identities. It
publishes only a matching, independently admitted artifact. The compiler
requires a host that reproduces the qualified ELF. An unsupported compiler
or platform fails closed.

## Native project encoding and specialization

[Project wire](../src/compiler/project_wire.mncs) checks source identities,
page budgets and the exact number of live bytes on each page. It produces
the snapshot header, descriptors, page count, root entry and ordered source
digests from the same pages. The project hash includes each file length
as a big-endian u64 before its contents. Individual hashes cover only file
bytes. Both streams use the shared MNCS block compressor. The [project assembler](../src/compiler/project_input.mncs)
receives pages grouped by source and derives the descriptor lengths.
It writes a status byte, one 32-byte hash per source, and the complete
compiler input. The host separates the hashes and passes the remaining
bytes directly to the compiler. The [assembler replay](../evidence/gen10-native/project-input-replay.json)
checks the pinned Gen 10 source bundle, partial pages, 64 sources and
the full 4,096-page input.
The [snapshot replay](../evidence/gen10-native/snapshot-replay.json) checks
the compiler's 15 source hashes, input bytes and emitted wire.

[Specialization](../src/compiler/specialization.mncs) formats up to 64 Nat
arguments, hashes their canonical bytes with the MNCS standard library and
returns the entry suffix and decimal spellings. Calls and declarations
use the same implementation. Only the immutable result of a Nat tuple is
cached. The caller supplies the base name separately.

[Callable identities](../src/compiler/artifact_identity.mncs) validate the
function prefix, split at the last module separator and enforce single-module
ownership when requested. The same specialization suffix feeds declarations
and generic calls. The tool constructs the SSA, semantic and test identities
from byte spans in pages of 256 declarations. The native interner and
compactor identify repeated specialized names and the first occurrence
of each owner across all pages. The adapter rejects a missing declaration
index, binds generic calls to the corresponding declaration and supplies
the test declaration digest. The [callable replay](../evidence/gen10-native/callable-replay.json)
compares dispatch counts on the same compiler input. The [identity replay](../evidence/gen10-native/identity-replay.json)
covers the 512-byte input boundary and full compiler artifact admission.

The [provenance emitter](../src/compiler/artifact_provenance.mncs) derives
the semantic and SSA module IDs from the UTF-8 root and the tagged closure
or source digest. It supplies single-module and project producer defaults,
formats lowering references and joins generic argument spellings. Input
pages hold up to 256 requests. A continuation flag keeps the declaring
module list intact across page boundaries. Python supplies the ordered
fields, hashes the serialized closure with the native digest tool and binds
the returned references. The historical transport label is part of the
sealed bytes. The [provenance replay](../evidence/gen10-native/provenance-replay.json)
records the compiler comparison and VM admission.

The [symbol emitter](../src/compiler/artifact_symbol.mncs) constructs SSA
value, block, instruction, iteration and result identifiers and the host
capability and effect names of specialized functions. Python groups repeated
requests into pages of up to 1,024 distinct symbols and binds the returned
strings into the artifact. The [symbol replay](../evidence/gen10-native/symbol-replay.json)
records the complete compiler byte comparison and independent admission.

The [nominal schema planner](../src/compiler/artifact_schema.mncs) consumes
stable identity order and first-occurrence labels from the native sorter
and interner. For each record or finite type it selects the first body
and the last lookup metadata. A lookahead label keeps a group spanning
512-row pages open. Index assignment follows declaration order and
preserves explicit zero. Missing indices default to one-based positions.
The adapter binds selected rows and retains the final binding for reused
wire indices. The [schema replay](../evidence/gen10-native/schema-replay.json)
checks the full compiler and 30 generated tables.

[Artifact type encoding](../src/compiler/artifact_type.mncs) handles the 12
VM type kinds. It emits ordered JSON for the selected SSA type and
validates each bound. A nominal leaf reserves an empty object. The
adapter resolves the schema index and inserts the full identity and name
into a fresh object for each artifact. The shared encoding cache holds only
the original immutable bytes, so reusing an index in another artifact
cannot change its meaning.

The same encoder produces integer, Boolean and floating-point constants,
conversions, selections and six sequence instructions. It checks ordinary
constructor arity and expands a compact run only when one input represents
257 through 4096 elements within the declared bound. The adapter binds
both nominal slots before expanding the operand list. The
[Gen 10 replay](../evidence/gen10-native/instruction-encoding-replay.json)
records the resulting second-stage artifact and VM admission.

The [instruction planner](../src/compiler/artifact_instruction.mncs) selects
the encoding route, immediate fields and nominal schema for each opcode.
After lookup it selects the ordered slots for explicit or inferred names,
checks projection bounds and validates structured read capability names.
The host caches immutable plans keyed by wire metadata. Schema identities
and field names stay local to each artifact. A supplied variant table must
contain the requested discriminant, including for explicit projections
and tag tests. The [instruction replay](../evidence/gen10-native/instruction-plan-replay.json)
compares the previous packager on five nominal opcodes with zero to three
explicit fields, absent schemas or widths zero to four, discriminants zero
to four and both explicit and inferred variants. Each supplied finite
schema in that comparison contains the requested discriminant.

Calls, structured reads, record construction and projection, and the three
finite-type instructions use ordered JSON templates from the same encoder.
The adapter resolves schema references and binds null leaves after splitting
the template. Names containing literal null text remain intact. The
[named instruction replay](../evidence/gen10-native/named-instruction-replay.json)
checks the resulting compiler artifact.

For structural requests, opcode zero and a nonzero operation code select
a terminator (1), bounded iteration (2), block (3), function (4), value
(5) or instruction (6). MNCS selects the layout, including cycle policy
and optional sequence bounds. The adapter binds references in a fresh
tree and leaves inserted names, lists and child objects untouched. See
the [structural replay](../evidence/gen10-native/structure-replay.json).

The [C11 admission policy](../src/compiler/c11_backend_policy.mncs) supplies
the target declaration, instruction rules, limits and refusal precedence.
The [projection](../bootstrap/c11_backend_policy.json) evaluates 64 combinations
of host calls, effects, SIMD, unsupported operations, excess sequence capacity
and nonportable integer width. The adapter observes instruction tags in
both string and object form. It checks intrinsic names against the scalar
catalogue and applies sequence and width limits during type registration.
The [policy replay](../evidence/gen10-native/c11-policy-replay.json) compares
the compiler C outputs and wire bytes and records elapsed time spent in
each transport tool during packaging. Times include dispatch and I/O.

The [scalar catalogue](../src/compiler/scalar_ops.mncs) defines operator
names, valid opcode families, integer intents and C11 tokens. Its
[bootstrap projection](../bootstrap/scalar_ops.json) is the decoded result
of the zero-argument catalogue function with ASCII byte views represented
as strings. The C11 backend checks the projection and its source digests.
The VM encoder imports the catalogue directly. It selects the operation
and integer intent, checks the operand type and writes ordered JSON for
all twelve scalar families. Its seed includes the scalar source in the
verified closure and has a 4,000,000-byte decompression limit. The
[scalar encoding replay](../evidence/gen10-native/scalar-encoding-replay.json)
covers 107 combinations, compiler artifact admission and the byte comparison
of compiler C11 output against the preceding commit.

The [C11 scalar emitter](../src/compiler/c11_scalar.mncs) checks operation
names, arity and byte comparison operands. It expands operator tokens,
floating-point expressions, conversion widths and range guards. The host
supplies type facts and binds generated identifiers. The [scalar replay](../evidence/gen10-native/scalar-emission-replay.json)
compares 82 operation cases and 1,310 conversions across both profiles.
The scalar seed has a 3,000,000-byte decompression limit.

The [C11 integer emitter](../src/compiler/c11_integer.mncs) imports the
same operation catalogue. It checks the width, selects the intent, computes
masks and signed bounds, and supplies the complete C statement. Python
binds only compiler-generated names and the output type. The sorter,
scheduler and integer emitter bootstrap with [eight exact requests](../bootstrap/c11_integer.json).
Cold builds check the projection and both source identities. The integer
seed has a 2,000,000-byte decompression limit. The [integer replay](../evidence/gen10-native/integer-replay.json)
compares all widths from 1 through 64, both signs, ten operators and four
intents in current and frozen profiles, plus opt-in unsigned checked addition.

The catalogue supplies C expressions for all ten unsigned wrapping
operators. Checked and trapping arithmetic share five guarded expressions.
Saturation clamps addition, subtraction and multiplication while preserving
division and remainder errors. The backend rejects unsupported combinations
before emitting C. Only the frozen compiler rebuilds and differential tests
use the previous unsigned runtime. The [unsigned arithmetic replay](../evidence/gen10-native/unsigned-replay.json)
records the compiler checks. The VM reproduction test compares every entry.
Signed expressions cover the same operator families. Checked multiplication
uses division guards, avoiding wider integer extensions. Saturation uses
the sign of the overflow to select a bound. Wrapping shifts reject negative
counts and reduce other counts modulo the declared width. The frozen
compiler and differential tests retain the original signed runtime.
The [signed arithmetic replay](../evidence/gen10-native/signed-replay.json)
records the cross-check against that runtime and the generated compiler.
The catalogue also defines operand counts and C statements for Boolean
and byte operations, all scalar comparisons, byte sequence comparisons,
floating-point arithmetic and intrinsics. The adapter binds identifiers
after validating the operation and operand count. The floating-point
templates reject nonfinite inputs and results and either sign of a zero
divisor. The [scalar statement replay](../evidence/gen10-native/scalar-statement-replay.json)
compares the default backend's compiler output with the qualified Gen 10
wire bytes. This separately built executable does not replace the frozen
compiler seed.

For a catalogue change, use the previous qualified checkout to compile the
new source with label `00_scalar_ops.mncs`. Regenerate the projection and
its digest together. Rebuild the artifact type seed with the updated
catalogue and verify its receipt before switching the consuming checkout.

[C11 conversions](../src/compiler/c11_conversions.mncs) selects a statement
for each source class, destination class and destination width from 1 to
64 bits. The [bootstrap table](../bootstrap/c11_conversions.json) contains
the choices, unsigned limits and ordered statement text. The frozen byte
class keeps the old widening guard. The VM reproduction test uses the
single source label `00_c11_conversions.mncs` and the `catalogue` entry.
The [conversion replay](../evidence/gen10-native/conversion-replay.json)
compares both C outputs and reuses the executable built from the identical
default C source.

[C11 aggregate lowering](../src/compiler/c11_aggregate.mncs) defines 22
statement forms for records, finite types, sequences, views, bounds,
selection and calls. The [native selector](../src/compiler/c11_rule.mncs)
checks arity, field counts and sequence lengths. It chooses storage and
copy variants from the operand facts and bootstrap profile. Its seed has
a 2,000,000-byte decompression limit. The [selector replay](../evidence/gen10-native/aggregate-rule-replay.json)
covers all 22 rules and invalid requests. The [binding compiler](../src/compiler/c11_bind.mncs)
selects the source of fields, capacity, storage and discriminants for each
operation. It compiles each statement into literal spans and named slots
and resolves doubled braces before any identifiers are supplied. The host
supplies [projected parts](../bootstrap/c11_bind.json), operand bindings
and constructor items. The MNCS renderer resolves slots, copies literal
spans and separates call arguments and static byte values. Field names
travel as opaque byte fragments without separators. The adapter repeats
constructor items in input order and rejoins fragments at their original
logical line. The [assembly replay](../evidence/gen10-native/c11-assembly-replay.json)
compares all 22 rules with the previous host assembly path.
The [binding replay](../evidence/gen10-native/c11-bind-replay.json)
compares 5,908 lines across 172 cases covering all 22 rules.
The current copy rule checks the
destination's live length as well as its declared capacity, then copies
from the original storage. The frozen form preserves historical C output.
The [aggregate replay](../evidence/gen10-native/aggregate-replay.json)
records both compiler builds and the comparison of all statement forms.

The [C11 scheduler](../src/compiler/c11_schedule.mncs) marks the entry
label and every branch destination, including targets of unreferenced
blocks. It also selects which nested counters to reset at each region
entry. The adapter supplies dense identity numbers and retains declaration
order. Each page handles up to 512 candidates and 1,024 targets or body
members. Marks carry forward when a list spans several pages.

The sorter and scheduler use [13 saved pages](../bootstrap/c11_schedule.json)
to break the bootstrap cycle. Each key is the complete binary input in hex.
The cold-build test regenerates all answers, then disables native dispatch
and reproduces both executables. The [schedule replay](../evidence/gen10-native/schedule-replay.json)
records the C, executable and wire comparisons for the full compiler.

[C11 control flow](../src/compiler/c11_flow.mncs) defines function
signatures, local initialization, constants, counters, labels, block
transfers, returns and failure statements. Each [edge description](../bootstrap/c11_flow.json)
identifies the same target during label discovery and branch emission.
The [statement renderer](../src/compiler/c11_render.mncs) binds constants,
integer and scalar operations, conversions, local declarations, input
assignments, loop increments and aggregate statements. The adapter queues a row at its original
line number and batches up to 4,096 rows across function boundaries.
MNCS inserts names, types, indentation and literal braces. It rejects
a page with a missing operand, unknown placeholder or oversized result.
The host checks the returned fragment count before replacing any queued row.
The [statement replay](../evidence/gen10-native/c11-render-replay.json)
compares 11,320 lines with the earlier formatting path and checks both
compiler profiles.

The [function body planner](../src/compiler/c11_body.mncs) schedules
declarations, input copies, counters, live labels, resets, increments,
block contents and the closing delimiter. It consumes 256 observations
at a time. The current block and any pending increment cross page
boundaries, so a region can have more resets than fit on one page.
The adapter supplies SSA objects and the scheduled operands. The [body replay](../evidence/gen10-native/c11-body-replay.json)
covers 100 generated schedules and both compiler emission profiles.

Gen 10 rejected direct equality between two bounded `u64` sequences in
the body tests with error 1. The test helper compares lengths and each
element explicitly. This preserves full sequence checks but duplicates
the comparison loop in test code. Replacing the helper call in
`empty_function` with `p.actions == expected` reproduces the frontend
limitation on this producer.

The [function frame emitter](../src/compiler/c11_frame.mncs) specializes
the first eleven forms in pages of 16 ordinals. It generates dense local
names and zero initialization, parameter separators, argument assignments,
loop counters, labels and function delimiters. Python supplies C types,
destinations and bounds. The [SSA registrar](../src/compiler/c11_register.mncs)
assigns slots in first-definition order. Python flattens inputs, block
parameters and instruction outputs and removes the common byte prefix.
Each key carries up to 4,096 chunks of 4,096 bytes. A page contains up
to 512 definitions. The registrar first compares within a page, then
compares against each earlier page, compacting slots after each pass.
Zero marks a duplicate and leaves the first definition's type intact.
The [registration replay](../evidence/gen10-native/registration-replay.json)
covers 52 cases with up to 4,097 definitions and the full compiler.
The [frame replay](../evidence/gen10-native/frame-replay.json) checks
188 cases including empty parameter lists and the final unsigned ordinal.

The [transfer emitter](../src/compiler/c11_transfer.mncs) checks branch
and return arity and emits conditional arms, jumps, returns and failures.
Each page carries up to six moves. A single cursor spans both phases, so
the final capture precedes the first assignment even across pages.
The statement renderer resolves indexed type, argument and parameter
slots against each page's move table. It also inserts branch conditions,
jump targets and return values. Missing or overflowing indices reject
the page. A signature is a stream of rendered fragments on either side
of the parameter list. The function opening wraps the completed signature,
so even a prototype spanning multiple pages occupies one logical line.
The [branch replay](../evidence/gen10-native/c11-branches-replay.json)
compares 4,425 transfer lines and signatures up to 4,097 parameters.
The [transfer replay](../evidence/gen10-native/transfer-replay.json)
compares reversed arguments through 256 parameters and checks refusals. The [control flow replay](../evidence/gen10-native/flow-replay.json)
covers backedge swaps, nested loop counters and compiler output parity.

The [constant emitter](../src/compiler/c11_constant.mncs) selects a control
flow form and writes its C cast and decimal value. Sign and magnitude
preserve the minimum signed value and all unsigned 64-bit bit patterns.
The result also indicates whether a static byte initializer can use the
literal. The host binds the output name and tracks literals within each
block. The [constant replay](../evidence/gen10-native/constant-replay.json)
covers five forms and 170 comparisons against the preceding backend.

The [argument encoder](../src/compiler/c11_arguments.mncs) writes both
standalone binary arguments and embedded case data. The [native walker](../src/compiler/c11_argument_walk.mncs)
matches record fields by key, selects finite payloads by discriminant,
checks exact and maximum sequence bounds and visits leaves in reader
order. Python flattens the schema and values into tables and supplies
byte runs of up to 256 bytes. The [wire encoder](../src/compiler/c11_wire.mncs)
binds each action to its value in MNCS and returns up to 256 finished
chunks per call. MNCS checks scalar ranges, serializes words in
little-endian order and emits C byte literals for embedded cases. Case
labels stay outside generated C. Both drivers now use the same typed
reader, function call and result writer. Incorrect argument counts and
out-of-range scalar bytes are rejected before running the program.

The [schema builder](../src/compiler/c11_schema.mncs) assigns the walker’s
numeric type tags, lays out field and variant ranges, and checks references.
Python interns source types before following their children and supplies
declarations followed by edges. The native builder processes 256 facts
per page. The [argument schema replay](../evidence/gen10-native/argument-schema-replay.json)
covers recursive payloads, reordered fields and distinct sequence bounds.

The [value builder](../src/compiler/c11_values.mncs) checks entry arity
and assigns value tags, child ranges and byte-run offsets. Python supplies
breadth-first observations, including scalar representations and field
keys. The [combined encoder](../src/compiler/c11_input.mncs) builds both
tables in blocks of 4,096 rows and passes them directly to the walker. The [value replay](../evidence/gen10-native/argument-values-replay.json)
compares the complete tables for 200 generated batches with the previous
adapter, including nested records, finite payloads and floating-point bits.

Embedded cases share one schema. The adapter sends at most 128 roots
per batch and splits a batch if its tables exceed capacity. The encoder
writes the switch, case labels, per-case data and default branch. A
reserved frame below the active root preserves the case index and
opening or closing step when traversal spills. An empty suite still
produces a valid switch. The [case replay](../evidence/gen10-native/case-replay.json)
compares binary and embedded bytes for 270 inputs and checks all 257
branches of a compiled byte echo program.

Each table holds at most 4,096 blocks of 4,096 nodes. The combined
encoder reuses those tables for up to 32 walker pages per call. Each
page takes up to 512 steps and emits up to 256 chunks. MNCS keeps
the active stack in a tail of up to 4,096 frames and spills complete
blocks as it descends. The walker processes up to 128 frames from the
tail. The adapter returns the continuation unchanged on each new call,
which rebuilds both input tables. Deep continuations therefore increase
transport cost. The [stack replay](../evidence/gen10-native/argument-stack-replay.json)
checks block boundaries and a recursive input 9,000 levels deep.

The [continuation replay](../evidence/gen10-native/argument-continuation-replay.json)
checks a 5,000-level recursive input. A sequence of 4,096 booleans now
takes one call, down from 17 in the [combined replay](../evidence/gen10-native/argument-input-replay.json).
A sequence of 8,193 booleans takes two calls.
The [wire replay](../evidence/gen10-native/wire-replay.json)
compares binary and embedded output with the previous two-tool adapter. The [walker replay](../evidence/gen10-native/argument-walk-replay.json)
covers 600 nested constructors, a 4,096-element sequence, 250 generated
comparisons against the prior adapter and a full compiler input replay.

The [argument replay](../evidence/gen10-native/arguments-replay.json)
records GCC and Clang comparisons on empty, Boolean, byte, signed,
unsigned, floating-point and sequence inputs. The typed project request
reproduced the compiler input and the streamed compiler result. Both
standalone C profiles remained byte-identical.

[C11 runtime profiles](../src/compiler/c11_runtime.mncs) select the arena,
numeric helpers, binary input driver and JSON result framing. Only the
frozen profile includes the historical arithmetic functions. The current
profile checks for unread bytes before calling the entry point. The
runtime also supplies argument initialization and the entry call template.
The current JSON driver returns failure on a short write or failed flush.
The frozen compiler retains its original unchecked output status for
reproducibility. Verify its complete output independently. The
[output replay](../evidence/gen10-native/output-replay.json) covers both
profiles, small and large writes to `/dev/full`, and the streamed compiler
result. The byte-page writer already checks its writes. The host
supplies the type graph for native reader and printer traversal.
The [runtime replay](../evidence/gen10-native/runtime-replay.json) compares
both compiler profiles and all seven bootstrap tools with their pinned C.

The [driver planner](../src/compiler/c11_driver.mncs) chooses the section
order and output path for each translation unit. It also supplies the
embedded entry template, argument aliases and checks for exact and bounded
byte spans. The host binds C names, types and bounds and inserts the
typed reader and printer bodies. The [driver replay](../evidence/gen10-native/driver-replay.json)
compares 92 generated programs and 44 refusals across both profiles.

[Typed wire codecs](../src/compiler/c11_codec.mncs) provide 57 C forms
for scalar reads, aggregate traversal, variant dispatch and JSON output.
The [codec traversal planner](../src/compiler/c11_codec_walk.mncs) chooses
forms and child visits from type facts. Its actions cover byte reads,
field separators, finite payload cases, helper registration and tail
continuations. The [native walker](../src/compiler/c11_codec_visit.mncs)
imports the planner directly. It derives bulk reads, field positions,
payload presence and recursive tail cases from graph edges. The
[graph replay](../evidence/gen10-native/c11-codec-graph-replay.json)
checks the generated code against the previous two-stage implementation.
The walker suspends parents, visits fields
and variants in order and suppresses duplicate recursive helper bodies.
The walker imports all 57 forms and returns the selected text, type,
variant, field, expression slot, indentation and destination body.
Python supplies graph metadata, stores continuation pages and collects
the resulting expressions and output buffers. The
[context replay](../evidence/gen10-native/c11-codec-context-replay.json)
compares 112 fixed and 256 randomized outputs and a recursive case. The
[walker replay](../evidence/gen10-native/c11-codec-visit-replay.json)
compares 112 reader and printer outputs and a 570-field recursive case. The [renderer](../src/compiler/c11_render.mncs)
binds named slots in all 57 forms, type names and driver templates.
MNCS reuses completed expressions of up to 128 bytes inside a page,
including across 64-row block boundaries. The adapter carries results
between pages. MNCS selects the referenced slots in occurrence order
and computes the earliest batch for each unresolved expression. The
[scheduling replay](../evidence/gen10-native/c11-spill-schedule-replay.json)
compares a 4,096-row graph with 16,091 slot occurrences against an
independent calculation covering 42 batches. MNCS scans
unresolved templates, selects named bindings and emits wide values
in 256-byte slices without rescanning inserted text. The
[wide binding replay](../evidence/gen10-native/c11-spill-replay.json)
compares 112 reader and printer outputs and 256 randomized forms. The
[path replay](../evidence/gen10-native/c11-paths-replay.json) compares
112 reader and printer outputs before and after this change. The [named binding replay](../evidence/gen10-native/c11-named-replay.json)
compares 112 reader and printer outputs against the previous formatter. The [traversal replay](../evidence/gen10-native/codec-walk-replay.json)
compares 162 reader and printer outputs including nested sequences,
recursive lists and mutually recursive variants. For recursive
inputs the walker requests a prototype before visiting payload fields.
This terminates code generation for cyclic schemas. Reading a nested value
uses C stack space proportional to its depth. The [codec replay](../evidence/gen10-native/codec-replay.json)
includes a compiled recursive list round trip and malformed input checks.

[C11 type layouts](../src/compiler/c11_types.mncs) define portable integer
storage classes and declaration forms for records, finite types and sequences.
The [declaration emitter](../src/compiler/c11_declaration.mncs) selects the
first fitting integer storage class, checks double precision and builds
the declaration templates. These include empty records, tag-only finite
types, boxed payloads, forward declarations and sequence storage. The
[renderer](../src/compiler/c11_render.mncs) binds structure names, pointer
aliases, element types and discriminants. It emits both sides of member
lists and field identifiers. Python assigns type indices, walks child
types and queues the intervening fragments in declaration order.
The [rendering replay](../evidence/gen10-native/c11-declarations-replay.json)
compares 24 declarations with the former formatter, including empty
and boxed types and lists of 2,049 fields. The [declaration replay](../evidence/gen10-native/declaration-replay.json)
compares 155 cases with the preceding backend, including a recursive type.

[Recursive type detection](../src/compiler/c11_cycles.mncs) propagates up to
64 finite roots together. Only nonempty paths count. The host extracts
nominal references, exchanges masks between pages of 512 edges until
stable and registers pointers before visiting recursive payloads. The
solver itself has no finite schema, so cold emission terminates without
calling itself. The [cycle replay](../evidence/gen10-native/cycles-replay.json)
includes a cross-page cycle and comparisons with independent graph searches. The [type replay](../evidence/gen10-native/types-replay.json)
checks both compiler C outputs and reruns the unchanged current binary.

[Artifact layout](../src/compiler/artifact_layout.mncs) emits the ordered
SSA module, nominal declarations, callable and test metadata, target
assumptions and artifact envelope. The canonical and sealed forms use
the same function. Only the sealed form inserts the artifact ID. The
adapter binds the DAG by reference. See the [layout replay](../evidence/gen10-native/layout-replay.json).

The [artifact writer](../src/compiler/artifact_json.mncs) emits JSON for
SSA and closure fingerprints, test signatures, the artifact seal and the
published artifact. Sealing follows schema order. Publication sorts keys.
The adapter enumerates containers in the requested order and supplies
ASCII or little-endian UTF-16 fragments of up to 256 bytes. MNCS checks
for printable spans and emits complete strings, escapes, punctuation and
integer digits. Pages end at 4096 events or after the event that brings
text input to 64 KiB. The C11 byte driver writes a one-byte continuation
flag and the native byte spans in order. The project assembler and statement renderer also use this driver.
Other entries emit JSON results. The [byte page replay](../evidence/gen10-native/byte-page-replay.json)
checks UTF-16 units, the frozen artifact and both compiler C outputs.
The [earlier replay](../evidence/gen10-native/writer-replay.json) used
host-side substitution of printable strings.

[Artifact ordering](../src/compiler/artifact_order.mncs) supplies stable
permutations to both DAG traversal and sorted publication. The same sorter
orders record fields, type identities, numeric discriminants, capabilities
and generic entrypoints. Generic keys compare module, function, argument
spellings, canonical arguments and SSA name in order. Each native call
sorts up to 512 keys or merges two sorted windows, stopping at the first
exhausted input. The adapter supplies fresh windows, applies the returned
indices and caches up to 1024 small object layouts. The C11 backend uses the same sorter for record and variant layouts,
cycle graph nodes and compiler names. The pinned sorter and scheduler seeds
contain canonical record layouts. Cold builds read those fields in stored
order and check C and executable digests before first use.
The [ordering replay](../evidence/gen10-native/order-replay.json)
covers uneven runs, duplicate keys, Unicode and the frozen compiler artifact.

[Postorder traversal](../src/compiler/artifact_walk.mncs) reads up to 4096
events per page. The adapter reports JSON types and enumerates containers
in native sort order. MNCS tracks the height and expected child of each
open frame. It rejects non-string object keys and missing values even when
a key and its value arrive on separate pages. An open event emits zero.
Every completed node emits its one-based postorder ID above bit 23,
parent slot in bits 16–23, height in bits 8–15 and ASCII tag in bits 0–7.
The adapter uses the same tag for interning and output. The
[node replay](../evidence/gen10-native/dag-nodes-replay.json) compares
63 encodings with the previous implementation and rebuilds the compiler.

[DAG interning](../src/compiler/artifact_dag.mncs) retains the first
postorder occurrence of each tagged key. The host supplies one tree height
at a time, with children already resolved. Each MNCS page compares up to
4096 keys using 256 collision chains. Only exact equality of all key chunks
permits reuse. The hash determines where to look and where to send survivors.

MNCS emits the representative of each row and two parallel lists of
survivor positions and destination buckets. Positions are zero-based
within a page. Blocks hold at most 64 rows and omit unused entries.
Reading the blocks in order preserves the first occurrence of every key.

The native interner tracks whether each bucket has zero, one or at
least two survivors across all pages of a pass. It returns the complete
list of buckets needing another pass and advances the depth through
hash octets and then exact key bytes. The adapter stores pending keys
and relays the occupancy bytes. The [routing replay](../evidence/gen10-native/dag-routing-replay.json)
compares 235,212 rows with the previous interner and an independent
first-occurrence calculation. The [partition replay](../evidence/gen10-native/partition-replay.json)
records an earlier format.

For a height spanning multiple pages, the [native compactor](../src/compiler/artifact_compact.mncs)
resolves aliases in ascending order within the height. Each link names
the same row or an earlier row, whose first representative is already
known. Imported links carry the resolved ordinal from a completed page.
The adapter maps these ordinals back to postorder positions before it
constructs parent keys. A single page already has direct representatives.
The [alias replay](../evidence/gen10-native/alias-replay.json) covers
first occurrences, randomized chains, retention masks and the compiler.

Keys longer than 4096 chunks of 4096 bytes use vectors of chunk representatives.
The [bucket replay](../evidence/gen10-native/bucket-replay.json) checks this
implementation against the full compiler artifact.

[DAG compaction](../src/compiler/artifact_compact.mncs) numbers the retained
positions in original postorder. Each page receives the count of preceding
distinct nodes and up to 4096 references. The host supplies dense IDs for
references into completed pages. These IDs are strictly below the page
base. In this final pass MNCS resolves local references, rejects forward and indirect local links,
and returns dense IDs with a keep mask for each 64 occurrences. The host
streams the indicated nodes into JSON. See the [compaction replay](../evidence/gen10-native/compact-replay.json).
The [DAG replay](../evidence/gen10-native/dag-replay.json) checks the sealed
compiler against the pinned artifact and independent VM admission.

[Artifact hashing](../src/compiler/artifact_digest.mncs) uses the standard
library SHA-256 implementation for sources, test signatures, closure and
SSA identities, and the final artifact seal. Each page contains up to 4096
full blocks of 64 bytes. A rolling 16-word schedule avoids copying the
entire schedule on each update. The [wrapping replay](../evidence/gen10-native/wrapping-replay.json)
records this optimization and its compiler output. Only the last page can carry a partial block.
The driver passes the eight chaining words to the next page and never
reuses state between messages. Bootstrap trust checks still use an
independent host digest. See the [digest replay](../evidence/gen10-native/digest-replay.json).

Thirty-six executable tools support discovery, packaging and C11 lowering. Their
compressed VM seeds in [artifacts/gen9](../artifacts/gen9) break this cycle. Gen 10 produced
the seeds for the shared Gen 9 and Gen 10 transport. The
[encoder receipt](../evidence/gen9-native-20261225/project_wire.json),
[project assembler receipt](../evidence/gen9-native-20261225/project_input.json),
[specialization receipt](../evidence/gen9-native-20261225/specialization.json),
[type receipt](../evidence/gen9-native-20261225/artifact_type.json),
[layout receipt](../evidence/gen9-native-20261225/artifact_layout.json),
[digest receipt](../evidence/gen9-native-20261225/artifact_digest.json),
[cycle receipt](../evidence/gen9-native-20261225/c11_cycles.json),
[identity receipt](../evidence/gen9-native-20261225/artifact_identity.json),
[DAG receipt](../evidence/gen9-native-20261225/artifact_dag.json),
[compaction receipt](../evidence/gen9-native-20261225/artifact_compact.json),
[inventory receipt](../evidence/gen9-native-20261225/source_inventory.json),
[map receipt](../evidence/gen9-native-20261225/source_map.json),
[decoder receipt](../evidence/gen9-native-20261225/artifact_decode.json),
[traversal receipt](../evidence/gen9-native-20261225/artifact_walk.json),
[JSON writer receipt](../evidence/gen9-native-20261225/artifact_json.json),
[ordering receipt](../evidence/gen9-native-20261225/artifact_order.json),
[schema receipt](../evidence/gen9-native-20261225/artifact_schema.json),
[symbol receipt](../evidence/gen9-native-20261225/artifact_symbol.json),
[provenance receipt](../evidence/gen9-native-20261225/artifact_provenance.json),
[instruction receipt](../evidence/gen9-native-20261225/artifact_instruction.json),
[scheduler receipt](../evidence/gen9-native-20261225/c11_schedule.json),
[argument receipt](../evidence/gen9-native-20261225/c11_arguments.json),
[argument walker receipt](../evidence/gen9-native-20261225/c11_argument_walk.json),
[integer receipt](../evidence/gen9-native-20261225/c11_integer.json),
[scalar emitter receipt](../evidence/gen9-native-20261225/c11_scalar.json),
[aggregate selector receipt](../evidence/gen9-native-20261225/c11_rule.json),
[constant emitter receipt](../evidence/gen9-native-20261225/c11_constant.json),
[transfer emitter receipt](../evidence/gen9-native-20261225/c11_transfer.json),
[body planner receipt](../evidence/gen9-native-20261225/c11_body.json),
[statement renderer receipt](../evidence/gen9-native-20261225/c11_render.json),
[function frame receipt](../evidence/gen9-native-20261225/c11_frame.json),
[declaration receipt](../evidence/gen9-native-20261225/c11_declaration.json),
[SSA registration receipt](../evidence/gen9-native-20261225/c11_register.json),
[codec walker receipt](../evidence/gen9-native-20261225/c11_codec_visit.json),
[codec traversal receipt](../evidence/gen9-native-20261225/c11_codec_walk.json),
[driver receipt](../evidence/gen9-native-20261225/c11_driver.json),
[wire encoder receipt](../evidence/gen9-native-20261225/c11_wire.json),
[argument schema receipt](../evidence/gen9-native-20261225/c11_schema.json),
[argument values receipt](../evidence/gen9-native-20261225/c11_values.json), and
[combined argument receipt](../evidence/gen9-native-20261225/c11_input.json)
pin the ordered source digests, target, producer, artifact, C11 and ELF.
The bootstrap checks local compiler sources and the decompressed artifact,
then reuses the executable only if its digest matches. Rebuilding the
seeds from source also checks every stdlib dependency and VM admission.
It requires the qualified Gen 10 executable, stdlib and VM.

The frozen compiler rebuilds select the original C11 widening guards and
input reader to reproduce historical bytes. Newly emitted programs and all forty
transport tools reject trailing input. Python still drives bootstrap, page
transport, container enumeration, page storage and C11 generation.

The [artifact encoding replay](../evidence/gen10-native/artifact-encoding-replay.json)
records the second-stage compiler outputs and the native test identities.
Run these checks from the compiler checkout with both qualified compilers
installed. Check that the seed reproduction test ran without a skip.

```bash
PYTHONPATH=tools python3 -m unittest -v test_gen9_transport test_native_vm_artifact \
    test_c11_backend test_gen9_discovery test_mncs_source test_vm_provider
export MNCS_COMPILER_CHECKOUT="$PWD" MNCS_COMPILER_GENERATION=10
std=../mncs-stdlib/library/std
../mncs-test/bin/mncs-test gen9 --dependency "$std/encoding.mncs" \
    --dependency "$std/sha256.mncs" --dependency src/compiler/artifact_digest.mncs \
    --dependency src/compiler/project_wire.mncs \
    tests/project_wire_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/encoding.mncs" \
    --dependency "$std/sha256.mncs" --dependency src/compiler/artifact_digest.mncs \
    --dependency src/compiler/project_wire.mncs \
    --dependency src/compiler/project_input.mncs tests/project_input_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/encoding.mncs" \
    --dependency "$std/sha256.mncs" --dependency src/compiler/artifact_digest.mncs \
    --dependency src/compiler/project_wire.mncs \
    --dependency src/compiler/source_inventory.mncs tests/source_inventory_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/source_map.mncs \
    tests/source_map_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/provider_product.mncs \
    tests/provider_product_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_admission.mncs tests/artifact_admission_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/encoding.mncs" \
    --dependency "$std/sha256.mncs" --dependency "$std/json_emit.mncs" \
    --dependency src/compiler/specialization.mncs tests/specialization_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/scalar_ops.mncs \
    tests/scalar_ops_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_backend_policy.mncs \
    tests/c11_backend_policy_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_conversions.mncs \
    tests/c11_conversions_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_aggregate.mncs \
    tests/c11_aggregate_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_aggregate.mncs \
    --dependency src/compiler/c11_bind.mncs tests/c11_bind_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_aggregate.mncs \
    --dependency src/compiler/c11_rule.mncs tests/c11_rule_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_flow.mncs \
    tests/c11_flow_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/c11_flow.mncs \
    --dependency src/compiler/c11_constant.mncs tests/c11_constant_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/c11_flow.mncs \
    --dependency src/compiler/c11_transfer.mncs tests/c11_transfer_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/c11_flow.mncs \
    --dependency src/compiler/c11_frame.mncs tests/c11_frame_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_types.mncs \
    tests/c11_types_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/c11_types.mncs \
    --dependency src/compiler/c11_declaration.mncs tests/c11_declaration_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_register.mncs \
    tests/c11_register_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_codec.mncs --dependency src/compiler/c11_codec_walk.mncs --dependency src/compiler/c11_codec_visit.mncs \
    tests/c11_codec_visit_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_codec_walk.mncs \
    tests/c11_codec_walk_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_runtime.mncs \
    --dependency src/compiler/c11_driver.mncs tests/c11_driver_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_body.mncs \
    tests/c11_body_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/c11_render.mncs \
    tests/c11_render_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_runtime.mncs \
    tests/c11_runtime_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_codec.mncs \
    tests/c11_codec_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_cycles.mncs \
    tests/c11_cycles_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency src/compiler/artifact_identity.mncs \
    tests/artifact_identity_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_dag.mncs \
    tests/artifact_dag_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_compact.mncs \
    tests/artifact_compact_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_admission.mncs \
    --dependency src/compiler/artifact_walk.mncs tests/artifact_walk_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_admission.mncs \
    --dependency src/compiler/artifact_decode.mncs tests/artifact_decode_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/json_emit.mncs" \
    --dependency src/compiler/artifact_json.mncs tests/artifact_json_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_order.mncs \
    tests/artifact_order_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_schema.mncs \
    tests/artifact_schema_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 \
    --dependency ../mncs-stdlib/library/std/json_emit.mncs \
    --dependency src/compiler/artifact_symbol.mncs tests/artifact_symbol_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 \
    --dependency ../mncs-stdlib/library/std/encoding.mncs \
    --dependency ../mncs-stdlib/library/std/sha256.mncs \
    --dependency ../mncs-stdlib/library/std/json_emit.mncs \
    --dependency src/compiler/artifact_provenance.mncs tests/artifact_provenance_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/artifact_instruction.mncs \
    tests/artifact_instruction_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency src/compiler/c11_schedule.mncs \
    tests/c11_schedule_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency src/compiler/c11_arguments.mncs tests/c11_arguments_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 \
    --dependency src/compiler/c11_argument_walk.mncs tests/c11_argument_walk_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 \
    --dependency src/compiler/c11_argument_walk.mncs --dependency src/compiler/c11_schema.mncs \
    tests/c11_schema_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 \
    --dependency src/compiler/c11_argument_walk.mncs --dependency src/compiler/c11_values.mncs \
    tests/c11_values_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency src/compiler/c11_arguments.mncs --dependency src/compiler/c11_argument_walk.mncs \
    --dependency src/compiler/c11_schema.mncs --dependency src/compiler/c11_values.mncs \
    --dependency src/compiler/c11_wire.mncs --dependency src/compiler/c11_input.mncs \
    tests/c11_input_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency src/compiler/c11_arguments.mncs --dependency src/compiler/c11_argument_walk.mncs \
    --dependency src/compiler/c11_wire.mncs tests/c11_wire_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/scalar_ops.mncs \
    --dependency src/compiler/c11_integer.mncs tests/c11_integer_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/scalar_ops.mncs \
    --dependency src/compiler/c11_conversions.mncs --dependency src/compiler/c11_scalar.mncs \
    tests/c11_scalar_tests.mncs
../mncs-test/bin/mncs-test gen9 --step-budget 1000000 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/scalar_ops.mncs \
    --dependency src/compiler/artifact_type.mncs \
    tests/artifact_type_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/json_emit.mncs" \
    --dependency "$std/byte_writer.mncs" --dependency src/compiler/artifact_layout.mncs \
    tests/artifact_layout_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/encoding.mncs" \
    --dependency "$std/sha256.mncs" --dependency src/compiler/artifact_digest.mncs \
    tests/artifact_digest_tests.mncs
../mncs-test/bin/mncs-test gen9 --dependency "$std/utf8_primitives.mncs" \
    --dependency "$std/utf8_scalar.mncs" --dependency "$std/text_utf8.mncs" \
    --dependency src/compiler/source.mncs --dependency src/compiler/lexer.mncs \
    --dependency src/compiler/function_span.mncs tests/function_span_tests.mncs
```

Use `tools/bootstrap.sh --stage0-reference` for legacy provider and oracle
tests. The Stage-0 source is archived in
[mncs-reference-studies](https://github.com/epi13/mncs-reference-studies/tree/9aedbdf/experimental/stage0).
## Selected VM products and native discovery

The experimental `selected-vm-artifact/1` capability accepts a JSON request
with `schema_version` set to `mncs.compiler-vm-request/2`, a root `source`
path, an optional ordered `dependencies` array of paths, and a `target`
such as `mncs:0.2:function:mncs.vmcorpus.arith.v1::add3`. Use
`python3 tools/vm_provider.py emit --request request.json --cache .build/products`.
The older whole-module provider and application builder retain their own
contracts. Gen 9 does not substitute an oracle when a build fails.

The [DAG admission module](../src/compiler/artifact_admission.mncs) supplies
decoder depth and expansion limits and object key diagnostics. Stage-0
checks the [projection](../bootstrap/artifact_admission.json). The C11
backend invokes the [MNCS decoder](../src/compiler/artifact_decode.mncs)
on pages of up to 4096 events. The decoder checks the root and selects
how to interpret each combination of node fields. Each node boundary
emits its expanded size and depth. Repeated edges charge the full child
size and count once for reachability. The host stores older summaries
and reference marks, then constructs values only after the complete graph
passes validation. The [graph replay](../evidence/gen10-native/dag-graph-replay.json)
compares values and refusals with the previous decoder and checks the
compiler artifact, generated C, executable and wire output.

The decoder limit test exposed a Gen 10 type inference issue. In a function
returning `u64`, `return 1 << 8;` produced error 1 before any block was
emitted. Giving the left operand a typed local works. This affected one
test and adds a declaration solely for inference. The [decoder replay](../evidence/gen10-native/dag-decode-replay.json)
records the small source variants and results for the compiler frontend to
investigate. The diagnostic does not identify which operand needs a type.

The [product policy](../src/compiler/provider_product.mncs) defines cache
reuse, publication diagnostics and the layouts of artifact references,
evidence references, receipt cores and products for both providers. Its
[checked projection](../bootstrap/provider_product.json) covers all 128
cache observations and 16 publication outcomes. Python takes the lock,
observes file contents and producer state, binds opaque fields, and writes
files by atomic replacement. It checks path containment before hashing
cached files. The [product replay](../evidence/gen10-native/product-replay.json)
compares both providers against the previous adapter with identical inputs
and producer identity. A change to the Gen 9 adapter updates its producer
identity and invalidates products under the prior key.

The [discovery module](../src/compiler/discovery.mncs) consumes the compiler's
paged lexer and header parser. It identifies top-level declarations and
imports, rejects duplicate declarations, records byte-based lines and
columns for the declaration and body, and emits equal-width edits for
parameterless test declarations. This index does not verify a body. The
selected compiler and VM must accept the resulting program. The [source inventory](../src/compiler/source_inventory.mncs)
hashes original files and declaration spans, emits ordinal snapshot labels,
checks duplicate modules and accounts for the closure page budget. Only
the root receives the requested target. The inventory returns a one-based
declaration index and identifies test bindings. The project wire planner
hashes the lowered bytes separately. The [inventory replay](../evidence/gen10-native/inventory-replay.json)
checks original file and declaration hashes across the compiler sources. An edit between equivalent function and test
spellings still invalidates the artifact. The first invocation rebuilds
the discovery executable from [pinned inputs](../evidence/gen9-native-20261225/discovery.json)
and checks its artifact and ELF against retained hashes.

The [source map planner](../src/compiler/source_map.mncs) matches root
declarations against pages of 4096 callable identities and supplies the
map layout. Only the first instruction of a nonempty entry block receives
a body span. An empty entry block leaves all subsequent operations synthetic.
The provider binds opaque SSA identities, preserves declaration order across
pages and rejects duplicate matches. The native digest tool seals the
canonical UTF-8 map. The [source map replay](../evidence/gen10-native/source-map-replay.json)
compares all 15 compiler source maps with the previous provider, including
modules without selected functions.

The [fragment scanner](../src/compiler/function_span.mncs) accepts source
without a module header for compiler self-consumption probes. It returns
the unique function span or a diagnostic, including failures in trailing
comments and quoted literals. Its input limits are 1 MiB of source and
1024 ASCII name bytes.

The VM checks sealed test references. The Gen 9 case fingerprint uses
original declaration bytes. Its signature hashes the selected SSA type
contract under `mncs.gen9.test-signature/1`. Do not equate these with
historical Language fingerprints. Debug maps contain root declarations,
body-entry byte anchors and SSA operation identities. Operations without
a known location have no line mapping. General effects, manifest-driven
selection and full expression spans are outside this surface.

Verify with `python3 -m pytest tools/test_gen9_discovery.py`,
`../mncs-test/bin/mncs-test gen9` and `../mncs-debug/bin/mncs-debug live
start --gen9-source FILE --callable MODULE::NAME`.

## Earlier qualification and comparison

The frozen 15-module closure at `555b52690a45f8a213ac2c786f72ab6342acde05`
reuses indexes during SSA checking while retaining page validation.
[Preflight](../evidence/gen9-native-20261225/preflight.json) verified the
Gen 8 parent and the 2,640-page manifest. The standalone native route
reached a [fixed point](../evidence/gen9-native-20261225/receipt.json).
The verified VM generation catalog remains unchanged.

| Identity | SHA-256 |
|---|---|
| Gen 8 parent | 3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f |
| Sources | b54e6748bacb0a7476a37e412fadf96b11cfc3eeccf717ee55a13d03c64e2993 |
| Native candidate | cdcfe4ca20add9075f3c7f35e8da7e2b6f4deadb6de91ca1d99d4bac36925b1e |

Gen 8 and each successive compiler were lowered to C11 and built with GCC.
All three executions produced the same 3,149-function VM artifact.
The pinned VM admitted all three. The rebuilt VM exercised the core, baseline
and diagnostic suites. The ecosystem replay began with the earlier VM
digest during a release rebuild. Treat its VM identity as the initial
observation only. The replay does not prove a single runtime throughout. VM admission and execution of compiled programs
do not demonstrate a VM-hosted compiler fixed point.

## Reproduction

Use a checkout with the parent in local custody, the locked Stage-0 probe,
the sibling VM and the compiler sources at the recorded revision. Run from
the compiler root. Each qualification command uses the development candidate
explicitly. The stored evidence check reads only the committed JSON.

```sh
set -e
# Stage only the eleven frozen inputs in an empty private directory.
snapshot=$(mktemp -d)
cp evidence/gen9-native-20261225/{receipt,stage{1,2,3}.artifact.provenance,core,rest,baseline,diagnostics,ecosystem,rollback}.json evidence/phase3-gen8-ecosystem-expansion-20261224.json "$snapshot/"
cli=$(realpath "$(command -v mncs-gen10)")
std=$(realpath ../mncs-stdlib/library)
"$cli" run-app tools/frozen_evidence/batch.json --no-cache --library "$std" \
  --grant-process process_capability="$cli" --step-budget 2000000 -- \
  "$cli" "$PWD" tools/frozen_evidence/app.json "$std" fs_root="$snapshot" \
  <tools/frozen_evidence/windows
python3 tools/qualify_gen9_native.py
w=.build/gen9-native-b54e6748bacb
python3 tools/replay_gen8_cohort.py "$w"
export RUST_MIN_STACK=16777216
qualify() {
  python3 tools/run_stage2_family_conformance.py \
    --compiler-artifact "$w/stage1.artifact.json" \
    --expected-artifact-sha256 cdcfe4ca20add9075f3c7f35e8da7e2b6f4deadb6de91ca1d99d4bac36925b1e \
    --compiler-role experimental_gen9 --development-candidate "$@"
}
qualify --output "$w/core.json"
qualify --output "$w/rest.json" \
  --target vm-batch-summary --target vm-request-policy --target cli-token \
  --target cli-schema --target cli-parse --target cli-render --target cli-dispatch \
  --target env-doctor-unavailable --target test-compile-verdict \
  --target ls-status-query --target debug-diagnostic-coherence
for suite in baseline diagnostics rollback
do
  python3 tools/run_gen9_qualification_slices.py "$suite" --output "$w/$suite.json"
done
```

The replay requires the historical source bytes or their Git history. It
restores changed files by digest into temporary storage. The frozen cohort
includes effectful cases even when fresh pure discovery excludes them.

## Results and remaining work

The 15 core outcomes matched the oracle. The 92-target baseline retains the
unsupported stdlib-core-numeric case. The 387-target ecosystem replay matched
every Gen 8 outcome across 44 repositories. All 1,522 executed cases agreed
and 13 targets refused compilation. All 17 diagnostic and recovery controls
passed. Opt-in rollback to Gen 8 and reentry preserved cache isolation.
These suites overlap. Their totals cannot be added to infer module coverage.

The VM-hosted build and independent rebuild remain outstanding. Use the
compiler succession driver with parent gen8_839a18e71119 and explicit sealing
revision 555b52690a45f8a213ac2c786f72ab6342acde05 in a retained execution
context sized for the prior 5,018-second run per pass. Verify both identities
and compare executable payloads before any change to the verified catalog.
The native receipt is separate. Keep the existing Gen 8 artifacts intact.

The crypto provider still requires end-to-end effect lowering and admission
for [CP-0033](../pressure/0033-imported-crypto-call-type-mismatch.md).
This experiment makes no claim of complete incremental compilation, general
imported nominal support, native test migration or canonical promotion.

Run `python3 tools/run_gen9_vm_succession.py` for a preflight. With a
retained job sized for both VM passes, append `--execute`. The driver
uses the verified VM parent and the frozen closure above. The VM-only
checkpoint directory separates these builds from legacy probe-bound seals.
No Stage-0 revision or executable is selected for the new build. It does not publish or promote the result.
