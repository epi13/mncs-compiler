# Sealed scalar image to static AMD64

Run python3 -B tools/native_image/check.py "$FILES" "$VM_REPO" "$LANGUAGE_LIBRARY"
on Linux x86-64. The existing source compiler produces pinned MNCSVM01.
The native MNCS emitter imports the VM decoder and shared ELF leaf encoder.
It accepts one nongeneric public entry and up to seven internal helpers.
The entry returns one u64 and accepts 0–64 u64 slots in a verified
image. Internal calls accept 0–16 typed operands, the loader limit.
The source frontend may impose a tighter bound. The image has at most
128 instructions and 64 blocks, with 64 physical slots per block. Supported operations
include unsigned u64 constants, arithmetic, bitwise operations, comparisons,
Boolean literals and logic, and u64 selection. Branches transfer exactly the
destination block's typed parameters. The emitter snapshots the arguments in
separate stack slots before writing any parameters. Every block starts with
only its parameters live. A condition requires a live Boolean in that block. Reachable failure blocks, recursive calls, effects, implicit cross-block
values and unsupported arithmetic are refused. Empty unreachable failure
blocks are permitted. The input signature is an operator obligation of the trusted
pin because bytecode does not carry complete parameter types.

The static ELF reads one little-endian stdin record of eight bytes per
entry argument (no read for zero arguments), writes
eight bytes to stdout and exits nonzero on short I/O. The fixed host I/O
belongs to this standalone filter profile. No guest effects, dynamic
linking, compiler, assembler or external linker are needed to execute it.
The build harness still needs the source compiler and research toolchain.
Cache per verified image digest, ABI, loader and emitter revision. Emission
is pure and bounded by the fixed image buffer. No partial outputs escape
on refusal. The qualification covers 24,528 input pairs per interface and refusal cases.

## Direct calls

A call must target a later function in the image. Functions partition
the block table, begin with their entry block and can branch only within
their own range. Every helper must be reachable. Two operands travel in
rdi and rsi. Other nonempty calls snapshot the arguments in the caller's
scratch slots and pass their base in rsi. The callee copies the words
into its own frame with rep movsq. Scalar results travel in rax. Each helper reserves its own 1024-byte
frame and releases it before ret. The entry retains its iteration counter
in r8d across calls. This is an internal convention for static filters.

The calls.mncs fixture covers repeated and nested calls, a helper with
two return paths and a call inside a bounded loop. The qualification
also reseals malformed images to check callee indices, cycles, argument
slots, result types and attempts to bypass a frame boundary.

## Unsigned arithmetic and predicates

The arith.mncs fixture covers checked subtraction and multiplication,
quotient and remainder, saturating addition, subtraction and multiplication,
wrapping shifts, bitwise operations and Boolean logic. Multiplication
checks the high half of the unsigned product. A zero divisor is detected
before div. Checked overflow, underflow and division by zero exit with
status 2 and no output. Saturation clamps to 0 or the u64 maximum. The
wrapping shift count uses the low six bits. Boolean operands must be
live Boolean values. This profile does not admit signed arithmetic.

## Bounded iteration and checked addition

One nonnested iteration region is supported in the public entry. Only its declared non-entry
header can be the target of a backward edge. Every visit charges the
16-bit image limit before executing the block, including the final test.
The fold fixture requires eight visits for seven updates. The executable
exits with status 3 on budget exhaustion and 2 on unsigned addition
overflow. Both paths leave stdout empty. The checked fixture now builds
successfully and tests both outcomes. Run check_source.py with fold for the direct loop experiment.

## Grant-free binary application

The native application profile removes JSON byte arrays and a host driver
from the image-to-executable step. Supply a trusted lowercase image digest
separately from the binary stdin stream. Both input and output must fit the
1024-byte boundary of filter.json. For larger images use wide_filter.json
with the patched launcher or call emit directly. Use a fresh private output path and check the exit code before use.

```sh
mncs-gen10 run-app tools/native_image/filter.json --library src \
  --library "$VM_REPO/src" --library "$LANGUAGE_LIBRARY" \
  --step-budget 10000000 -- "$REVIEWED_PIN" < "$IMAGE" > "$NEW_ELF"
```

Exit 2 indicates an invalid argument or short header, 3 a pin mismatch,
4 a rejected image or output bound. Rejection writes no executable bytes.
Run the check.py invocation above with --application for all 24,528 comparisons,
foreign pin, truncated image, altered payload, checked arithmetic and short
record tests. The files compiler is used only to produce qualification inputs.
The command above uses no Python, assembler, C compiler, linker or guest
process/filesystem grants. The Gen-10 application launcher remains required.

## Single-call bounded source experiment

Run one case at a time in an isolated high-memory workspace. From the
compiler root use the current Stdlib library for the compiler lexer.

```sh
python3 -B tools/native_image/check_source.py "$VM_REPO" "$STDLIB_REPO/library" mix
```

The pure construct entry in source.mncs takes a source key (up to 256
bytes), one source unit (up to 1024 bytes), a fully qualified target
(up to 512 bytes) and an independently trusted 32-byte image pin. It
calls the project source compiler and feeds its sealed output directly
to the VM decoder and the native emitter. No compiler subprocess, process
grant, intermediate file, external assembler or linker is used by construct.
The test harness supplies arguments and verifies the resulting ELF.
Gen-10 still elaborates and runs the construction entry on research
bytecode. See pressure/0040-native-construction.md for the high memory
cost and the scope of the measured result. Only mix is qualified through
this combined path. The harness imposes a 900-second timeout.

### Staged low-memory profile

Run `python3 -B tools/native_image/check_staged.py "$FILES" "$VM_REPO" "$LANGUAGE_LIBRARY"`
with the reviewed Linux files compiler from the Gen-10 multi-consumer
bundle. The harness checks the executable digest and grants that exact
program and a fresh private workspace. The MNCS staged_source.construct
entry retains ownership through readiness, compilation, reap, bounded
image read, digest verification and native emission. Use trusted source
paths and operator-pinned callable signatures. Never grant the compiler to
untrusted callers. Use one workspace per invocation.

The original four serial cases (mix, reuse, checked and wrong pin) took 27.75 s
with 564756 KiB maximum RSS reported by GNU time for the test process
tree. This excludes separate systemd worker units. Both successful ELFs
matched the existing pins and passed 144 comparisons each. The original
two-source grant retained its 2056-byte image. The staged mode depends
on a reviewed compiler executable. It does not reduce the monolithic
source entry's measured cost or establish bootstrap independence.

## Source construction and exclusive publication

The grant-free source.json entry compiles a single source and returns ELF bytes.
The publish/construct.json entry calls that same function directly and publishes
the result. Use a trusted Linux AMD64 Gen 10 runner with the current Stdlib and
VM sources. Set ROOT, VM_REPO and STDLIB_REPO to absolute checkout paths.
Run in a new private directory with no concurrent writers. The process working
directory and fs_root must be the same directory.

```sh
mncs-gen10 run-app "$ROOT/tools/native_image/publish/construct.json" --no-cache \
  --library "$ROOT/tools/native_image/successor" --library "$ROOT/src" \
  --library "$VM_REPO/src" --library "$STDLIB_REPO/library" \
  --grant-fs fs_root=. --grant-process protect_file=/usr/bin/chmod \
  --grant-process link_file=/usr/bin/ln --step-budget 128000000 -- \
  native_chain.mncs mncs:0.2:function:mncs.compiler.live.native_chain::reuse \
  e490e726bf8176ab96605608cb89df3fbed1b91200e8a7b680613f53869c42d3 reuse \
  <"$ROOT/tests/fixtures/native_chain.mncs"
```

The first three arguments are the logical basename, callable identity and
reviewed bytecode digest. Supply 1–1024 source bytes on stdin. The operator
must independently approve the argument count, u64 inputs and u64 result.
The constructor rejects unsupported lowering or a different payload before
publication. It uses the successor emitter's explicit type binding. The fourth
argument is a new filename of at most 64 bytes in the private directory.
The publisher checks each block of the at-most-1024-byte ELF in .stage,
applies mode 0500 and uses an exclusive hard link. It emits no success bytes.
An interrupted provider may leave .stage or a linked result. Inspect the
destination before retrying in a fresh directory. This is exclusive creation
without a power-loss durability guarantee.

The installed runner elaborates and executes this bounded scalar compiler.
It needs no separate files compiler, generated C unit, assembler or external
linker. For grant-free stdout, select source.json in the parent directory,
omit the grants and fourth argument and redirect binary stdout separately.
See the [publication checks](../../evidence/convergence/wave/publish/README.md)
for refusal tests and the independent execution oracle.

## Conditional regression cases

The tests compile native_branch.mncs with the reviewed files compiler,
check the five bytecode identities and then check independently pinned
ELF hashes. The cases exercise unsigned order across the sign boundary,
all six comparisons, data selection and nested control flow. Both the
typed emitter and the binary application are exercised by check.py.
Resealed test images cover overlapping parameter transfers, invalid
types, malformed argument lists, out-of-range targets and undeclared back edges.
The staged harness also runs all five cases.

To repeat direct source construction for the three-way classifier, use
the isolated resource settings described in pressure/0040 and run

```sh
python3 -B tools/native_image/check_source.py "$VM_REPO" "$STDLIB_REPO/library" classify
```

## Standalone source-to-ELF constructor (Linux AMD64)

Use the pinned paged-index parent, the archival VM admission CLI, and
the VM sources at 3b54504. The [constructor receipt](../../evidence/gen10-native/constructor-128.json)
records the 31-module closure, admitted artifact, translation unit and
linked executable. The session parent remains supported. From the compiler root,
with a fresh export directory, run

```sh
mkdir exports
build_stage() {
    python3 -B tools/build_full_image.py --compiler "$PARENT" --vm "$VM_CLI" \
        --stdlib "$STDLIB_REPO/library/std" --cc clang --raw "$@"
}
build_stage --native-project "$VM_REPO" --export-c exports/project.c --output exports/project
tools/native_image/link_standalone.sh exports ./constructor
python3 -B tools/native_image/check_standalone.py ./constructor
./constructor tests/fixtures/native_chain.mncs \
    mncs:0.2:function:mncs.compiler.live.native_chain::mix \
    196c837af001c555f64355b709306df817be345b8f1a6071b4b93e8547e70389 ./mix.elf
```

The admitted construct_project entry calls the source compiler, VM
decoder and AMD64 emitter inside MNCS. The link script verifies the
translation unit hash before using its generated layouts. C transports
ordered regular files as 1024-byte pages, the callable ID, the reviewed
digest and the resulting ELF. The intermediate image stays in MNCS.
The digest is 64 lowercase hexadecimal digits. The output must be new.
The constructor needs no installed compiler, VM, assembler or linker.
Regenerating it still uses the bootstrap chain and Clang.

Supply the root first and append its providers after the output path,
in dependency order. The adapter submits providers followed by the root
to construct_project, using the same numbered basenames as source_files.
No module search or implicit file access is needed.

```sh
./constructor tests/fixtures/native_project.mncs \
    mncs:0.2:function:mncs.compiler.live.native_project::nested \
    45d11c7372cb73b2eb8a7c51140340e05bf2b883b047c24b13efb1c05107f789 ./nested.elf \
    tests/fixtures/native_provider.mncs tests/fixtures/native_relay.mncs
```

Transport limits are 64 files including the root, 1 MiB per nonempty
file and 4096 pages total. Each file starts a new page. Final-component
symlinks and nonregular inputs are refused. These bounds do not guarantee
compiler admission. The sealed image and ELF each still have a 4096-byte
ceiling. Pins identify compiled images, so whitespace-only changes can
retain the same pin.

## Combined project emission

The source module also exposes construct_project, which takes the same
ordered file descriptors, pages and target as compile_sources plus the
32-byte image pin. Run the combined compiler and emitter through the
pinned parent's SSA emission stage with

```sh
python3 -B tools/build_full_image.py --compiler "$PARENT" \
    --stdlib "$STDLIB_REPO/library/std" --native-project "$VM_REPO" \
    --check-project --output project-ssa.json
python3 -B tools/native_image/check_nominals.py "$FILES"
```

The first command records closure hashes, the parent output hash and
emission counts. It does not admit or execute an artifact. The full
build above also compiles and admits the MNCS parameter liveness pass,
tests its raw executable, and uses it to compact the combined SSA before
artifact packaging. The bootstrap adapter extracts dependency edges and
filters parameters and incoming arguments together. It checks the returned
mask against all roots and edges. Entry, error and iteration interfaces are
preserved. Functions outside the pass bounds keep their original graph.
The artifact still has to pass ordinary VM admission.

The second command needs a rebuilt file compiler from the --sources
export. It exercises project-wide nominal identity across eight providers
with identical record names and layouts, including rejection of a value
constructed by a different module.

## Compiler kernels and mixed arities

After building the standalone constructor above, build the separate raw
emitter for differential testing. FILES is the pinned file compiler.
Use a fresh output path for the emitter.

```sh
build_stage --native-emitter "$VM_REPO" --output exports/emitter
python3 -B tools/native_image/check_arity.py "$FILES" exports/emitter \
    "$STDLIB_REPO/library/std" --constructor ./constructor
```

The check compiles the unmodified project signature bucket function with
its providers and two page arithmetic functions from source.mncs.
It checks static ELF bytes and execution with an empty PATH, including
overflow, every short input size, argument reordering, repeated arguments,
zero-argument helpers and calls inside a bounded loop. Source tests reach
16 inputs. Separately resealed images exercise 64 entry slots and refusal
above the entry and helper limits. These kernels cover a subset of the
compiler. Building the full constructor still requires the pinned parent.

## Records, byte sequences and typed transfers

Run `python3 -B tools/native_image/check_values.py "$FILES" exports/emitter ./constructor`
with the matching file compiler and constructor exports. The test compares
sealed image and ELF digests, then runs the generated code against independent
oracles. It includes a call to the compiler's UTF-8 lead-byte classifier.

Records store u64, byte, Boolean, record, byte sequence and record sequence fields. Construction copies
each operand, so later slot reuse cannot change a projected field. Byte
sequences support literals, repeated values, actual length and dynamic
indexing. Out-of-range access exits 2 before loading a byte and writes
nothing. Conversions to byte retain the low eight bits.

Each block has 48 scalar snapshot slots. A compact repeat uses one slot
for up to 4096 bytes. The source compiler switches to this encoding above
16 operands, the image loader's argument limit. A bounded sequence can be
shorter than its declared capacity. Only its initialized length is readable.
Internal helpers and branches accept u64, Boolean, byte, record, byte
sequence and record sequence arguments. All six unsigned byte comparisons operate
on zero-extended values. Public inputs and the public result remain u64.

The image omits full parameter types. The first incoming transfer fixes
each block's physical layout. Other calls, forward edges and loop backedges
must agree on scalar tags, record field order and types, sequence length
and compact representation. This conservatively refuses some valid source
programs, including calls with different actual lengths at the same helper.
Direct sequences of sequences remain unsupported.

A scalar argument position holds zero for an aggregate. Before transferring
control, generated code pushes up to 48 field words using the original stack
base in rdx. Branches pop into the destination snapshot area after staging
every field. Helpers copy from below that original base into their own
frame. The caller discards the pushes on return. No guest slot contains
a host pointer. Argument staging uses at most 384 extra stack bytes per transfer.
The tests include the compiler's unmodified c11_render.prior_depth,
nested calls, a record loop, all 48 snapshot words and mismatched layouts.

To run the existing scalar, loop and malformed-edge checks through the
native emitter, use the same file compiler and VM roots as above.

```sh
python3 -B tools/native_image/check.py "$FILES" "$VM_REPO" "$LANGUAGE_LIBRARY" --emitter exports/emitter
```

## Internal helper results

Helpers can return one u64, Boolean, byte, record, byte sequence or record sequence.
The VM call instruction supplies a result kind but no record layout or
actual sequence length. On first use of an aggregate result the emitter
checks the helper body with the caller's argument layout. It discards
the provisional code, retains the result layout and restarts emission.
Unresolved dependencies always have a larger function index. With eight
functions the emitter permits at most 64 passes. All exits must agree
on field types, sequence length and compact representation. The final
emission checks the same layout again.

The caller reserves up to 48 result words below the staged arguments.
The callee copies initialized fields above its return address. The caller
copies those words into fresh snapshot slots before releasing both areas.
No pointer to a callee frame escapes. Compact repeats still use one word.
Scalar calls keep their original register convention.

Run the following on Linux AMD64 with matching exports. The suite compares
raw and combined output, executes the compiler's global_page_address
through a source wrapper and checks incompatible results and frame limits.

```sh
python3 -B tools/native_image/check_returns.py "$FILES" exports/emitter --constructor ./constructor
```

## Nested record fields

The emitter flattens a record into its block's 48 snapshot words. Each
nested record or literal byte sequence costs one header plus the payload.
An empty nested sequence still has a header. A nested compact byte repeat
uses two headers for the exact length and one word for its value. Runtime
header words are zero. The emitter tracks field boundaries in compile-time
metadata that accompanies block transfers, calls and results.

Field indices count direct children. Projection skips nested payloads and
checks the requested type before exposing an immutable subrange. A later
construction copies the selected words. No address enters a guest slot.
Two incoming layouts must have the same boundaries even if they occupy
the same number of words.

The return suite above includes the production c11_codec_walk helpers
action, visit and outer, a three-level record, updates across a loop,
and repeat lengths 16, 17, 255, 256, 257, 4095 and 4096. It checks that
a 48-word snapshot fits and a 50-word expansion fails independently of
which fields the caller reads.

## Record sequences

The emitter accepts VM sequence kind 8 with record elements. Rows must
have the same physical layout, including nested field tags and lengths.
The first two words of a nonempty snapshot describe the actual row count
and repeat mode. Each stored row has a header followed by its flattened
fields. An empty sequence uses no words and supports length queries.
An indexed read from a statically empty record sequence is refused during
construction because there is no element layout to project.

The emitter checks the unsigned index against the logical count before
computing a row address. Out-of-range indices exit 2 with no output.
A compact repeat stores only one row, even at length 4096. Other dynamic
reads copy the selected payload into fresh snapshot slots. The original
48-word block limit includes headers, source rows and projected values.

The return suite covers sequences built from the compiler's codec actions,
a table containing rows nested inside another sequence, loop transfers,
empty lengths, compact repeats, and both sides of the snapshot limit.
It refuses equal-width rows with different field boundaries.

Add `--runtime "$VM_REPO" "$LANGUAGE_LIBRARY"` to check_returns.py
to compare four pinned cases against the Gen-10 call and application
paths. The call path emits all four. The application matches no_rows and
page. It refuses actions at the 1024-byte input boundary and grid at the
1024-byte output boundary.

## Whole-image application through 4096 bytes

Use a CLI with the [application stdin patch](../../bootstrap/gen10/README.md#bounded-application-input).
The wider entry has a separate descriptor and typed context. It consumes
one sealed VM image, checks its pin and payload, and returns one binary
page. Both directions support up to 4096 bytes. This still requires EOF.
Use an independently reviewed digest and a fresh private destination.

```sh
(umask 077; set -C; "$CLI" run-app tools/native_image/wide_filter.json \
  --library src --library "$VM_REPO/src" --library "$LANGUAGE_LIBRARY" \
  --step-budget 10000000 -- "$REVIEWED_PIN" < "$IMAGE" > "$NEW_ELF")
```

Check exit status before using the file. A rejected input can leave an
empty redirection target. Add `--wide-runtime "$CLI" "$VM_REPO" "$LANGUAGE_LIBRARY"`
to check_returns.py for byte comparisons with the native emitter on
actions, grid, no_rows and page. The test also checks short headers,
foreign pins, payload corruption, padding to capacity and overflow.

## Nested byte sequences

The AMD64 emitter accepts VM kind 6 with sequence elements (aux 7)
whose payloads are byte sequences. Each outer sequence carries its own
logical bound and repeat mode. Rows must agree in logical length and
storage mode. An ordinary indexed read checks the outer index, computes
the stride including the row header and copies only the selected
payload. An inner compact repeat uses two header words and one payload
word. It retains its full logical length when passed to helpers. Both
indexes are checked before access. Out-of-range reads exit 2 without
writing a result. Empty inner rows support length queries.

The 48-word snapshot limit still applies. A matrix stored in a record
uses marker 56 for empty or 80 plus the physical word count for nonempty
payloads. A literal byte field uses markers 64 through 80. The distinction
lets field lookup skip the matrix and reach later scalar fields.

Run from the compiler root with a freshly built raw emitter and the
standalone constructor linked from the corresponding project export.

```sh
python3 -B tools/native_image/check_returns.py "$FILES" "$EMITTER" \
  --constructor "$CONSTRUCTOR" --wide-runtime "$CLI" "$VM_REPO" "$LANGUAGE_LIBRARY"
```

The source_byte fixture calls the production global_page_address helper
with two 1024-byte pages. It checks offsets on each side of the page
boundary and returns 256 outside the source. The wide application checks
also cover matrix, bundled and tiled. The standalone constructor runs
with an empty PATH. Building that constructor still requires the seed.

## Specializing internal calls

Use a files compiler and combined constructor rebuilt with the
specialization-aware full_image serializer. The public target still has
no Nat parameters. The serializer resolves every internal call against
both the declaration identity and the ordered list of concrete Nat
values. Only the resulting function index crosses the wire. Equal
specializations share a body. Different argument lists can have
identical machine instructions and still require separate function
indices because their input snapshots differ.

```sh
python3 -B tools/native_image/check_returns.py "$FILES" "$EMITTER" \
  --constructor "$CONSTRUCTOR"
```

The native_specialized fixture compares explicit and inferred bounds,
reversed call order, repeated specialization and two-parameter swaps.
Its pinned images were independently produced with 99653a9 by replacing
each generic helper with one concrete declaration per distinct argument
tuple, in first-use order, and updating calls to those declarations.

The native_generic_pages fixture calls source.byte_at_global directly.
Its control was generated with the same older compiler by retaining the
production helper body, replacing P and N with 2 and 1024, and removing
the generic lists from the declaration and call. Both the direct reader and the
global_page_address fixture run as static AMD64 executables.

## Compact slot allocation

The canonical compact profile declares 256 logical slots per function.
Each block receives only its explicit parameters. The emitter maps those
parameters in argument order, then assigns one physical slot per distinct
additional destination in instruction order. If that would exceed 64
words, a second pass validates definition order and records the last use
of each ID. It counts scalar operands, select alternatives, aggregate and
call argument lists, the return or condition, and both outgoing argument
lists. The lowest word whose last read precedes the current instruction
can hold the new result. Inputs stay reserved through that instruction.
This keeps the previous code for blocks that fit without sharing.
The fallback requires unique definitions and rejects forward reads. A value
from a different block without an explicit transfer has no mapping.
Wire ID 255 is usable. Only the map's output uses 255 to mean unassigned.

Branches snapshot up to 16 scalar arguments using the original stack
pointer in rdx, then pop into the successor's parameter slots in reverse
order. This preserves cycles and repeated arguments. Aggregate payloads
still use the checked 48-word snapshot area. The temporary pushes are
balanced before each branch. The frame size, public input limit and
4096-byte executable ceiling are unchanged. Wide controls retain their
original slot numbering and transfer instructions.

The returns suite checks the production byte_at_global helper with full
pages and with 257-byte views, variable stride, missing pages, and the
out-of-range marker 256. It checks physical capacity at 64 and 65 slots,
sparse renaming, malformed inputs, and 12 independently repacked compact
controls covering loops, calls, nested records and byte sequences.

## Reusing aggregate storage

Each block first emits with the original append-only snapshot layout.
A successful block keeps its exact code. A pending aggregate result probe
continues through the existing helper analysis. On a failed block, the
emitter can retry from the untouched block entry if it proves definition
order and last uses for all operands. The retry works for both wide and
compact input images.

Before allocating a record, sequence, indexed row or call result, the
retry finds the highest word still needed by any live aggregate. It
checks parameters and earlier definitions using their original VM IDs.
Operands of the current instruction remain live, as do values transferred
on either outgoing edge. A projected field can keep storage alive after
its parent expires. A compact repeat keeps one physical word regardless
of its logical length. If the suffix is too small for a call result,
the retry marks live words in a 48-bit mask and chooses the first
contiguous free span that fits. Arguments are staged against the full
live extent before the result is copied. The next instruction still sees
the highest live word. No live value moves or exposes a frame address.

Run the returns suite above for native_snapshots.mncs. The rounds and
literals cases each construct four 16-byte values in a 48-word frame.
The alias case keeps the left field of an expired record while two new
values use the suffix. The held case keeps the right field and still
fails because neither free span holds a complete 16-word result. The across case fails
because its outgoing arguments require 58 words. The branch case passes
after projecting earlier values to scalars. The repeated_view case
checks a 4096-byte repeated field and dynamic bounds.

The [checkout constructor](../../evidence/gen10-native/constructor-gaps.json)
also runs native_gap.mncs. The gap case reuses the middle of three
16-word snapshots. The projected case preserves a record field above
the reused storage. The crowded control keeps all three snapshots live
and must refuse the fourth result. Run the same checks using the
checkout executable as PARENT. To rebuild the matching file adapter:

```sh
build_stage --sources --export-c exports/full.c --output exports/raw
gzip -nc exports/full.c > exports/full.c.gz
```

Run the [native export command](../source_export/README.md#rebuild-from-a-compressed-export)
with this archive and WORK set to an empty private directory. Then run

```sh
python3 -B tools/native_image/check_returns.py "$WORK/files" exports/emitter \
    --constructor ./constructor
```

## Compact instruction boundary

The constructor accepts the serializer's full 128 instructions. Last uses
occupy positions 1 through 128, outgoing edges use 129, and 255 still
means undefined. The 4096-byte image and executable limits both apply.
Build with the pinned paged-index parent or the qualified session parent,
then execute the boundary controls on Linux AMD64.

```sh
python3 -B tools/build_full_image.py --compiler "$PAGED" --stdlib "$STD" \
  --native-emitter "$VM_REPO" --vm "$VM" --raw --output "$EMITTER"
python3 -B tools/native_image/check_instruction_limit.py "$EMITTER"
```

The check executes the actual generated code at 110, 111 and 128
instructions. It reseals two negative controls so a bad digest cannot
mask acceptance of a 129th instruction or a duplicate last definition.

For images above 110 instructions, arithmetic loads and stores use signed
8-bit stack displacements for slots 0 through 15. Slots 16 and above keep
32-bit displacements. The long-chain cases in check_returns.py compile
MNCS source through the files compiler, check independent image pins and
run both low and mixed slot placements. The 128-operation wrapping chain
produces a 2945-byte Linux ELF.

## Boolean results from production compiler source

The default emitter requires a u64 result. Build a separate filter for
Boolean results with the same input wire and independently approved pin.

```sh
python3 -B tools/build_full_image.py --compiler "$PAGED" --stdlib "$STD" \
  --native-emitter "$VM_REPO" --vm "$VM" --raw --predicate --output "$PREDICATE"
python3 -B tools/native_image/check_predicates.py "$FILES" "$EMITTER" "$PREDICATE"
```

The predicate filter targets `mncs.compiler.native_image.v1::emit_predicate`.
Entry operands are still u64. Every reachable root return must have Boolean
type. The result is a little-endian 64-bit zero or one. The test compiles
three unmodified UTF-8 functions from the compiler source module, checks
the pinned images against both contracts and executes 2322 cases.

## Proving unsigned ranges during native construction

The optional `--prove-ranges` build flag selects `emit_proven` for the raw
emitter and `construct_project_proven` for the standalone u64 constructor.
Use the verified provider-stack successor as PARENT with the build_stage
function above. Keep the regular files compiler for the independent
image and digest checks.

```sh
mkdir exports/ranges
build_stage --native-emitter "$VM_REPO" --output exports/default
build_stage --native-emitter "$VM_REPO" --prove-ranges --output exports/ranges/emitter
build_stage --native-project "$VM_REPO" --prove-ranges \
    --export-c exports/ranges/project.c --output exports/ranges/project
tools/native_image/link_standalone.sh exports/ranges exports/ranges/constructor
python3 -B tools/native_image/check_ranges.py exports/files exports/default \
    exports/ranges/emitter --constructor exports/ranges/constructor
python3 -B tools/native_image/check_returns.py exports/files exports/default \
    --proven-emitter exports/ranges/emitter
```

The emitter starts function entries and loop headers with unknown u64
intervals. Forward transfers carry bounds by argument position. At a
join, each parameter takes the smallest interval covering every incoming
argument. A final unsigned comparison that produces the branch condition
can tighten either successor's bounds when both operands remain live in
distinct slots. For example, `a < 8` permits indexing eight bytes on the
true path. The same access after both paths rejoin still needs a check.
The proof suite tests both outcomes and operand orders for all four
ordering predicates, equality and inequality, including zero and the maximum u64.
An equality edge intersects both operands' intervals. A disequality edge
can remove a single value at an endpoint. Excluding a value in the middle
leaves both endpoints possible.

The emitter tracks
literals, AND masks, arithmetic that fits, division and remainder on
the nonzero path, and both arms of a select. Each physical destination
replaces its old fact. Calls and unsupported operations
supply no result bound. The emitter checks the largest possible index
against the actual logical length, including repeated sequences. A
declared capacity alone cannot justify removing the bounds check.

A checked sum, difference or product uses the low word directly only
when all operand combinations fit or a subtraction uses the same value
twice. Even when that test fails, a checked result that reaches the next
instruction has the same value as the saturating operation. The compiler
therefore clamps the interval endpoints before using them downstream.
For example, `(a & 7) - b` retains its underflow trap. On success the
result is in [0, 7], so indexing eight bytes needs no second guard.
Wrapping subtraction can instead produce a large index and retains the
guard. See the [interval replay](../../evidence/gen10-native/constructor-intervals.json).

A successful check also narrows the original operands. After `7 - b`
succeeds, `b` is at most seven. After `a / b` or `a % b` succeeds, `b`
is at least one. A sum limits each input by the maximum word minus the
other input's minimum. A product uses division by the other minimum
when that minimum is positive. Successful doubling and squaring bound
the input by 2^63 - 1 and 2^32 - 1 respectively. Refinements apply only
after the checked instruction and are replaced if its destination
overwrites an input. Wrapping and saturation do not imply these bounds.
See the [operand replay](../../evidence/gen10-native/constructor-operands.json).

The multiplication proof divides
the maximum word by a nonzero upper bound, handling zero separately.
Division and remainder keep their runtime divisor checks. On the successful
path the smallest possible divisor is at least one. The remainder cannot
exceed the dividend and is strictly below the divisor. If the dividend is
already smaller than every possible nonzero divisor, both its bounds survive.
When the possible quotients span at most 16 values, the native emitter
restricts the divisor for each quotient before combining remainder bounds.
For example, dividends in [17, 18] and divisors in [7, 8] give remainders
in [1, 4]. Subtracting one and indexing four bytes then need no checks.
With three bytes the index guard stays. Subtracting two instead retains
the underflow check. A wider quotient range uses the conservative bound
above. The sweep checks all four divisors from 6 through 9 for dividends
0 through 320 and the two largest u64 values, including the fallback.
Using one physical operand twice gives a quotient of one or remainder of zero
only after the zero check succeeds. Each proof
affects only the instruction being lowered. The source image, admission
checks and input pin remain unchanged.

The range suite compares the two emitters on standard and compact images,
then runs generated code against independent integer results and trap
expectations. It also varies two masks and a multiplier in the admitted
affine fixture and independently reseals each payload. Two 128-instruction
chains exceed the baseline output budget. With range proofs the bounded
chain fits in 2,942 bytes. The second chain adds an unconstrained input
at the end and retains the 14-byte overflow guard.

## Checked binary64 filters on Linux AMD64

Build the two dedicated raw stages with the same verified compiler and VM
used above. The first takes source descriptors and emits a sealed image.
The second takes an image and a separate 32-byte payload pin.

```bash
python3 -B tools/build_full_image.py --compiler "$COMPILER" --stdlib "$STD" \
    --vm "$VM" --cc clang --sources --raw --binary64 --output exports/fp-source \
    --export-c exports/full.c
python3 -B tools/build_full_image.py --compiler "$COMPILER" --stdlib "$STD" \
    --vm "$VM" --native-emitter "$VM_REPO" --raw --binary64 --output exports/fp-emit
gzip -nc exports/full.c >exports/full.c.gz
```

Use the [native export command](../source_export/README.md#rebuild-from-a-compressed-export)
with this archive and a new private WORK directory. Test its binary64 adapter directly.

```bash
python3 -B tools/native_image/check_binary64.py --direct "$WORK/files" exports/fp-emit
```

`STD` points at Stdlib's `library/std`. The [native raw transport](../raw_source/README.md) accepts binary64 inputs.
The direct source transport accepts
`"$WORK/files" TARGET NEW_IMAGE SOURCE...`. Omitting `--direct` selects
the raw compiler via [tools/raw_source/app.json](../raw_source/README.md).
The emitter request contains a little-endian u64 image length, the image,
a little-endian u64 equal to 32 and the expected digest. Empty output means
refusal. Use an independently trusted pin for admission. The regression
derives pins from freshly built test images to exercise both stages.

`MNCSFP01` identifies the binary64 profile. It uses wide instruction rows
and callable tag 43 for f64 or 44 for Boolean results. The loader checks the payload digest after the emitter
checks the profile. Literal bits travel in the immediate word. These images
cannot be executed by the ordinary VM loader. Supported functions have
zero to sixteen f64 arguments, one f64 or Boolean result, an acyclic body
and an empty final failure block. The emitter accepts finite constants,
addition, subtraction, multiplication, division, negation, six ordered
comparisons and eager selection between f64 values. It requires
unique destinations within a block, defined operands and at most 64 physical slots.
A branch transfers up to 16 arguments simultaneously through scratch slots.
Only explicit parameters are live at the target. The emitter waits for all
predecessors before emitting a block, even when the join has a lower block
number. It rejects cycles, unreachable executable blocks, type conflicts and
overlapping instruction ranges. Each edge can refine the magnitude of the
compared operand. A join retains only facts common to all incoming edges.
Conditional branches execute only the selected path. In contrast, both
operands of an eager selection have already executed.
The 4096-byte executable budget still applies.

The executable reads little-endian binary64 words and returns one word.
Boolean output is a canonical little-endian u64 zero or one. Comparisons
consume only checked finite operands. Negation toggles the sign bit and
selection copies the chosen bits, preserving signed zeros.
Short reads exit 1. A nonfinite input or result, including division by either
zero, exits 2 without output. Linux process entry supplies the default SSE2
rounding mode and masked exceptions. Every input is checked, including unused
parameters. Successful arithmetic establishes finiteness downstream. The
emitter omits result checks for self-subtraction, sums and differences of
two magnitudes at most one, multiplication by a magnitude at most one, and
division by a magnitude at least one. Zero and subnormal inputs remain
possible in the small-magnitude class. No reassociation or fusion is used.

A successful self-division produces exactly one. A successful product of
two magnitudes at least one retains that lower bound, as does dividing
such a magnitude by a magnitude at most one. These facts are available
to later instructions only. The division still checks both signed zeros,
and an overflowing intermediate product still traps before its reciprocal.
The [magnitude replay](../../evidence/gen10-native/binary64-magnitude.json)
records six additional cases and identical emitter binaries from the
checkout and subnormal producers.

A comparison against a constant of magnitude at least one can establish
that bound for the selected divisor. For example,
`1.0 / select(a >= 1.0, a, 1.0)` needs only the input check. Both arms
are evaluated before selection, so `select(a >= 1.0, 1.0 / a, 1.0)`
must still trap at zero. The regression varies the comparison predicate,
operand order, selected arm and sign of the threshold. This refinement
requires the same SSA slot as the comparison and a directly defined
constant. It cannot transfer a bound to a different argument.

For direct source files, add `--export-c exports/full.c` to the dedicated
source-stage build. The reviewed Linux export can be relinked as follows.
The reader and emitter run with an empty PATH in this test.

```bash
gzip -nc exports/full.c >exports/full.c.gz
```

Use the [native export command](../source_export/README.md#rebuild-from-a-compressed-export)
with the archive and a new private WORK directory. Continue with its output.

```bash
python3 -B tools/native_image/check_binary64.py --direct "$WORK/files" exports/fp-emit
"$WORK/files" mncs:0.2:function:mncs.compiler.live.native_binary64::half \
    exports/half.image tests/fixtures/native_binary64.mncs
```

The reader prints the payload digest and refuses overwrite. The raw and
direct source routes share the same MNCS code. Building the stages still
requires the parent compiler, artifact admission and host C toolchain.

### Single-process binary64 construction

Build the combined profile with the same inputs as the two-stage check.
Use a fresh directory and a reviewed export for the standalone linker.

```bash
mkdir exports/fp
python3 -B tools/build_full_image.py --compiler "$COMPILER" --stdlib "$STD" \
    --vm "$VM" --native-project "$VM_REPO" --cc clang --raw --binary64 \
    --export-c exports/fp/project.c --output exports/fp/raw
tools/native_image/link_standalone.sh exports/fp exports/fp/constructor
python3 -B tools/native_image/check_binary64_project.py exports/fp/constructor \
    --raw-project exports/fp/raw
exports/fp/constructor tests/fixtures/native_binary64.mncs \
    mncs:0.2:function:mncs.compiler.live.native_binary64::half \
    053b795e73ac417145a7e80d06dfc1c881edb21feba7a7110b2a5fdb8028b736 exports/fp/half
```

The pin is the expected image payload SHA-256 from the two-stage receipt.
The constructor compiles and checks the image in memory before publishing a
new ELF. Execution needs no helper on PATH. Building the constructor still
uses a parent compiler, Python packaging, VM admission and a C toolchain.

### Flat byte literals under aggregate pressure

The standard and compact return gates compile `native_literal_gap.mncs`
with the independent files compiler. The middle snapshot expires before
a 16-byte literal is constructed. Its two neighbors survive the write.
For an independent source replay, use the range-proving constructor from
the range build above with a fresh destination.

```sh
env PATH='' ./exports/ranges/constructor tests/fixtures/native_literal_gap.mncs \
    mncs:0.2:function:mncs.compiler.live.native_literal_gap::literal_gap \
    35880900fdad5203e9db2255d24d24c8d5f125afcab606649d450aee508955f8 ./literal.elf
echo '91da470de79cd8d0a1d1361aaf993b8772456b04e3ce91f290aed6bcf522a5a8  literal.elf' | sha256sum -c -
```

The range-proving ELF is 1831 bytes. Default lowering produces 1931
bytes. The `literal_full` control keeps the middle snapshot live and
must return status 4 without publishing a file even with its correct
pin `3819d9f60ac77972d31b4ddd0f5897b834124c4b692331b4331eaa5cf43017d1`.

### Nested captures in expired storage

The paired return gate checks `capture_record` and `capture_rows` against
the input bytes, including the original source and its surviving neighbor.
Both image formats must refuse `capture_full`. To replay the matrix case
directly with a fresh destination, run

```sh
env PATH='' ./exports/ranges/constructor tests/fixtures/native_capture_gap.mncs \
    mncs:0.2:function:mncs.compiler.live.native_capture_gap::capture_rows \
    43cb3c0b2e8f5f575ed9288d9ed954f28818def3cf3be1f6f6008c7ffc403525 ./rows.elf
```

The allocation uses physical words. Each repeated payload needs two header
words and one data word. A normal payload needs one header word plus its
contents. The destination must follow all captured sources so a forward
copy cannot overwrite unread data.

### Nominal index construction memory

The optional row-index successor builds the same 64 collision lists in the
same order. It carries eight row handles and freezes the directory once per
index. The pinned checkout copied the directory for every reference inserted.
The source fragment replaces the builder in the verified declaration module.
The rebuild driver checks both source digests before invoking the parent.

From the compiler root, use the checkout parent, the VM from its receipt and
the three standard library modules at mncs-stdlib revision f04c01f.

```sh
python3 tools/rebuild_decimal.py --row-index --seed "$CHECKOUT_ELF" \
  --vm "$VM" --std "$STDLIB/library/std" --work "$NEW_DIRECTORY"
```

The driver requires equal generated C and executable hashes across the first
two builds and identical second and third receipts before writing proof.json.
The [memory measurements](../../evidence/gen10-native/row-index-memory.json)
cover the native compiler process only. GNU time measured one run per input
and compiler on Linux x86-64. Each pair used identical requests and returned
byte-identical wire data.

| Input | Checkout peak KiB | Row-index peak KiB | Output bytes |
| --- | ---: | ---: | ---: |
| Proven native constructor | 7,079,020 | 6,157,436 | 151,595,086 |
| Successor's own sources | 6,563,120 | 5,735,912 | 141,292,409 |

Packaging, VM admission and the host C toolchain remain separate stages.

The [three-stage receipt](../../evidence/gen10-native/row-index-rebuild.json)
pins the new compiler. Pass `--compiler "$NEW_DIRECTORY/third/stage3.elf"`
to gen9.py or build_full_image.py. For a direct self-rebuild, pass that
file as `--seed` to rebuild_decimal.py with `--self-rebuild` and a fresh
work directory. The self-rebuild reconstructs the pinned declaration
module from the checkout and the verified fragment. Discovery still uses
its separately qualified scanner producer.

## Experimental binary32 source filters

Use the verified subnormal stage3 ELF as SEED, its pinned VM and three
UTF-8 modules as VM and STD, and the standard library directory containing
encoding.mncs and sha256.mncs as LIBRARY. Use new output paths.

```sh
python3 -B tools/rebuild_decimal.py --binary32 --seed "$SEED" --vm "$VM" --std "$STD" --work "$OUT/rebuild"
candidate="$OUT/rebuild/third/stage3.elf"
python3 -B tools/check_float_input.py "$candidate"
python3 -B tools/check_binary32.py "$candidate"
python3 -B tools/build_binary32.py --seed "$SEED" --vm "$VM" --std "$STD" --library "$LIBRARY" --output "$OUT/constructor"
python3 -B tools/native_image/check_binary32.py "$OUT/constructor"
python3 -B tools/check_binary32.py "$candidate" --vm "$VM"
```

The last check exits nonzero on a VM rounding disagreement. The candidate
is excluded from default producer selection. The patch applies only to the
verified parent source closure. Initial construction still uses host packaging,
the VM and a C compiler.

The constructor reads one request file (see `request` in
`check_binary32.py` beside this document) and writes a Linux AMD64 ELF to
stdout, or zero bytes on unsupported source. It compiles one function with 1–16 f32 parameters, at most 32 SSA
slots, arithmetic, comparisons and bounded conditional paths. No f32
literals, mixed widths, conversions or loops.
The resulting program reads one vector of little-endian binary32 words in
a single read and writes one little-endian binary32 or Boolean word.
Short reads or failed writes exit 1. Nonfinite inputs, even unused ones,
and nonfinite intermediate results exit 2. Each arithmetic step rounds
in single precision. Neither source translation by this constructor nor
execution of its output invokes host build tools.

### Binary32 finiteness and range proofs

The source constructor tracks a fact per immutable SSA slot. Successful
input checks establish finiteness. Subtracting a value from itself gives
a zero of unspecified sign. Dividing it by itself establishes +1 only
after a successful finite-result check, since either signed zero traps.
The emitter always executes the original arithmetic, preserving signed
zero and per-step rounding. It omits only a proved redundant exponent test.

For magnitudes bounded by powers of two with exponents i and j, the sum
or difference is bounded by 2^(max(i,j)+1), and the product by 2^(i+j).
Through exponent 127 the ceiling itself is representable, so rounding
cannot push a finite exact result outside the ceiling. A larger exponent
restores the runtime check. Division by an unknown value always retains
the check. No facts cross source invocations or depend on a host cache.

To reproduce the range comparison, keep the previous constructor built
at compiler 5702f60 as BASELINE. Build the current constructor as above.
Capture the differential JSON even when the VM reports a mismatch.

```sh
python3 -B tools/check_binary32.py "$candidate" --vm "$VM" > "$OUT/differential.json"
python3 -B tools/native_image/check_binary32.py "$BASELINE" --baseline --differential "$OUT/differential.json"
python3 -B tools/native_image/check_binary32.py "$OUT/constructor" --differential "$OUT/differential.json"
```

The [range replay](../../evidence/gen10-native/binary32-ranges.json)
distinguishes original and optimized guard counts. The matrix crosses
five operand forms with four operators in both operand positions. Its
digest includes each expression, input, exit code and output word.
The final two commands also run the ten binary32 VM vectors directly
through the native filters.

For the pinned VM, all ten selected binary32 vectors disagree and all
ten binary64 controls agree. The historical VM source at 062e3df uses
`f64::from_bits` in both `src/engine.rs` and `src/fast_engine.rs`, and
`src/value.rs` discards the argument width. This explains the pattern
but does not identify the exact source revision of the installed binary.
Use the VM digest in the replay to distinguish builds.

### Binary32 conditional paths

The constructor emits a conditional jump around the true arm. Each
pending false arm retains the branch's live slots and their bounds. A
return writes its result and exits. Only then does construction patch
the false jump and resume with the saved facts. No untaken arithmetic
executes. Edge arguments bind positionally to fresh SSA parameters,
including Boolean values. Repeated source arguments are allowed.
A transfer that would overwrite a live slot fails before publication.

The constructor accepts at most 63 block visits, 16 arguments per edge
and a 4,096-byte output including the ELF header. Duplicated paths count
toward these limits. Missing destinations, exhausted budgets, unsupported
instructions and invalid slot references yield no executable. Initial
input checks remain unconditional.

The default native checker covers the [branch replay](../../evidence/gen10-native/binary32-flow.json).
Use `--straight-only` for the earlier constructor at 8ac0fb7. The replay
includes nested branches on both sides, an untaken divide by zero,
proof transfer through arguments, a jump longer than 255 bytes and a
second path that exceeds the slot budget after the first path fits.

### Binary32 comparison proofs

A conditional edge can narrow the operands of a comparison defined in
that block. The constructor looks up the exact SSA condition and treats
a forwarded Boolean without a local definition conservatively. It handles
both operand orders and complements the comparison for the false arm.
Input and intermediate finiteness checks rule out unordered operands.

* Excluding both signed zeros proves that x / x is finite. It also proves
  that zero divided by x is finite. A subnormal divisor still permits
  overflow for other numerators.
* A divisor of magnitude at least one cannot increase a finite numerator's
  magnitude. A factor of magnitude at most one cannot increase the other
  factor's magnitude. The upper bound x <= 1 alone permits arbitrarily
  negative finite x. A nested nonnegative lower bound makes it sufficient.
* Arithmetic still executes on the selected path. Comparisons cannot move
  earlier traps past a branch. Multiplication and division can underflow,
  so nonzero inputs alone do not establish a nonzero result.

Run the [predicate replay](../../evidence/gen10-native/binary32-predicates.json)
with the constructor from 34844b8 as PREVIOUS and the new build as CURRENT.

```sh
python3 -B tools/native_image/check_binary32_predicates.py --baseline "$PREVIOUS"
python3 -B tools/native_image/check_binary32_predicates.py "$CURRENT"
```

Each report records emitted guard counts and a digest of input bytes,
exit codes and output bytes per program. The baseline measures the older
constructor while still checking every result against the numeric oracle.
The current replay additionally enforces the expected guard count.

### Signed binary32 intervals

A lower bound of -1 and an upper bound of 1 establish a safe factor
in either comparison order. Negation flips the bounds. A divisor at
most -1 is safe for every finite numerator. Opposite signs bound a sum
by the larger operand magnitude, as do like signs for subtraction.
Neither proof implies a nonzero result. A following division still
checks possible cancellation and underflow.

For the [signed replay](../../evidence/gen10-native/binary32-signed.json),
use the constructor built from compiler revision `05d9cf3` as BASELINE.
Use the signed constructor built with the same subnormal parent as CURRENT.

```sh
python3 -B tools/native_image/check_binary32_signed.py --baseline "$BASELINE"
python3 -B tools/native_image/check_binary32_signed.py "$CURRENT"
```

Both commands compare exit codes and exact bytes with an independent
numeric calculation. The second also checks guard counts. The suite
includes adjacent binary32 values on either side of -1, both zeros,
small subnormals, finite extremes, infinities and NaNs.

## Rebuilding with a smaller installed transport

On Linux AMD64, use the verified subnormal stage3 ELF and its pinned VM.
The [bootstrap library](../../bootstrap/stdlib/README.md) supplies all
seven MNCS library inputs by default. Explicit library paths remain
available. Renewal checks every source against its original receipt.

The new installed path starts with 11 verified executables in
`.build/gen9`. The exact names are in `SOURCE_PARENTS` in
`tools/bootstrap_gen9.py`. It compiles and admits 11 C11 helpers plus five artifact helpers from
MNCS, using the existing checked projection catalogues to break the
initial dependency cycle. Until it rebuilds `artifact_decode` from MNCS,
it retains the pre-DAG SSA module and checks its fingerprint against the
VM-admitted artifact before rendering. Subsequent builds decode the DAG
with the new executable. All 40 final executables go through
normal lowering. The temporary helpers stay private to the run. Missing
or modified parent executables, unexpected requests for unbuilt helpers
and output digest mismatches abort renewal. Use fresh output directories.

```sh
python3 -B tools/rebuild_decimal.py --source-transport --seed "$SEED" --vm "$VM" --work "$OUT/helpers"
python3 -B tools/rebuild_decimal.py --self-rebuild --transport-dir "$OUT/helpers" --seed "$SEED" --vm "$VM" --work "$OUT/compiler"
python3 -B tools/build_binary32.py --transport-dir "$OUT/helpers" --seed "$SEED" --vm "$VM" --output "$OUT/constructor"
```

The explicit transport directory must contain all 40 verified executables.
Selection is scoped to the build. It bypasses archive materialization and
does not install files into the checkout. The constructor still uses Clang.
The compiler and transport builds still use Python, VM admission and GCC.

For a replay from a clean checkout with archives, run
`tools/check_transport_renewal.sh "$SEED" "$VM" "$OUT/replay"`.
It first creates the verified executables from 25 VM archives and three
C archives, then compares the 28-helper and 11-helper installations with
that baseline. Each runs in a separate source directory. Both installed
runs omit the archives. The smaller installation uses additional projection
catalogues and pays for 16 extra compilations. This reduces the executable
seed count. It does not eliminate the cold bootstrap dependency cycle.

## Constructing Gen 10 without an installed compiler

From the compiler repository root on the qualified Linux host, set
`VM` to the executable identified by `vm_sha256` in
`evidence/gen10-native/subnormal-rebuild.json`. Use the GCC release in that
receipt. A different toolchain can change the executable digest.

```sh
out=$(mktemp -d)
bash tools/check_cold_construction.sh "$VM" "$out/replay"
sha256sum "$out/replay/full/self/stage3.elf"
```

The script copies the construction inputs to a fresh directory without
Git, installed compiler binaries, a helper cache or sibling
repositories. It runs `python3 -B -s tools/bootstrap_gen10.py --vm "$VM"
--work NEW_DIRECTORY`, compares the proof with the checked-in receipt,
compares both final C files and executables, then checks signed binary64
literals. Both the script and the Python driver build helpers privately
under `full/helpers` and rebuild all 40 from source with divmod in
`full/renewed` before constructing the successor and its self-build. The
subnormal and provider-stack scripts copy 11 of these rebuilt executables
to `fresh/.build/gen9` for the wire checks and range constructor.
The [shared bootstrap](../../docs/GENERATION-10.md#current-compiler-and-helper-reconstruction)
uses the same 23 helper archives for all three compiler variants.

The archived Gen 9 compiler can compile the divmod generation. It cannot
compile the current nominal table implementation directly. The pinned
`bootstrap/divmod.patch` recovers the earlier 15-source closure from the
checkout. The resulting compiler accepts the current binary64 sources.
Its repeated array operands differ on the wire, so the intermediate
artifact has its own digest. C and ELF must match the later self-build.
The final receipt must also match the original self-build's admitted
artifact identity. The resulting compiler is `full/self/stage3.elf`.

Historical source replay for the original Gen 10 and Gen 9 additionally
uses `bootstrap/original.patch` and `bootstrap/gen9.patch`. The compiler driver
applies pinned deltas to byte buffers in memory. It checks both line offsets,
exact context and the resulting ordered source digests without invoking Git.
The cold build still uses Python, the archived Gen 9 compiler and
helper inputs, the pinned VM and GCC.

## Compact provider lookup

The optional binary64 successor stores module indices in bytes. All three
provider searches share a 128-entry stack. Both push sites reject indices
outside 0 through 63 before narrowing them. Popping widens the slot to
`u64`. Stack capacity, visitation and lookup order are unchanged.

To build this successor directly from archived Gen 9, run

```sh
out=$(mktemp -d)
bash tools/check_cold_construction.sh --provider-stack "$VM" "$out/replay"
child="$out/replay/full/self/stage3.elf"
```

The cold driver verifies the historical receipts and derives the source
closure in memory. It builds divmod, uses divmod to compile the compact
provider stack, then rebuilds the compact compiler with itself. No
subnormal executable is built or supplied. The bridge artifact has its
own admitted identity. Its C and ELF must match the self-build, and the
self-build must reproduce the established provider-stack receipt.
The default cold command still produces the subnormal compiler.

To reproduce the older parent/child memory comparison, use the
binary64 compiler from the default cold replay as `PARENT`. The VM
binary and GCC must match the subnormal receipt. The memory comparison
also takes the standard library directory and VM source checkout used for
the project constructor.

```sh
out=$(mktemp -d)
python3 -B tools/rebuild_decimal.py --provider-stack --seed "$PARENT" \
  --vm "$VM" --work "$out/stack"
cmp "$out/stack/proof.json" evidence/gen10-native/provider-stack-rebuild.json
child="$out/stack/third/stage3.elf"
python3 -B tools/check_provider_stack.py --parent "$PARENT" --child "$child" \
  --std "$STD" --vm-repo "$VM_REPO" > "$out/memory.json"
python3 -B tools/build_full_image.py --compiler "$child" --stdlib "$STD" \
  --native-project "$VM_REPO" --prove-ranges --check-project --output "$out/project.json"
```

The comparison runs each compiler on the same inputs and checks all
output bytes, including errors. Peak RSS is measured per process with GNU
time and varies across runs. The last command checks native SSA only.
This successor can also serve as a seed for `--self-rebuild`. Binary32
construction still uses the original subnormal parent.

### Rounded binary32 products

Build BASELINE at compiler revision `57884a3` and CURRENT from the
updated source with the same subnormal parent. Run the
[product replay](../../evidence/gen10-native/binary32-products.json)
from the compiler root.

```sh
python3 -B tools/native_image/check_binary32_signed.py "$BASELINE" --products --baseline
python3 -B tools/native_image/check_binary32_signed.py "$CURRENT" --products
```

The product sign holds after rounding, including underflow to either
zero. For example, subtracting two successfully computed squares cannot
overflow. Each square still needs its own check unless an earlier bound
proves it finite. The tests cover both sides of the tie at 2^-150 and
products near overflow. They compare output bytes and exit codes and
count the static guards in each generated executable.

### Ordered binary32 quotients

The native constructor tracks strict and weak comparisons between
immutable scalar values. Positional block arguments keep their original
identity. Each pending branch preserves its own ordering facts.

On a path where `0 <= a < b` or `b < a <= 0`, the quotient `a / b`
is finite and rounds into [0, 1]. Weak ordering alone still admits
division by zero. After a successful division, either ordering allows
multiplication by any finite factor. A tiny quotient may round to zero,
so dividing the result by itself still needs a check.

For the [order replay](../../evidence/gen10-native/binary32-orders.json)
build BASELINE from compiler `38094e6` and CURRENT with the same
subnormal parent. From the compiler root run

```sh
python3 -B tools/native_image/check_binary32_signed.py "$BASELINE" --orders --baseline
python3 -B tools/native_image/check_binary32_signed.py "$CURRENT" --orders
```

### Ordered binary32 differences

Use the same subnormal parent to build BASELINE from compiler `2bbcb0b`
and CURRENT from this checkout. Compare the [difference replay](../../evidence/gen10-native/binary32-differences.json)
with the earlier order proofs.

```sh
python3 -B tools/native_image/check_binary32_signed.py "$BASELINE" --differences --baseline
python3 -B tools/native_image/check_binary32_signed.py "$CURRENT" --differences
```

Each program receives 785 vectors, including adjacent subnormal and
normal pairs, both zeros and opposite finite extremes. A successful
strict subtraction can prove a later self-division safe. Keep the
overflow check for the difference itself and the check for an arbitrary
numerator divided by a tiny difference. This proof assumes gradual
underflow on the standalone Linux AMD64 path.

### Reusing checked binary32 operands

For the [operand replay](../../evidence/gen10-native/binary32-pairs.json),
build BASELINE at `272b4ab` and CURRENT with the same subnormal parent.

```sh
python3 -B tools/native_image/check_binary32_signed.py "$BASELINE" --pairs --baseline
python3 -B tools/native_image/check_binary32_signed.py "$CURRENT" --pairs
python3 -B tools/native_image/check_binary32.py "$BASELINE" --prior-pairs
python3 -B tools/native_image/check_binary32.py "$CURRENT"
```

The first operation must still succeed. The emitter tracks four sets of
32 operand rows per path. A bit marks a finite result for that operation
and pair of SSA origins. Only the check is omitted on reuse. The hardware
still computes the result, including its zero sign. The reversed subtraction
rule assumes the standalone Linux AMD64 round-to-nearest environment.
After a finite division by `b`, both `b / b` and `0 / b` are safe.
Neither a reversed division nor division by the quotient follows from that.

### Rebuild the range constructor in isolation

On Linux AMD64, from the compiler repository root, set VM to the
absolute path of the admission executable pinned by
`evidence/gen10-native/cold-provider-stack.json`. Use a new directory
under a private, executable filesystem with room for the compiler builds.

```bash
work=$(mktemp -d)
bash tools/check_cold_ranges.sh "$VM" "$work/build"
```

To continue a completed `check_cold_construction.sh --provider-stack`
run once, use the existing work directory instead.

```bash
bash tools/check_cold_ranges.sh --from-cold "$VM" "$existing_work"
```

The second phase checks the provider proof, compiler and 11 helper
executables against repository receipts. It ignores all other inherited
helpers. Eleven temporary emitters and five temporary artifact helpers bootstrap all 40
transport tools from MNCS source. Each VM artifact must pass admission.
The final pass uses the live backend and checks C and ELF identities,
including those of the emitters. See the [provider receipt](../../evidence/gen10-native/provider-transport.json).

The command creates `application/` and
`ranges/` and refuses to reuse them. Keep the work directory private
throughout. The application tree contains neither Gen-9 archives nor
sibling checkouts. Its project and emitters use the reconstructed UTF-8
modules described in [the bootstrap notes](../../bootstrap/ranges/README.md).
The FILES adapter uses the earlier source library.

Inspect `ranges/constructor` and `ranges/qualification.log` after success.
The command verifies the linked constructor and compares the complete
test log digest. The constructor and emitters match [the earlier run](../../evidence/gen10-native/cold-ranges.json).
The [current FILES adapter](../../evidence/gen10-native/block-fields.json)
adds block-local sharing for dynamic process requests.
This is a reproducibility check with pinned binary identities. It still
requires the archived bootstrap inputs for the first phase, the admission
VM, Python, GCC, Clang and the matching host toolchain.

For a subsequent image build, pass `--transport "$existing_work/ranges/transport"`
to `tools/build_full_image.py` along with the usual compiler, VM, library
and output options. This selects a closed set of 40 executables. Missing
or changed tools stop the build even when local seed archives exist.

### Exact binary32 literals

Build the Linux AMD64 constructor with `tools/build_binary32.py`, then run
`python3 -B tools/native_image/check_binary32_literals.py "$CURRENT"`.
The [literal replay](../../evidence/gen10-native/binary32-literals.json)
covers typed returns and bindings such as

```mncs
fn test(a: f32) -> (result: f32) {
    let c: f32 = 0.5;
    return a * c;
}
```

The constructor applies its own semantic patch after restoring the pinned
bootstrap inputs. A required f32 context admits a finite binary64 literal
value only when every significant bit fits binary32. Exactness refers to
the existing parser's result. For example, a decimal already rounded to
zero by that parser stays zero. There is no direct decimal-to-binary32
rounding or implicit conversion of f64 variables. Unconstrained literals
still default to f64. The native emitter stores the immediate word,
including its sign bit, and derives sign and magnitude facts from it.
Input checks remain mandatory even when the function returns a constant.

### Binary32 magnitude propagation

Replay the [power bounds](../../evidence/gen10-native/binary32-powers.json)
with the literal constructor from 0d7636b and the current constructor.

```sh
python3 -B tools/native_image/check_binary32_powers.py "$BASELINE" --baseline
python3 -B tools/native_image/check_binary32_powers.py "$CURRENT"
```

A literal starts a chain of upper bounds carried by immutable SSA origin.
For example, multiplying a finite input by 0.125 bounds its magnitude by
2^125. Dividing that result by -0.25 gives a ceiling of 2^127, which is
representable. Dividing by 0.0625 instead needs a runtime check. The
denominator uses a lower magnitude bound, rounded down to a power of two.
A zero or subnormal literal supplies no positive normal lower bound.
Tiny product ceilings round outward to the minimum normal. Addition and
subtraction with one magnitude strictly below 2^103 cannot reach the
overflow midpoint under round-to-nearest. Equality still needs a check.

### Branch-local binary32 intervals

Replay the [interval results](../../evidence/gen10-native/binary32-intervals.json)
with the constructor from 5037c8d and the current constructor.

```sh
python3 -B tools/native_image/check_binary32_intervals.py "$BASELINE" --baseline
python3 -B tools/native_image/check_binary32_intervals.py "$CURRENT"
```

For a finite input, `a <= 4.0` still allows a large negative number.
The compiler needs a lower bound as well before it can safely square
the value. It combines comparison facts by immutable operand origin on
each branch. Equality supplies both sides. A comparison that puts a
divisor farther from zero than a known positive or negative constant
also supplies a lower bound on its magnitude. Each sibling starts with
its own snapshot of the facts established before the split.

### Transitive binary32 comparisons

Replay the [chain evidence](../../evidence/gen10-native/binary32-chains.json)
with the constructor from 7018914 and the current constructor.

```sh
python3 -B tools/native_image/check_binary32_chains.py "$BASELINE" --baseline
python3 -B tools/native_image/check_binary32_chains.py "$CURRENT"
```

Each comparison updates the path's order relation across at most 32
immutable origins. A new edge joins every predecessor of its left side
to every successor of its right side. Any strict link makes the result
strict. Equality adds both directions. The compiler then revisits related
operands so that a late bound on b can close the interval for a in
`-4.0 <= a <= b <= 4.0`. For `a <= b < c`, subtraction of opposite extremes
can overflow. Once it succeeds, the difference is nonzero, so dividing
it by itself is safe. Two weak links still allow equal inputs.
