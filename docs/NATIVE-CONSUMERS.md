# Gen-10 complete consumer images

This experimental path compiles a project snapshot into a sealed MNCSVM01
image. The native entry in full_image.mncs calls the existing project SSA
and VM emitter. It walks the resulting typed function list directly.
No host-side instruction map, target-specific literal wrapper or second
implementation of the source language is involved. The compiler uses its
normal binary input ABI. With --raw the driver writes sealed bytes directly.
The MNCS qualification application constructs the project wire requests,
checks all seven sealed images and emits the original JSON report.

## Reproduction

Run in the compiler checkout. Set PARENT to the candidate.elf from the
indexed qualification, VM to the archival admission executable, STD to
mncs-stdlib/library/std and PLATFORM to the directory containing
fs_durable.mncs and process_live.mncs. Set PROCESS to the qualified
mncs-language/library/std/process.mncs. Set STD_LIBRARY to mncs-stdlib/library.
Use a new private directory containing only the three named input files.

```sh
python3 tools/build_full_image.py --compiler "$PARENT" --vm "$VM" \
  --stdlib "$STD" --output ./image-compiler --cc clang --raw --export-c full.c
work=$(mktemp -d)
cp "$PLATFORM/fs_durable.mncs" "$PROCESS" "$PLATFORM/process_live.mncs" "$work/"
mncs-gen10 run-app tools/source_qualification/full.json --no-cache \
  --library src --library "$STD_LIBRARY" --step-budget 60000000 \
  --grant-process process_capability="$PWD/image-compiler" --grant-fs fs_root="$work" \
  -- "$PWD/image-compiler" "$work" < tools/source_qualification/pins.txt
```

The first seven names in pins.txt identify images 0 through 6 and their
corresponding requests r0 through r6. Image 0 is fs_durable_create. The
application snapshots each source once, allows 16 pages per fixture
closure and invokes only the granted raw compiler. It checks the payload
pins and table shapes, instruction widths, compact argument ranges,
internal call targets, capability slots and the exact operation sequence.
Only a complete run emits a report. Discard the private working directory
on failure. For ad hoc single-target export with either raw or JSON
results use the [native offline image application](../tools/offline_image/README.md).

First construction uses the snapshot and packaging tools, Python, the
archival admission executable, the C11 emitter and a C compiler. To repeat
the final construction step offline, verify full.c against the recorded
translation_unit digest, then run `clang -std=c11 -O1 full.c -o rebuilt -lm`.
Run `./rebuilt snapshot image` with a trusted binary request. A refused
closure yields an empty file. Verify the image and its independently
pinned digest before granting effects. The compiler executable needs only its snapshot
and output path to serialize the image. The verified parent self-rebuild
and the new image compiler are separate products. No seed is replaced.

## Image contract

The loader checks a SHA-256 digest over bytes 40 through the end. Pin the
expected digest independently before authorizing any operation. The image
has one exported function with local ID 42. Its function index is resolved
from the full target identity. Internal calls use exact declaration
identity. The serializer assigns global block indices, reverses branch
arguments to match descending SSA parameter IDs, and binds dense slots
without reordering record fields. A pre-tested bounded loop gets one extra
header visit for exit. Each function can have at most one such loop.

The supported profile is limited to the tested, verified closures and the
instruction subset accepted by the serializer. It supports at most 32
functions, 64 blocks, 128 instructions, 512 argument slots, 16 arguments
per operation, 256 local slots per function and a 4096-byte image.
The limits apply together. Closures of up to 64 instructions first try the original 32-byte
rows and 64 slots. Larger closures and short closures needing more slots
use compact rows. They set bit 15 of the instruction count
inside the sealed payload. The 18-byte rows store eight one-byte fields
(opcode, destination, three sources, intent, operation, argument count)
and five little-endian words (two auxiliaries, argument offset, type,
immediate). Out-of-range immediates are refused. Blocks are addressed by
their SSA IDs even when nested branches precede a lower-numbered join.
Unsupported programs return no bytes. This profile does not yet include
general generic specialization, complete schema metadata or full
failure-edge encoding. The fixed local IDs are 7 for fs_root and 8 for
process_capability. Neither confers authority. The trusted caller chooses
the corresponding VM provider, exact image and allowed operations.

The seven regression closures include create, read, replacement, journal
append and recovery, one-argument execution and start/cancel/reap. The VM
live fixture exercises both the stale-length refusal and the staged
replacement. Journal recovery checks magic and record boundaries across
independent launches. See evidence/gen10-native/journal-20261227.json.

## Resident stdin and stdout

The standalone service links the compiled MNCS frame reducer and a pure
MNCS application handler. Its C adapter owns descriptor I/O, short reads,
partial writes, arena release and transport errors. The same MNCS policy
checks incoming frames and outgoing replies. Each handler receives one
complete frame of up to 1024 bytes and up to 64 bytes read at offset zero
from a caller-opened regular file on descriptor 3. Use a read-only
descriptor for the selected workspace source. The adapter never opens
paths supplied by a request. The snapshot follows the opened inode.
Reopen it after replacement. This is a trusted service, not a sandbox.

With the qualified stage3.elf under .build/gen10, run the echo fixture.

```sh
python3 tools/build_stdio.py --vm "$VM" \
  --target mncs:0.2:function:mncs.stdio.test.v1::handle \
  --output ./resident tools/stdio_runtime/echo.mncs
python3 tools/stdio_runtime/check.py ./resident
```

For an application use dependency-first source paths and an entry with
two bounded byte views (1024 and 64) returning a 1024-byte bounded view.
The reply must be a single valid Content-Length frame. No Python process,
VM subprocess, JSONL transport or socket is needed at runtime. Exit 0
means clean EOF, 2 means malformed or truncated input and 3 means an
invalid descriptor, transport error or invalid reply. The loop is serial
and blocking. Use supervisor deadlines for untrusted peers. There is no
in-flight cancellation or general LSP implementation. The Platform probe
used a private pure handler adapted from its corrected response functions.

## Native compilation from source files

Build the source entry with the same pinned inputs and add --sources to
--raw. The resulting executable accepts source descriptors and pages
instead of a previously prepared project snapshot. The Fedora driver
copies each regular file once into private temporary storage. It supplies
the labels, lengths, 1024-byte pages and target. The MNCS project planner
validates the layout and computes the fingerprint. The compiler builds
the typed project, verifies the closure and emits the sealed image.
The driver checks the payload digest and uses an exclusive hard link to
publish a new file. Grant effects only against an independent reviewed pin.

Use the direct file entry below for live qualification. The historical
raw descriptor replay in GENERATION-10.md retains the separately pinned
shell serializer for comparison.

```sh
python3 tools/build_full_image.py --compiler "$PARENT" --vm "$VM" \
  --stdlib "$STD" --sources --raw --cc clang --output ./source-compiler \
  --export-c DIR/full.c
```

### Direct file entry and producer readiness (Fedora experiment)

Build the preceding --sources --raw target with --export-c DIR/full.c.
The process result schema export has SHA-256
728f4b0f547b731e87c47777057db9e9a7f29d45607a9b04fbaa59c2cd52a81c.
The earlier untagged export has SHA-256
0bb7a2d7e7c60c8e558c9231623f551ebc27f007c0ff2551d4c64efd51811acb.
The following command links the generated entry to a replaceable file
adapter tied to that generated ABI. Use a trusted, isolated include directory.

```sh
clang -std=c11 -O1 -IDIR tools/source_files.c -o files -lm
./files mncs:0.2:function:mncs.vm.live.children::pair ./pair.bin \
  "$PROCESS" "$VM_REPO/tests/live/children.mncs"
python3 tools/test_owned_compile.py ./files "$LANGUAGE_LIBRARY" \
  "$VM_REPO/tests/live/children.mncs"
```

The executable snapshots up to 64 regular files (1 MiB each, 4096
1024-byte pages total) into the native descriptor ABI. It verifies
the sealed result with the exported MNCS standard SHA-256 routines and
publishes by exclusive hard link. The pinned translation unit uses slots
7, 8, 11 and 28 for constants, initialization, update and finalization.
Recheck that mapping and run the independent payload pins on regeneration.
No shell, dd, Python, binary request file or compiler subprocess runs
during ordinary compilation. The export still depends on the pinned
parent, archival VM, Python and C11 construction. Replace this adapter
when native file and process entry construction covers those operations.

The opt-in live test requires a Fedora user bus and mncs-gen10. Only
grant this executable to trusted callers with reviewed paths. Its OS
file access is independent of the supervisor's fs_root. The supervisor
uses an empty, private cwd identical to fs_root. In --owned mode the
producer waits for a one-byte go file (500 bounded polls), then compiles
and publishes image. The MNCS supervisor releases only a contained
Running handle, requires confirmed exit and cleanup, and reads the
file in 64-byte pages. Single-byte returns 1 through 8 are failures.
Use a new directory per attempt. Never retry unknown process outcomes
as successes. The test compares every returned byte against an
independently pinned build and rejects reuse before launch.

This is cooperative readiness and bounded file capture for a producer
with an explicit output contract. Ordinary process pipes retain the
1024-byte per-stream limit. The supervisor runs on research bytecode.
The new fixture does not establish mixed-effect lowering on every backend.

### Relocatable seed, Fedora x86-64

Use the [native object command](../tools/source_export/README.md#link-a-reviewed-object)
with the reviewed files.o in the live Gen-10 evidence bundle. The controller
checks the object, runs GNU ld with the glibc startup files, measures the
executable and publishes it exclusively. This path requires the Gen 10
application runner. It does not invoke Python, GCC, Clang or the archival VM.

### Qualify the direct entry

Use absolute input paths, Platform revision `88eb5e0` and the paired
historical Process and VM sources. Set STD_LIBRARY to the current Stdlib
library directory. The application uses an empty private directory as
both its filesystem grant and the child working directory. It leaves
the ten images there for inspection.

```sh
work=$(mktemp -d)
mncs-gen10 run-app tools/source_qualification/app.json --no-cache --library "$STD_LIBRARY" \
  --grant-process process_capability="$PWD/files" --grant-fs fs_root="$work" \
  --step-budget 30000000 -- "$PWD/files" "$work" "$PLATFORM/fs_durable.mncs" \
  "$PROCESS" "$PLATFORM/process_live.mncs" "$VM_REPO/tests/live/children.mncs" \
  "$PWD/tests/fixtures/gen10_process_pair.mncs" < tools/source_qualification/pins.txt
```

The MNCS application checks the table digest before launching any child.
It verifies missing-target refusal, ten printed pins, exclusive publication
and each published image's magic, length, embedded digest and payload.
The unsplit pair in row ten exercises compact slots with 42 instructions
and SSA IDs through 74. The file adapter still uses C for file I/O.

The seed remains a compiled bootstrap input. To regenerate it from the
pinned full.c export above, run clang -std=c11 -O1 -IDIR -c
tools/source_files.c -o files.o. Toolchain differences can change the
object digest. A new object requires independent qualification and pin
review. The initial export still requires the compiler parent, Python,
and archived admission path. This is a link-stage independence result.

### Compact instruction overflow

The source-image builder applies `bootstrap/gen10/compact-literals.patch`
to the pinned serializer in memory. For compact closures with 129 through
256 input instructions it counts the surviving instructions before placing
the argument table. The VM still accepts at most 128 compact instructions
and the entire image must fit in 4096 bytes. Smaller closures keep their
existing encoding, even when they contain duplicate literals.

Only integer and byte constants in a verified function's entry block can
be shared. Their kind, bit width, signedness and immediate must match.
The first slot dominates all redirected uses. Redirects apply to direct
operands, argument lists, branches and returns, and reset at each function.
No effect, arithmetic check or branch is removed. The extra sizing pass
runs only on overflow. An oversized result fails before publication.

Use the absolute path to the newly built direct adapter as FILES. The
MNCS gate generates four sources in a fresh private root, checks both
historical 64-addition pins, requires refusal for 65 distinct literals
and checks all redirected operands for 65 copies of the same literal.

```sh
work=$(mktemp -d)
mncs-gen10 run-app tools/source_qualification/compact.json --no-cache --library "$STD_LIBRARY" \
  --grant-process process_capability="$FILES" --grant-fs fs_root="$work" \
  --step-budget 30000000 -- "$FILES" "$work"
```

For the ten historical source-image pins in
the direct entry qualification above, use Platform revision `88eb5e0`.
The sealed stream test also exercises combined
checks on live stdout and stderr lengths.

### Compact record updates

The source-image build applies `bootstrap/gen10/compact-slots.patch`
after the literal pass. The VM emitter records the first generated ID
for functions whose lowered values exceed the compact frame. The
serializer leaves every original SSA ID intact, including block
parameters and explicit field projections. Functions that already fit
retain their slot numbering.

A record update lowers to a contiguous run of generated projections
followed by a record constructor. The constructor copies its argument
values to the VM pool. At that point the next update may overwrite those
temporary slots. Other generated results, including loop bounds, keep
distinct slots until function exit. A broken run, an unavailable operand
or a frame that still overflows fails this allocation attempt. This pass
reclaims temporary slots only.

The stream suite in tools/process_runtime/check_paged_live.py checks
independent stdout and stderr guards on two live children. It inspects
the destination slots and constructor arguments for all four record
updates. A third guard exercises the fallback below.

### Block parameter allocation

If the wide and original compact layouts fail, the source-image builder
tries a compact frame with separate ranges for inputs (0–15), current
block parameters (16–31) and results (32–255). It maps logical result
IDs below 2048 in emission order and resets the map for each function.
The same mapping is used for direct operands, calls, branch arguments,
conditions and returns. An unmapped use fails serialization. A block
parameter is available only in its own block. The VM snapshots all
outgoing arguments before it overwrites the shared parameter range,
including on loop backedges. The fallback leaves previously encodable
images unchanged and retains the VM's instruction and byte limits.

Run from the compiler root using the same inputs as the live stream suite

```sh
python3 -B tools/process_runtime/check_frame.py "$FILES" "$VM_REPO" "$OVERLAY_LIBRARY" "$PATCHED_CLI"
```

The pure guest exercises both outcomes at the last of eight guards and
checks that 17 block parameters are rejected. The live stream suite
exercises the fallback with a loop, two writers and three guards.

### Sharing entry-block field reads

When the earlier layouts fail and the original program exceeds 128
instructions, the source-image builder retries the remapped frame with
field sharing. Only single-input record projections in the function's
entry block qualify. The key combines the permanent source slot and
field ordinal in a range disjoint from integer literal keys. Two reads
of different fields or different records remain distinct. Each function
gets a fresh table. No HostCall is removed or reordered.

The four-writer [streaming fixture](../tools/process_runtime/four.mncs)
uses separate requests derived from one record. It checks the repeated
projections through live execution with distinct stdin tags. The compact
format still allows at most 128 instructions in a 4096-byte image.
