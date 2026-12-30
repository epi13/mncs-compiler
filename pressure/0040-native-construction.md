# 0040 — Native source construction cost

The grant-free binary application in tools/native_image constructs Linux
AMD64 executables from admitted MNCSVM01 images without a host-language
driver. Both binary and typed APIs passed 288 execution comparisons each,
including checked-operation refusal, pin mismatch, altered payload, truncation
and short input cases. A warmed mix invocation took 2.33 seconds and 177792
KiB peak RSS with the Gen-10 application runner. The input images still
came from the qualified files compiler.

The larger experiment composes source_image.compile_sources, VM decoding,
admission and native emission in one MNCS call. It uses the current Stdlib
library (the historic Language library lacks is_whitespace_scalar). A
single source unit is bounded at 1024 bytes. Keep the reviewed callable
signature and expected image digest independent of the candidate producer.
Use an isolated memory budget and run one case at a time. Concurrent mix
and reuse trials exhausted available swap on a 31 GiB Fedora host. The
second trial was stopped after 11 minutes to free memory. The first reached
10066 MiB resident at 13 minutes 41 seconds. No claim of standalone
compiler reconstruction follows from successful filter execution.

The mix trial returned after 850 seconds (606930 guest steps). Its 366-byte
ELF matched the two-stage reference byte for byte and passed 144 full-width
input comparisons. This is elapsed time under contention, not a standalone
benchmark. The RSS sample above is a lower bound on peak usage. The source
closure used the pure emit module from 029cc28 before addition of its
application entry. The same emitter code and the later application produced
identical bytes. At that point the second direct target was still unqualified.

## Direct binary application, second target

The grant-free source.json application now qualifies reuse through the
same project compiler and emitter. The default cached run exhausted a
12 GiB memory cgroup during cache publication after 563 seconds. The
unfinished artifact.json occupied 1,490,821,120 bytes. There was no ELF.
The launcher now uses --no-cache. Under the same one-CPU, 12 GiB,
zero-swap scope the uncached application completed in 590.72 seconds
at 11,356,252 KiB peak resident memory. The resulting 427-byte Linux
AMD64 ELF matched SHA-256
e86b0dd196e82fbd93b7c0fc817c1b5d15f0be991e319e2ce2572ef38091e3b8
and passed all 144 operand pairs. Disabling cache publication avoided
the observed failure. These runs do not isolate the source of the
remaining high memory use. The installed Gen-10 application runner and
its frontend are still required. Full compiler self-construction remains open.

The extended harness also passed 1024 seeded random operand pairs and
refused all input lengths from 0 to 15. A separate run with the same
source, target and an all-zero image pin returned application status 4
and diagnostic E, with no published executable.

## Forward branches from source

The uncached classify application compiled nested unsigned comparisons
and forward branches directly from native_branch.mncs in 10:09.15 with
11,398,692 KiB peak RSS. Its 909-byte AMD64 executable matched the staged
and typed paths at SHA-256
3131e4f98a3938b983b654f744069f60a8bcd1556724cd36d5e73386fda9554d.
It passed 1,168 input pairs, refused 16 short records and preserved the
existing output on retry. The installed runner remains necessary. The
scalar profile still excludes loops, function calls and guest effects.

## Direct metered loop

At 7cc7f6f the uncached fold source application completed in 10:20.36
with 11,404,836 KiB peak RSS under the 12 GiB limit. The 990-byte ELF
passed 1,168 input pairs and 16 short-input refusals. A second publication
preserved the existing file. The later e1b9246 typed, binary application
and staged runs produced the same fold executable and additionally
qualified internal calls. The direct source run covered fold only.
Construction memory remains high.

## Direct power loop with internal calls

The same source application at 079d957 ran through two release runners
under a 12 GiB limit, one CPU and no swap. Both used jemalloc with two
arenas and 100 ms dirty and muzzy decay. Reproduce with
`python3 -B tools/native_image/check_source.py VM STDLIB power --application`
using the VM checkout and standard library directory as the two paths.

| Gen-10 runner | Wall time | Peak RSS (KiB) |
| --- | ---: | ---: |
| Installed | 10:02.12 | 11,260,844 |
| Rebuilt with the ca20dfe bootstrap patches | 9:33.10 | 5,368,772 |

Both emitted the same 1,014-byte executable with SHA-256
22a8fc8c36130171982593c9b83b791b6ec43a32270d432c0a69b292af2f050e.
Each passed 1,168 operand pairs and refused 16 short records. These are
single observations across different runner builds. They do not isolate
the effect of the admission change. Direct source construction bypassed
the staged files compiler but still required the Gen-10 bootstrap.

## Linked source and emitter exports

The standalone constructor now compiles the scalar fixture set to ELF
with an empty PATH. It passes sealed bytes between two independently
admitted MNCS exports in one process. See tools/native_image/README.md
for the reproducible build. Reusing the reviewed source export requires
matching its entire source closure and generated C digest.

The single combined source.mncs entry still fails in the session parent
during provider materialization of native_image.v1::emit (phase 12,
code 1). Calling the emitter first also failed. The emitter and a
provider wrapper both compile in a smaller closure. Keep the combined
closure issue open. The linked constructor removes runtime bootstrap
dependencies for this profile only. Building the two exports still
requires the pinned parent, archival admission and C11 generation.

## Paged project inputs

The linked constructor now accepts the same ordered page layout as
source_files. The standalone test checks an imported function across
1024, 1025, 4097 and 65536 byte providers, a transitive call with a
multi-page root, a changed provider and a stale pin. A separate probe
of the pinned source export refused a 1 MiB provider padded with comments.
That size is a transport ceiling. The refusal has not been isolated to
a particular compiler phase. The combined compiler and emitter provider
materialization issue above remains open.

## Full-page comment regression resolved

The 1 MiB provider refusal above was reproduced on the previous linked
compiler. The global significant-token scan stopped inside a dense run
of trivia. Separately, a line comment with 8193 ASCII bytes after the
slashes could expose its last byte to the parser. The global lexer now
carries line-comment state across scan chunks and walks successive
trivia tokens for the full module bound. This leaves significant-token
budgets unchanged.

The standalone suite checks a 1048576-byte provider, 2050 adjacent
block comments, a broken declaration hidden inside a line comment,
a multi-byte character across a scan boundary, invalid UTF-8 and broken
syntax outside a comment. All positive cases retain the reviewed combine
ELF digest. See evidence/gen10-native/lexer-pages-20261228.json.

## Combined provider resolution

A synthetic eight-provider project reproduced the nominal marker cutoff
at 1025 declarations. The old marker range held 1024 project identities
after the reserved generic parameter positions. Project allocation, type
comparison, imported schema lookup and SSA filtering now traverse the
larger project range in bounded chunks. Removing 13 unreferenced records
also brings the compiler and emitter together within the older parent's
marker budget. The parent still has its original limits.

The combined construct_project entry reaches native SSA emission across
31 modules. The previous phase 12 refusal is resolved. Packaging still
fails in the artifact postorder walker, before VM admission. Neither the
decoder budget nor the executable pin checks have been relaxed.

The final check emitted 3281 functions, 32878 blocks and 91443
instructions. The packaging attempt stopped at 9000000 expanded nodes,
depth 5. This is the compiler artifact_walk node ceiling, before the
VM admission command. Preserve that gate. Future work should reduce
expanded SSA size or support separately admitted compilation units.
The released file compiler and linked constructor still use the
individually admitted source export. The 1024, 1025, 1040 and 2048
record regressions exercise forward and reverse provider order and
reject cross-module substitutions even when names and layouts match.

## Combined constructor admission

The MNCS parameter liveness pass removes 57,470 unused block parameters
and their corresponding incoming arguments from the combined project.
The expanded module shrank from 9,060,782 to 7,974,319 nodes. The
unmodified VM admitted the result. Each instruction and its inputs stay
in the graph, including checked operations. An exhausted analysis budget
leaves the function unchanged.

The standalone adapter now calls construct_project once. Source compilation,
image sealing, decoding and ELF emission share the same admitted module.
With PATH empty, 22 pinned ELF checks passed 25,696 comparisons and
352 short-input refusals. See evidence/gen10-native/combined-constructor.json.
This covers the bounded Linux AMD64 scalar profile. Regeneration still
requires the pinned parent, Python graph transport and C backend, and
Clang. The constructor cannot yet regenerate itself.

## Native compiler kernel construction

The single-export constructor now compiles local_sig_bucket64 from
project.mncs with its twelve provider files. It also compiles page_count_for
and line_col_page_local_start directly from source.mncs. All three resulting
static executables match the separately admitted emitter byte for byte.
The constructor and kernels run with PATH empty. See
evidence/gen10-native/native-arity.json and tools/native_image/check_arity.py.

A helper can take 0–16 u64 arguments. The caller snapshots non-register
arguments into its transfer area before entering the helper. The callee
copies them into a separate frame. The sealed entry permits up to 64
slots. The source runs cover arities through 16, with larger entry cases
exercised at the bytecode boundary. The complete frontend still depends
on records, sequences and other operations outside this scalar backend.
This is partial native construction, with no full compiler fixed point.

### Local aggregate lowering

The Linux AMD64 constructor now snapshots scalar record fields and byte
sequence operands within a block. The executable tests cover record
updates, a live record across a helper call, checked dynamic indexing
and the production source.utf8_lead_continuations helper for all 256
input bytes. Sequence repeats above 16 use the existing compact VM
encoding, including the previously refused range 17 through 256.

See tools/native_image/check_values.py and evidence/gen10-native/native-values.json.
Both source-to-image and combined source-to-ELF paths still require a
pinned parent for their own construction. Aggregate arguments, returns,
control-flow transfers and nested values remain open.

### Typed block and helper parameters

The Linux AMD64 emitter carries records, byte sequences, Booleans and
bytes through internal calls and branch transfers. It stages field words
before overwriting the old frame, including on a loop backedge. The first
incoming layout is authoritative for the destination. Other incoming
layouts must agree, since specialization by call site is unavailable.
The compiler's c11_render.prior_depth now runs with a bounded byte sequence
and unsigned byte comparisons. See tools/native_image/check_values.py
and evidence/gen10-native/native-params.json for executable checks.

Public inputs and results remain u64. The next construction gaps include
returning aggregates, changing sequence lengths and nested aggregates.
The full constructor still needs the pinned parent and host toolchain.

### Caller-owned aggregate results

The native emitter now derives helper result layouts from reachable exits,
including a helper that forwards another call's result. The production
source.global_page_address helper returns a record containing a Boolean
and three integers on both paths. Its wrapper runs as a standalone ELF.
See tools/native_image/check_returns.py and evidence/gen10-native/native-returns.json.

The public filter ABI remains scalar. Nested aggregates, variable result
layouts, broader frontend coverage and construction without the pinned
parent or host toolchain remain open.

### Nested record snapshots

The AMD64 constructor now carries records containing records and byte
sequences through helpers and loop edges. Source wrappers exercise the
unmodified c11_codec_walk.action, visit and outer helpers. Nested field
boundaries participate in layout checks, including equal-width results
with different sequence lengths. The executable probes and receipts are
in tools/native_image/check_returns.py and evidence/gen10-native/native-nested.json.

Sequences of records, variable layouts at control-flow joins and direct
construction of the full compiler without its pinned parent remain open.

### Homogeneous record sequences

The native emitter now constructs, transfers, returns and indexes VM
record sequences. The fixtures consume production c11_codec_walk.action
and visit results and project nested byte sequences. See
tools/native_image/check_returns.py and evidence/gen10-native/native-rows.json.
Physical layouts must match for all elements, even where logical field
types agree. Sequences with heterogeneous physical layouts, direct
sequences of sequences, and bootstrap independence remain open.

The optional wide_filter.json application admits one sealed image and
returns a single output page, each up to 4096 bytes. This covers the
actions input and grid output that exceed filter.json's default limits.
The patched launcher is still a bootstrap dependency. Neither incremental
stdin nor source-to-executable bootstrap independence follows from this test.

### Nested byte sequences

VM kind 6 now lowers homogeneous byte rows through the native emitter.
The source_byte fixture reads across two pages using the production
global_page_address helper. Unequal live lengths still fail admission,
including compact rows with equal physical widths. Higher nesting and
general heterogeneous snapshots remain open.

A separate source admission gap remains. In native_source_pages.mncs
replace the address lookup, guard and return with
`return source.byte_at_global<2,1024>(data,1024,2048,b);`.
With source.mncs as provider, the files compiler from 99653a9 exits 1
before publishing an image. A reduced provider with the same function
body and concrete bounds produces an image, which also needs native
admission work. The successful address-based fixture does not establish
generic source-reader support.

### Internal Nat specialization

The source admission gap above is resolved for the pinned page reader.
The verified closure already contains concrete functions. full_image
now resolves internal calls using declaration identity and ordered Nat
values before encoding each callee index. The direct byte_at_global
image matches its independent concrete control. AMD64 admission of that
compact image remains open. The second function uses SSA slots through
82, beyond the 64-slot native frame. See native_generic_pages.mncs and
native_specialized.mncs in tests/fixtures.

### Compact native slot allocation

The production byte_at_global helper now executes in the AMD64 profile.
Its 256-slot wire declaration maps to at most ten physical slots per
block in the full-page fixture. Each block is limited to 64 distinct
parameter and destination IDs and 48 aggregate words. This allocation
does not reclaim slots inside a block, so a long block can still fail
even when few results are live at once. Construction of the compiler
itself still requires the pinned parent and host toolchain.

### Reusing compact slots within a block

The native emitter now reuses expired slots when a compact block would
otherwise exceed 64 words. The 76-instruction native_pressure chain
retains the first intermediate through its final addition. A reduction
with 63 live inputs and a separate result fits. With 64 live inputs the
result would need a 65th word and is refused. This conservative policy
keeps the destination distinct even from operands read for the last time
by that instruction. Aggregate snapshot words are still allocated
monotonically. The 4096-byte image and executable limits still apply.

### Reusing the unused end of aggregate storage

Both image profiles can now reuse expired aggregate words above the last
live view. The emitter retries only after ordinary lowering fails and
discards the earlier attempt. Existing successful images keep their
layout. See native_snapshots.mncs and the native-reuse evidence for the
preceding scalar allocator. Interior gaps, live-view relocation, more
than 48 simultaneous aggregate words and bootstrap independence remain
open.

### Reusing interior storage for call results

The checkout constructor now reuses a contiguous gap for an aggregate
call result on the retry path. Both image formats passed the middle-gap
and live projected-field cases. Four simultaneously live 16-word
results still fail. The [receipt](../evidence/gen10-native/constructor-gaps.json)
records the constructor and file adapter. Interior placement for other
operations, relocation, larger frames and bootstrap independence remain open.

### Reusing interior storage for flat byte literals

The retry path can now place a flat byte sequence in an expired interior
span. A literal reserves one physical word per operand. A compact repeat
has a single operand regardless of its logical length. The live extent
above the selected gap survives subsequent allocations. Nested rows and
records keep their existing placement because their headers and payloads
can exceed the operand count.

In `tests/fixtures/native_literal_gap.mncs`, the first and third 16-word
results remain live while a new literal replaces the middle result.
Keeping the middle result live too must refuse the same allocation.
Run `tools/native_image/check_returns.py` with the files compiler, default
emitter and `--proven-emitter` for both standard and compact forms. This
still uses the pinned parent to build the source constructor.

### Reusing interior storage for nested captures

The constructor now accounts for scalar fields, nested headers, compact
repetitions and captured payloads before choosing a free span. Row
sequences also reserve their two header words. Forward copies require
the destination to start above every captured source. A live projected
view still protects its entire span.

In `tests/fixtures/native_capture_gap.mncs`, a 12-word source and a live
16-word neighbor surround an expired 16-word result. A nested record
needs 14 words and a one-row matrix needs 15. Keeping the middle result
live leaves only four words and must fail. See the
[constructor receipt](../evidence/gen10-native/constructor-captures.json).
The fixed 48-word frame, forward-copy restriction and need for a parent
compiler and host toolchain remain.

## Nominal index successor (Linux x86-64)

The [three compiler builds](../evidence/gen10-native/row-index-rebuild.json)
produced byte-identical C and ELF files. The second and third VM admissions
also agree on the artifact identity and the complete producer receipt.
The [image builder replay](../evidence/gen10-native/constructor-row-index.json)
using the third executable emitted 95,596 instructions from 31 modules.
Its full 151,595,086-byte output matched the checkout compiler.
[Single-run peak RSS](../evidence/gen10-native/row-index-memory.json)
fell from 7,079,020 to 6,157,436 KiB for the constructor and from
6,563,120 to 5,735,912 KiB for the compiler sources.

Use the [row-index rebuild instructions](../tools/native_image/README.md#nominal-index-construction-memory)
and select the resulting third/stage3.elf explicitly. The new producer
rebuilds its own source without a Language checkout. The initial checkout
seed, transport tools, VM admission, C generation and GCC remain necessary.
These results cover native SSA construction and compiler convergence.
They do not establish independent machine-code construction for arbitrary
input programs.

## Subnormal producer and transport renewal

The [subnormal renewal](../evidence/gen10-native/subnormal-transport.json)
reproduced all 40 helper executables and the same proof bytes from a cold
archive set, a 28-helper installation and a 17-helper installation. The
last path uses the existing projection catalogues to construct 11 temporary
C11 helpers from MNCS. It then rebuilds all 40 through ordinary lowering.
The 17 executables and JSON catalogues total 1,617,461 bytes versus
1,777,609 bytes for the previous installed path. These totals exclude the
compiler, source files, receipts and host toolchain.

[Replay instructions](../tools/native_image/README.md#rebuilding-with-a-smaller-installed-transport)
use the compiler-owned snapshot of seven pinned standard library modules.
No sibling library checkout is needed for the replay. This narrows the
installed seed requirement. A cold start still needs the original archives,
a verified compiler seed, VM admission, Python and GCC. CP-0040 remains open.

### Cold construction from archived Gen 9

The [isolated replay](../tools/native_image/README.md#constructing-gen-10-without-an-installed-compiler)
recovers the binary64 Gen 10 compiler with no preinstalled compiler or
helper executables, repository history or sibling standard library.
The [receipt](../evidence/gen10-native/cold-construction.json) records
three VM admissions. Gen 9 builds the divmod compiler, divmod builds the
binary64 compiler, and the binary64 compiler rebuilds itself. The last
two products agree byte for byte in C and ELF despite different admitted
artifacts. The self-build matches the existing subnormal producer receipt.

CP-0040 remains open. The isolated input includes 28 VM archives (one
compiler and 27 helpers) and three compressed C projections. Python,
VM admission and GCC remain host dependencies.

### Git-free replay and compact provider lookup

The full archived replay reproduced the cold construction receipt with
Git absent from PATH. Source deltas now run in memory with exact offsets,
context, patch hashes and ordered source digests. This removes the Git
dependency from construction. The historical binary64 evidence test still
uses Git to recover its older image builder.

A [binary64 successor](../tools/native_image/README.md#compact-provider-lookup)
narrows checked provider indices to bytes. Its 128-slot stack now copies
128 bytes per push instead of 1,024. The [three-stage rebuild](../evidence/gen10-native/provider-stack-rebuild.json)
preserves the original parent and pins the successor separately.

| Input | Parent peak KiB | Child peak KiB | Instructions |
| --- | ---: | ---: | ---: |
| Compiler sources | 5,736,520 | 4,731,788 | 86,168 |
| Project constructor | 6,157,512 | 5,115,020 | 95,596 |

The [single-run comparisons](../evidence/gen10-native/provider-stack-memory.json)
matched complete output bytes on both inputs and on six transitive
nominal lookup cases in 3- and 64-module projects. The measurements
exclude the bootstrap and C lowering processes. In particular, this
does not reduce the archived Gen 9 compiler's peak during a cold build.

### Unsigned intervals in the standalone constructor

The [interval replay](../evidence/gen10-native/constructor-intervals.json)
uses the provider-stack compiler for both emitters and the standalone
Linux AMD64 constructor. With `--prove-ranges`, equality edges intersect
the two operand ranges. An inequality edge can exclude a known endpoint.
Checked arithmetic preserves bounds for instructions reached after the
trap check. Saturating arithmetic clamps the result. A potentially
wrapping result stays unknown unless an identity proves it exactly.

The staged and standalone [range checks](../tools/native_image/README.md#proving-unsigned-ranges-during-native-construction)
produced matching summaries for 41,778 fixture executions plus 5,900
additional comparisons. The 18 new source fixtures contributed 18,480
executions with 3,440 expected traps across regular and compact images.
Each also refused a wrong digest without publishing an executable.
The standalone route reproduced the staged ELF bytes for the original
image of every fixture. Compact variants and threshold sweeps use the
raw emitter. Bootstrap archive and host tool dependencies remain open.

### Direct cold construction of the compact provider compiler

On Linux AMD64, run `bash tools/check_cold_construction.sh --provider-stack VM NEW_WORK_DIRECTORY`
with the pinned admission VM. The [cold receipt](../evidence/gen10-native/cold-provider-stack.json)
records the archived Gen-9 build, divmod, the compact provider compiler
and its self-build. Gen-9 rejected the provider sources at phase 8
during body checking (NB64), so this route keeps divmod. It applies the
ordered source changes without building a subnormal compiler executable.
The default subnormal replay retains its historical pins.

The isolated replay ran in two phases with a verified divmod handoff.
The provider and self-build produced byte-identical C and ELF, matching
the established [provider build](../tools/native_image/README.md#compact-provider-lookup).
The final executable checked signed underflow and six provider cases
covering valid imports, missing types and cycles at 3 and 64 modules.
CP-0040 remains open for independence from archived Gen-9 and helper
inputs, Python orchestration, VM admission and GCC.

### Bounds on inputs after checked operations

The [operand replay](../evidence/gen10-native/constructor-operands.json)
extends the Linux AMD64 range proof to the inputs of successful checked
arithmetic. Division and remainder retain the zero check. A subsequent
use can rely on the nonzero divisor. The first subtraction in
`7 - b` still traps for a larger value, but the surviving path can index
eight elements with `b`. The emitter also bounds factors and addends
and treats repeated operands as squares or doubles.

The 25 new fixtures cover 35,200 standard and compact image executions
with 12,722 expected traps. They include wrapping, saturation, a zero
multiplier, branch joins and one-past-the-limit controls. The complete
range run covers 76,978 executions and 5,980 additional comparisons.
The standalone constructor checks the original source images. The raw
emitter handles compact variants and resealed threshold cases. This
proof does not remove the remaining bootstrap dependencies.

### Isolated construction of the range constructor

[Cold range replay](../tools/native_image/README.md#rebuild-the-range-constructor-in-isolation)
now reaches a usable standalone constructor without sibling source
checkouts or installed compiler helpers. Two overlapping runs used the
same [handoff](../evidence/gen10-native/cold-ranges.json). The application
run used a previous isolated build, then the fresh bootstrap reproduced
its compiler, 30 helpers and provider proof byte for byte. The application
run rebuilt the admitted project, both emitters and the four-writer FILES
adapter and reproduced the checked-operand qualification log above.

CP-0040 remains open. The first phase still needs the Gen-9 compiler
and 27 helper VM archives plus three C projections. Admission and host
C compilation remain external. The separate application phase removes
the need to recover additional source modules from adjacent repositories.

### Source renewal inside the isolated constructor build

The application phase now inherits 17 helpers instead of 30. The
provider-stack compiler uses these and the bootstrap library to prime
11 temporary emitters and then rebuild [all 40 transport tools](../evidence/gen10-native/provider-transport.json)
from MNCS source. Two renewals produced identical receipts and executables.
All 40 VM identities changed from the paged-index producer. Every source
closure, entry point, C digest and ELF digest stayed the same. The
constructor, both emitters and FILES use only the renewed helper set.

The initial bootstrap still requires its archives. In a separate probe,
Gen-9 reproduced the cycle solver from source, but materializing Gen-9
itself requested that solver while checking recursive types. Removing
its archive would leave a circular dependency. The provider-stack
compiler can rebuild both the solver and specialization after that point.

## Source renewal without an inherited decoder

The paged-index producer rebuilt all 40 helpers with 16 installed parents,
no decoder executable and no seed archives in the isolated source tree.
The [renewal receipt](../evidence/gen10-native/transport-renewal.json)
matched byte for byte. The 11 temporary emitters, specialization, cycle
solver and decoder use the pre-DAG module after admission and fingerprint
verification. The other 37 builds use the new MNCS decoder. The earlier
cold materialization path still requires the decoder C archive.

Replay with the paged-index ELF and pinned VM using the
[smaller transport procedure](../tools/native_image/README.md#rebuilding-with-a-smaller-installed-transport).
Compare the resulting proof.json with transport-renewal.json.

## Streaming canonical serialization during construction

The packager feeds the MNCS JSON writer's pages directly into the MNCS
digest helper for the selected SSA and artifact seals. It holds the last
256 KiB digest page until another byte arrives or the writer finishes.
This also handles an exact page multiple. The source builder writes the
sorted artifact to private staging in pages. The snapshot compiler checks
the staging checksum again after VM admission before copying to an
exclusively created output. A failed check leaves the destination alone.

On a warmed Linux run, Python peak traced allocations for the digest step
were 5,728,459 bytes buffered and 1,580,545 streamed for 8,192 strings.
At 32,768 strings the peaks were 18,881,667 and 1,613,454 bytes. These
figures exclude child processes and input construction. The wire object,
SSA graph, DAG and generated C can still dominate whole-build memory.

Run from a checkout with qualified helpers installed. The comparison
uses the same MNCS serializer and digest implementation on both paths.

```sh
PYTHONPATH=tools python3 -B - <<'PY'
import gc, tracemalloc
import native_vm_artifact as n

n.artifact_digest([0])
for size in (8192, 32768):
    data = ["abcdef0123456789" * 16] * size
    results = []
    for mode in ("buffered", "stream"):
        gc.collect()
        tracemalloc.start()
        result = n._sha256_hex(n.artifact_bytes(data)) if mode == "buffered" else n.artifact_digest(data)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        print(size, mode, result, peak)
        results.append(result)
    assert results[0] == results[1]
PY
```

The isolated 16-parent paged-index renewal reproduced all 40 binaries
and the entire transport-renewal.json receipt. With the paged-index
producer and the previously verified 40-helper transport, the streamed
`--sources --raw` builder passed VM admission and produced ELF SHA-256
`92d6bfb29e3a3cf99253d543ed9bfca0b23c9d8c506ddad0ce3e10ca91602935`.
Running it via tools/compile_sources.sh on tests/fixtures/native_chain.mncs
for `mncs:0.2:function:mncs.compiler.live.native_chain::reuse` produced a
330-byte image with the reviewed payload SHA-256
`e490e726bf8176ab96605608cb89df3fbed1b91200e8a7b680613f53869c42d3`.
