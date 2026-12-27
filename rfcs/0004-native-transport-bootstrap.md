# RFC 0004 — Bootstrapping native compiler transport

## Scope

The experimental Gen 9 and Gen 10 drivers need project descriptors before
they can invoke the compiler. They need specialization names and canonical
types and artifact layouts before they can seal its output. Compiling these helpers on demand would
require the same transport that the build is trying to obtain.

## Decision

Keep a compressed VM seed and a receipt for each of the forty MNCS entry
points. The Gen 10 producer and its ordered source closure determine each
seed. Using the seeds does not add a dependency on an installed Gen 10
executable to the Gen 9 bootstrap. Requalification requires the producer,
the matching standard library and independent VM admission.

A cold build checks compiler source and uncompressed artifact identities,
then checks C11 and executable digests before publishing the executable
by atomic replacement. Concurrent compilers may duplicate this work. All
published bytes must agree. A failed build leaves the previous file intact.
The Gen 9 selected-product provider includes all forty receipt digests and
the generated scalar, conversion, aggregate, control flow, type layout, runtime, C11 admission, DAG admission and provider product catalogue digests in its producer identity. A changed
receipt invalidates selected products. The provider also includes the
digest of the frozen scheduler pages. Only the sorter and scheduler cold
builds use these exact request and response pairs. A missing input fails
the build. Reproduce the pages with the qualified scheduler before
changing either seed and check both C and ELF identities.

The sorter, scheduler and integer emitter consume a second projection of
exact integer statement requests during cold builds. Reproduce these
statements with the qualified integer emitter whenever those seeds or
the scalar catalogue change. The provider includes the projection digest.
Normal builds retain up to 8,192 immutable integer statements keyed by
operator, intent, width, signedness, direct-add setting and emitter profile.

The sorter, scheduler, integer emitter and scalar emitter use the
[scalar bootstrap projection](../bootstrap/c11_scalar.json) during cold
builds. Regenerate its 18 requests with the qualified scalar emitter
when those seeds change. Verification binds the emitter, operator and
conversion sources and checks every projected result against native
execution. Ordinary builds dispatch to the scalar executable.

The [aggregate selector projection](../bootstrap/c11_rule.json) binds 100
requests to indices in the ordered aggregate catalogue. The sorter,
scheduler, integer emitter, scalar emitter and selector itself consume
these indices during cold builds. Regenerate them with the qualified
selector when any of those seeds change. Check each request against
native execution and reproduce the five ELF digests before promotion.

The [aggregate binding catalogue](../bootstrap/c11_bind.json) is the
zero-input result of compiling the aggregate rules with the MNCS binder.
It records both source hashes and the artifact identity. The independent
VM must reproduce every part and operand selection. Variants of a tag
share their operand sources so the adapter can collect observations
before requesting the variant index. Storage mode 1 inspects the first
input and mode 2 inspects the result. Invalid or oversized templates
fail catalogue loading. Slot names are bounded to 16 bytes and the
limits apply to templates only. Bound text remains opaque and may
contain braces. The provider includes the catalogue digest in its key.

The [constant projection](../bootstrap/c11_constant.json) records the
statement and byte eligibility for 124 distinct requests from those five
seeds and the constant emitter itself. Reproduce each request with the
native emitter and check all six cold builds after changing any of them.
The projection binds both the constant emitter and control flow source.

The [transfer projection](../bootstrap/c11_transfer.json) supplies 163
pages to those six seeds and the transfer emitter during cold bootstrap.
Each key identifies a terminator, arm, argument and parameter counts,
and move cursor. Validate every page against the native emitter and
rebuild all seven binaries when updating the projection.

The [function frame projection](../bootstrap/c11_frame.json) supplies
72 pages to the seven preceding seeds and the frame emitter. Each page
binds a form name and a base ordinal. Verify all pages against native
execution and reproduce all eight ELF digests after changes. A single
seed name now identifies which projections a cold build needs. Earlier
emitters can execute while the current and later ones use projections.

The statement renderer receives up to six distinct moves with each
transfer line. The cursor ranges over captures followed by commits,
so a page straddling the two phases can refer to both high and low
ordinals. The renderer reads decimal indices with checked arithmetic
and selects each source argument, parameter or type by absolute index.
An unresolved binding rejects the entire page.

The same renderer splits signature and opening templates at the
argument or signature placeholder. Part 0 renders a whole line, part 1
the prefix and part 2 the suffix. Parameter fragments keep their
frame-supplied separators. The adapter concatenates fragments without
newlines before assigning body line numbers.

The [declaration projection](../bootstrap/c11_declaration.json) contains
seven distinct layouts for those eight seeds and the declaration emitter.
Its source checks cover the emitter and the type catalogue. Reproduce
the seven results and all nine cold binaries when changing the seeds.

The [SSA registration projection](../bootstrap/c11_register.json) binds
117 request digests to slot lists for the nine preceding seeds and the
registrar itself. Capture the exact requests while rebuilding all ten
binaries, check their ELF digests, then verify each recorded slot list
with the qualified registrar. Ordinary builds invoke the native tool.

The [historical codec traversal projection](../bootstrap/c11_codec_walk.json)
retains 15 reference action lists for regression tests. The walker imports
the planner and the 57 codec forms directly, including during cold
builds. Its receipt covers all three source files. The historical
codec form catalogue is now a test fixture. Compare the reference actions with the standalone
planner and reproduce all eleven cold builds when changing these seeds.

The [driver projection](../bootstrap/c11_driver.json) contains the single
standalone driver plan shared by the eleven preceding seeds and the
driver planner. Verify the planner and runtime source hashes, reproduce
the plan with the native tool and compare all twelve cold ELF digests.
Embedded adapters and the JSON byte-page writer use live plans.

The [function body projection](../bootstrap/c11_body.json) stores 121
plans for the preceding twelve seeds and the body planner itself.
The request digest covers the current block and region, live and pending
flags, first-page flag, declaration counts and the observation sequence.
The low byte identifies the observation or action and higher bits carry
an ordinal or count. A block transition flushes pending increments before
its instructions and terminator. A function end flushes the final block.
The cold-build test forbids dispatching the planner during all thirteen
builds and compares every recorded plan with live native output. The
provider includes the projection digest in its cache identity.

The statement renderer binds up to 4,096 fragments per request.
Ordinary templates hold up to 1,024 bytes, with 128 bytes per generated
identifier, type or decimal bound. Aggregate fragments use the compiled
spans and up to 16 named bindings. Each fragment carries up to eight
128-byte items. Parts 3, 4, 5 and 6 indicate a whole line, its first
fragment, a continuation or its last fragment. MNCS writes the prefix
once, inserts comma-space only between list items and writes the suffix
once. Field bytes concatenate directly, even across a UTF-8 boundary.

Parts 1 and 2 select the prefix and suffix around a signature, argument
list, member list or field identifier. A declaration carries its name
or discriminant in the output slot, its pointer alias in operand A and
its element type in the type slot. The adapter inserts field identifiers
unchanged between fragments, so braces in those names are never parsed.
Member lists can span requests without changing the order of definitions.

Part 7 resolves named slots using the binding table alone. Unknown
names fail even if they coincide with positional operands. Part 8 supplies one
link per named binding in the span table, with identical keys in order.
An empty link selects the supplied binding. Two little-endian bytes
select an earlier row within this page. A self reference, forward
reference or mismatched key invalidates the page. The renderer strips
the transport delimiter and copies completed values up to 128 bytes.
A longer value or one containing NUL retains the caller's fallback
binding. This prevents a placeholder from being interpreted in a
different row's namespace.

The host queues expressions before their uses and supplies completed
values from earlier pages. Fallback bindings contain a key between NUL
bytes. Literal C templates contain no NUL. Part 4096 schedules pending rows. Each
binding contains a key and either an empty link or the two-byte index
of an earlier pending row. MNCS scans the template spans and returns
two base-128 digits, least significant first, for the dependency depth, followed by
one binding index per occurrence. This encoding excludes byte 255.
Unused keys create no edges. The first batch has depth zero. Every
dependent row runs one batch after its deepest referenced predecessor.
Missing slots, unfinished keys and invalid references fail the page.

The adapter groups rows at the returned depths and sends only slices
of the requested binding. The renderer numbers successive runs,
starting with the leading literal at 9 and the first binding at 10. MNCS scans the template
for delimiters, validates the requested key and emits the corresponding
slice of the binding table. Subsequent slices repeat the same part.
Empty slices contribute no bytes. Values can contain NUL and span
multiple pages. The adapter concatenates the returned bytes before
UTF-8 decoding and restores indentation that exceeded the template limit.

Each result fragment occupies at most 2,048 bytes including the delimiter.
The byte writer replaces its final LF with 255, which cannot appear in
UTF-8. This preserves embedded newlines. The adapter rejoins fragments
before decoding and retains original line positions for temporary names.
A binding error produces status one with no partial chunks.

The renderer participates in compiling itself. Cold builds verify its
[compressed C projection](../bootstrap/c11_render.c.gz) against the
receipt before compilation. The bootstrap test rebuilds the executable
without tool dispatch, then re-emits C from the admitted VM seed and
compares the exact bytes. The decoder, renderer and codec walker can run
during cold emission of the ordering seeds. The walker also uses a
[verified C projection](../bootstrap/c11_codec_visit.c.gz) because emitting
its own input reader and output printer requires the walker itself.

The walker consumes blocks of up to 4,096 nodes. Each node supplies a
type or member kind, a contiguous member range, a child target, boxing
and helper publication flags. The walker checks sequence targets for
byte storage and scans one variant per transition to detect populated
payloads and final self references. These decisions and the current
member position survive suspension in the frame. Each page executes
at most 512 transitions. When the 256-frame stack fills, the adapter
saves the prefix and sends up to 128 active frames on the next call.
A page records newly registered helpers before descending. The adapter
carries registrations into later pages. Each frame carries its type owner, variant and
field indices, expression slot, output body and indentation. A type
visit advances the expression slot. Members retain the parent slot.
Body zero selects the caller. A helper uses its graph index plus one.
An absolute margin excludes the caller's indentation. The walker
handles entry, return and indentation changes internally.

Each output event contains that context and the chosen C text. Operations
1 and 2 emit lines and child expressions. Operation 6 opens a helper and
includes its prototype. Operation 7 closes the body. Operation 8 pairs a
tail continuation with the expression to substitute. The adapter stores
expressions and bodies by index and preserves logical line numbers.
Invalid references fail the page without returning partial events.

The [combined input entry](../src/compiler/c11_input.mncs) imports the
schema, value and wire modules. The host sends declarations, observations,
byte runs and any resumed frames. Only the last block of each table can
be short. The input entry derives the arity from the root declaration,
carries both builders’ cursors across blocks and sends their tables
directly to the walker. A failed builder returns no output or frames.
Independent builder seeds remain available for qualification. The combined
entry needs a 2,000,000-byte decompression limit and no cold projection.

The combined entry resumes the walker against the same tables until it
finishes or fills 32 pages. A page consumes up to 128 tail frames and
returns up to 256. When the result crosses the 4,096-frame boundary,
MNCS saves a full block and keeps the remainder in the tail. Emptying
the tail immediately restores the newest saved block. Thus a returned
empty tail signals completion. The 4,096 saved blocks plus the tail
cover the maximum node count and an extra case frame.

The continuation includes the cumulative item count for the current
group of roots. The encoder uses it to locate invalid items across
calls and discards the failed batch. Python serializes the complete
continuation without choosing which ancestors to retain.

**Repeated array limit.** The first continuation implementation used a
flat buffer initialized with `[empty; 8192]`. The qualified VM emitter
rejects this with error 4. Its repeated-sequence check in
[vm_emit](../src/compiler/vm_emit.mncs) caps the bound at 4,096.
Keeping chunks in 32 pages of 256 preserves the output capacity and
avoids repeatedly copying a large flat array. A diagnostic naming the
bound would help identify similar failures during compiler development.

The [argument schema builder](../src/compiler/c11_schema.mncs) receives
type declarations in first-reference order, followed by their edges.
Declaration ordinals stay stable for forward and recursive references.
The edge cursor starts at the declaration count and advances by each
aggregate’s member count. Sequence bounds consume no edge slots. The
builder rejects overruns, incomplete ranges and targets outside the
declaration prefix. The adapter discards the table on any page error.
This tool runs only for supplied arguments and embedded cases. No cold
bootstrap projection is needed.

The [value builder](../src/compiler/c11_values.mncs) accepts pages of
up to 256 observations. Its child cursor starts after the root prefix.
The run cursor starts at zero and advances by the number of 256-byte
chunks consumed by each contiguous sequence. These cursors are independent
of the schema. Each observation must already be reachable, and both
cursors must consume their tables exactly. An arity or range failure
discards the batch before encoding. Bare numeric observations preserve
both their floating-point bits and integer conversion status until the
walker selects the declared type. Like the schema builder, this tool is
only used with supplied arguments and needs no bootstrap projection.

The [wire encoder](../src/compiler/c11_wire.mncs) imports the argument
walker and serializer. It consumes actions in the same process, including
partial byte runs that resume on another page. Schema indices use 24 bits,
so frame schema 16777216 is reserved for embedded case sequencing.
An empty stack starts a batch. Its first ordinal, root count and suite
size determine whether to emit the switch header and default branch.
The host relays continuations and joins finished chunks. Building a standalone
runtime needs no case inputs, so this tool requires no bootstrap projection.

**Open compiler pressure on record equality.** In the Gen 10 closure
for [case_boundaries](../tests/c11_wire_tests.mncs), comparing the returned
chunks directly (for example, `start.chunks[0] == empty.chunks[0]`) causes
native VM emission to reject the project with error 1 and no location.
Removing `.data` from the three chunk comparisons reproduces this with
the wire test command in the [generation guide](../docs/GENERATION-9.md).
Comparing the byte sequences covers the only current field. Future fields
would need separate assertions. This affects test authoring. Compiler
diagnostics should identify the unsupported comparison and its type.

An in-process cache of decimal spellings and suffixes holds immutable
results for at most 1024 Nat tuples. A second cache holds up to
4096 type and instruction encodings. The key includes both wire types,
opcode, operation code, immediate, Boolean flag and operand count.
The layout cache holds up to 32 immutable JSON fragments keyed by section
and presence flags. Nominal schema references stay local to the current artifact.
Restart the process on tool upgrades.

The operator, conversion, aggregate, control flow, type layout, runtime, C11 admission, DAG admission and provider product catalogues have no runtime inputs. Their VM
outputs are projected into checked-in JSON so the C11 bootstrap can select operations
without invoking the very backend being constructed. Each projection pins
the source and VM artifact identities. The consuming code checks its SHA-256
before using any token in generated C11.

The C11 admission projection invokes the same evaluator as the standalone
policy entry. A host call or effect takes priority over an unsupported
operation even when the unsupported operation appears earlier in SSA.
The adapter still enumerates instructions and extracts type observations.

The compatibility emitter settings apply only to the frozen compiler
rebuilds. The helpers use the current reader, which requires exact input
consumption. The pinned compiler hashes remain unchanged.

## Qualification and limits

Follow the [transport checks](../docs/GENERATION-9.md#native-project-encoding-and-specialization)
to reproduce all forty seeds. Compare each artifact to its receipt and run the
Gen 10 two-stage rebuild. Check the historical producer-specific artifact
hashes independently and require identical C11 and executable bytes.

The [project assembler](../src/compiler/project_input.mncs) binds each
label to a list of 1,024-byte pages with a possibly shorter final page.
It derives live lengths, validates the snapshot and writes the same bytes
it hashed. A successful response begins with zero and one raw digest per
source. The compiler input follows in dependency order. The first two
blocks hold digests and descriptors, up to 64 blocks hold framed source
pages and the last block holds the target. On rejection the only bytes
are one and the diagnostic code. The host bounds the request before
dispatch and separates the digest prefix from the compiler input.

Project planning examines at most 64 labels and emits at most 64 descriptors
of 560 bytes each. Specialization accepts the emitter's 64 Nat arguments
and hashes at most 1727 canonical bytes. Host process startup occurs once
per project, uncached nonempty argument tuple and uncached encoding request.
The driver bounds each invocation to 30 seconds. No network service or shared cache
participates in these computations.

Each identity request carries up to 256 base names and suffixes. A
rejected page returns only the successful prefix and an error code.
The full closure shares one interning pass for specialized identities
and another for module owners, so a page boundary cannot reset uniqueness.
The declaration lookup table is local to the artifact being packaged.

Record and finite schema selection separates source positions from stable
identity order. The planner assigns wire indices in source order and emits
one body and metadata pair at the end of each identity group. Only the
next row's first-occurrence label crosses the page boundary. Host storage
still binds indices to opaque declarations and holds the field lists.

Digest requests cover at most 262144 bytes. Each nonfinal request must
advance by a positive multiple of 64. MNCS checks alignment and the maximum
representable SHA-256 bit length before finalization. Bootstrap checks of
seed and executable bytes remain independent of the digest executable.

Stage-0 consumes the admission catalogue. The C11 backend uses the
MNCS decoder to validate the graph before constructing values. A header
event with low byte 4 carries the root index above that byte and the node
count in the parallel column. The decoder requires a nonempty graph with
its root last. It returns 256 binding choices indexed by the presence of
S, N, B, A, O, N.I, N.F and the bare Null marker, in that bit order.

Zero closes a node. An edge carries its child index above the low byte.
Bits 0 and 1 mark an edge and an object key. Bits 2–4 report the key
observations and bit 5 reports a previously set reference slot. The host
stores these slots, compares raw key strings and supplies older summaries.
The decoder resolves same-page references and carries unfinished sizes
and depths across pages. Each edge charges its child's entire expansion.

Event 6 ends the graph. The decoder checks that all declared nodes closed
and exactly one node lacks a parent. This proves reachability because all
edges point backward and the last node cannot have a parent. Only then
does the adapter bind the selected operations to host values. A graph
error therefore takes precedence over a malformed numeric conversion.

The decoder cannot admit its own seed on a cold build. Its compressed
[C projection](../bootstrap/artifact_decode.c.gz) must reproduce the C
digest in the decoder receipt before GCC runs. The regular seed and ELF
checks still apply. The bootstrap test regenerates the projection from
the admitted seed and compares all bytes. Recreate the projection with
gzip without a timestamp whenever the qualified C output changes.

The encoder reports null, array open, close, object open, boolean,
integer and string as events 0 through 6 respectively. The MNCS walker
retains the container type and object key/value phase across pages.
A close derives its tag from that frame. Scalar and container tags travel
with postorder positions so interning and serialization agree on type.
The host still supplies scalar payload bytes and stores child indices.

Native DAG routing emits survivors in input order as it interns each
64-row block. Only the local equality lookup uses collision chains.
The adapter stores survivor positions in the indicated buckets and
passes 257 occupancy bytes to the next page. Counts saturate at two.
The final page schedules every bucket that reached two, including
buckets with no survivors on that page. Single-page passes produce
representatives directly. The compactor resolves indirect links in height order before
parents consume their child identities. Final compaction requires direct
local links and returns dense IDs. Host memory still holds pending keys
and the result of each completed page.

The writer accepts ASCII and little-endian UTF-16 fragments. The host
splits on 256-byte boundaries and submits a page at 4096 events or
65536 bytes of text, with at most 255 extra bytes in the last event.
A 1540-byte result span fits 256 six-byte escapes, comma, quotes and
colon. The writer carries punctuation state between pages. The C11
backend enables byte pages for the artifact writer, project assembler and statement renderer.
This driver writes the state byte and all returned spans before releasing
the input. A write or flush failure rejects the page. The ordinary JSON
driver stays available for independent result comparisons.

Artifact ordering uses stable bottom-up merge passes. Keys are unsigned
numbers, UTF-8 chunk vectors or structured specialization fields.
The adapter supplies at most 256 rows from each side of an external
merge. Equal keys take the left row first. For oversized strings the
adapter obtains native ranks for distinct chunks before comparing the
rank sequences. Cold compilation of the sorter and scheduler uses the preordered
fields of the pinned artifacts. Both C and ELF digests must match before the first invocation.
The cache stores only immutable name tuples, never
values from a prior object.

The C11 emitter, process driver, container enumeration, decoder traversal and page storage still require host code.
These seed checks establish reproducibility for the qualified toolchain.
They do not establish canonical promotion, cross-platform reproducibility
or the absence of host dependencies.
