# Single-target Fedora process binding

The existing process provider owns the systemd unit, deadline and cleanup.
This replaceable Linux adapter handles startup ordering, exec status and
concurrent pipe transport. The MNCS owner in mncs-vm/src/vm/process_stream.mncs
validates the results and supplies the release signal. Targets need no changes.

Build one binding per operator-reviewed absolute executable path. For example

```sh
clang -std=c11 -Wall -Wextra -Werror -DMNCS_PROGRAM='"/usr/bin/cat"' \
  tools/process_runtime/bind.c -o bound-cat
python3 tools/process_runtime/check.py "$VM_REPO" "$LANGUAGE_LIBRARY"
```

Grant the binding by exact path. Keep the binding and target immutable
during use. Require trusted callers, arguments, environment and target.
The binding forwards argv and inherits stdin. It does not interpret a
target path from the request. Use a new empty 0700 cwd matching fs_root.
The adapter and target share credentials and the workspace. The directory
is not an isolation boundary against malicious code. Account for both
processes and provide an outer deadline. Remove the directory after use.

Once the supervisor confirms containment it creates go containing byte 1.
Before release, the adapter waits at most 500 polls of 10 ms each. It
creates out and err exclusively, polls both pipes until EOF, and continues
draining after each 4096-byte prefix fills. Only a successful exec and
wait with completed transport produce a four-byte receipt on stdout.
The bytes are version 1, signal flag, exit value or signal number and
two overflow bits (1 stdout, 2 stderr). A failed exec produces no receipt.
The target status is independent of the adapter's successful exit.

The Fedora integration test checks twelve cases, including five separate
fast exits, exact-cap binary data, and 65536 stdout plus 131072 stderr
bytes with both prefixes checked. By default the MNCS consumer retrieves pages
after reap. For live consumption build with -DMNCS_LIVE and use
transact(req,true) with a matching owner. Rebuild old live bindings.

Each 1024 retained bytes across both pipes yields r0 through r7 in order.
EOF yields eN with N equal to the number of full windows. The owner reads
64-byte pages, checks prior prefixes and acknowledges each marker via aN.
An exact 8192-byte capture therefore has nine acknowledgements including
EOF. The adapter keeps draining past both retention limits. This protocol
requires a noninteractive target that can reach a window boundary or EOF
without input from the consumer. Each acknowledgement wait is bounded.

Run python3 -B tools/process_runtime/check_concurrent.py "$FILES" "$VM_REPO"
"$LANGUAGE_LIBRARY" on one line to test two simultaneous VM invocations
using the sealed progress image. Each has its own private workspace and
tagged executable. The check requires overlapping release-to-EOF intervals,
acknowledgements interleaved with guest polls, both exact 4096-byte tagged
streams and successful cleanup. The files executable is the direct source
compiler. Use the matching VM guest cursor implementation.

With a VM supporting explicit window cursors, add -DMNCS_PROMPT alongside
-DMNCS_LIVE to yield immediately on a short first read. Remaining windows
are still 1024 bytes, with one terminal EOF acknowledgement. The producer
in check.py waits for a0 after a single byte, then fills both retained
streams. This is one initial prompt, not arbitrary bidirectional interaction.

Run `python3 -B tools/process_runtime/check_pair.py "$VM_REPO" "$LANGUAGE_LIBRARY"`
for the shared-session rendezvous. Each contained child publishes a unique
marker and waits for the peer before writing distinct results. The fixture
holds both processes briefly to make launch observation reliable. Unknown
fast exits stay unconfirmed. The second run cancels and reaps both children.

### Two live targets

Build bind.c with MNCS_LIVE, MNCS_PAIR and optionally MNCS_PROMPT. The
VM stream_pair owner supplies lane 0 or 1 as a private first argument.
The default pair profile rejects extra arguments. For a trusted target
that accepts guest arguments, compile with MNCS_PAIR_ARGS and use the
matching VM stream_pair provider. It escapes $ as %D and % as %% to
prevent systemd-run expansion. The adapter decodes once after removing
the private lane. Each of up to 255 arguments must fit 1024 encoded
bytes. Fixed MNCS_WORKER_APP profiles always reject extra arguments.
Each producer owns separate spool files in the same mode 0700 workspace.
A lane acknowledges stable windows independently and the other can keep
making progress. Run check_duplex.py with VM_REPO and LANGUAGE_LIBRARY.
The cross-ack fixture requires both prompts before either child can
finish. The suite also checks paired cancellation, asymmetric exit 127
and truncation while draining. For native MNCS workers set MNCS_PROGRAM
to the absolute launcher and define MNCS_WORKER_APP, MNCS_WORKER_LIB
and MNCS_WORKER_STD as trusted absolute paths. That profile supplies a
fixed run-app argument vector without guest flags or nested grants.

### Paired guest HostCalls

Run `python3 -B tools/process_runtime/check_lanes.py FILES VM_REPO LANGUAGE_LIBRARY`
on the Fedora user bus. FILES is the Gen-10 source-image compiler. The
pinned guest starts two producers with different stdin, observes the
second, then reaps in reverse order. Both producers require a live peer
acknowledgement. The test checks both 4096-byte spools per target,
the 64-byte guest projections and truncation, exit 17, and cancellation
and cleanup of both owned children when observe is denied.

The fixed worker launcher in worker.c accepts an optional build-time
MNCS_WORKER_PROFILE string. It becomes one application argument after
the launcher separator. The executable still rejects any caller-supplied
arguments. Without the macro, the application receives no arguments.
The Index page worker uses this to distinguish continuation frames from
legacy unframed bytes without interpreting document contents as commands.

### Ordered groups

Run python3 -B tools/process_runtime/check_group.py "$VM_REPO" "$STDLIB_LIBRARY"
with the patched Linux bootstrap runner on PATH as mncs-gen10. Workers
must all arrive before they can publish in reverse order. The 16-child
case checks 32 KiB across both streams, a nonzero exit and ordered
results. A separate live guard consumes one of the 16 provider slots,
forcing the group to cancel and reap the first 15 children after the
last start is refused. The test also covers full cancellation and
effect-free refusal of undersized allowances.

### Four live bytecode children

Build the paired transport with MNCS_LANE_COUNT=4 for the VM run_width
profile. The default remains two lanes. To test with the native files
compiler and a Linux user manager, run

    python3 -B tools/process_runtime/check_lanes.py "$FILES" "$VM_REPO" "$STDLIB_LIBRARY" 4

Each producer waits for acknowledgements from all four lanes before
writing its remaining output. The test checks the eight 4096-byte
spools, the first child's guest-visible prefixes and exit status, and
cleanup after a denied observe. Omit the final argument for the pair.

### Standard paged capture

With the native files compiler, VM checkout, standard library and
mncs-gen10 on PATH, exercise the live ProcessCapture guest on Linux with

    python3 -B tools/process_runtime/check_pages.py "$FILES" "$VM_REPO" "$STDLIB_LIBRARY"

The regular VM run entry point reads the operation 32 result marker.
Legacy untagged capture images use run_capture. Both use the same MNCS_LIVE adapter. The guest can
index up to 4096 bytes per stream in the capture profile. Requests beyond
that limit are refused before launch.

### Direct multi-page ProcessCapture

Run the compiled guests on Linux with a user manager and /usr/bin/cat.

    python3 -B tools/process_runtime/check_direct.py "$FILES" "$VM_REPO" "$STDLIB_LIBRARY"

The VM process_host.run entry accepts the target process grant
alone. The echo guest supplies 4096 repeated bytes plus a binary input
chunk. The producer guest checks three separately tagged stdout pages,
a short stderr page and both truncation flags. The rejection cases
require zero external effects for a denied grant and a request exceeding
the remaining VM pool. This test uses no filesystem grant or spool adapter.

### Mixed result schemas

    python3 -B tools/process_runtime/check_schema.py "$FILES" "$VM_REPO" "$STDLIB_LIBRARY"

Rebuild FILES from the updated serializer. Both instruction layouts carry
the standard capture result marker (intent 8) in the sealed payload.
Ordinary process results retain intent 0. The mixed fixture requests the
same limits twice and checks both flat and nested representations. The
negative cases deny operation 32 or supply an unknown intent. Neither
may launch a target. Deploy the matching VM before trusting new images.

### Direct live process observation

    python3 -B tools/process_runtime/check_progress.py "$FILES" "$VM_REPO" "$STDLIB_LIBRARY"

On Linux with a user manager, this compiles a bytecode guest and grants
only the fixed test target. Two children each write a random byte before
waiting for the guest to relay it. Successful release lets each write
4096 bytes per stream. A denied observe must leave both children cleaned
up without releasing either writer. The test also checks acceptance of
a 4 MiB provider limit and refusal one byte above it. Flat observation
and result views remain bounded at 1024 bytes per stream.

The rounds guest in the VM checkout uses four successive 256-byte writes
on stdout of one child and stderr of the other. Each writer blocks until
the guest relays the random byte at the new end. The test expects eight
running observations, two successful reaps and 20 effects in total.
An early-return variant stops after 512 bytes on each stream. The owner
must cancel and reap both children, charge 14 effects including cleanup
and return provider failure. The original one-byte and denial tests still
run against the same fixed executable.

### Paged lifecycle HostCalls

Use the patched Gen-10 CLI and process overlay described in
bootstrap/gen10/README.md. Use an optimized CLI for the timing-sensitive
writers. Build FILES from the current --sources export and use a VM
checkout containing profiles/paged. On Linux with a user manager run

    python3 -B tools/process_runtime/check_paged_live.py "$FILES" "$VM_REPO" "$OVERLAY_LIBRARY" "$PATCHED_CLI"

The compiler seals intent 9 for ProcessPagedObservation on observe,
cancel and reap. The VM paged_host entry reserves the requested byte
limits jointly with the rest of the guest pool. The guest relays
unpredictable tails from stdout and stderr after 1152, 2304, 3456
and 4608 bytes. Only the test process is granted. The test also denies
observation, supplies an invalid start intent, requests more pool space
than remains and explicitly cancels both writers. The default flat
entry cannot execute the new lifecycle result type.

### Pure worker descriptor boundary

The fixed `worker.c` launcher passes stdin, stdout and stderr to the worker
application. It closes all higher descriptors before exec, including any
copies of a directory lease. On Linux the launcher requires the close_range
system call and exits 126 if descriptor isolation fails. It never unlocks
the parent's shared open file description. Build the worker again when
upgrading an installed leased application. The parent application keeps
its own descriptor until exit.

### Sealed incremental output

The Gen-10 source-image build applies `bootstrap/gen10/stream-intent.patch`
to the declaration checker and serializer in memory. This keeps historical
bootstrap inputs reproducible. The resulting closure hashes cover the
changed modules. Rebuild FILES as described in docs/NATIVE-CONSUMERS.md
with `--sources --raw --export-c DIR/full.c`. Compile the adapter with
`clang -std=c11 -O1 -DMNCS_PROFILE_DISPATCH -IDIR tools/source_files.c -o files -lm`. Use the Linux CLI built with apply-unix.sh and a
disposable library containing the standard process module with both
paged-process-stdlib.patch and stream-process-stdlib.patch applied, plus
the modules from bootstrap/stdlib. Run from the compiler root

```sh
python3 -B tools/process_runtime/check_paged_live.py "$FILES" "$VM_REPO" "$OVERLAY_LIBRARY" "$PATCHED_CLI" --stream
```

Add both `profiles/stream` from Compiler and `profiles/paged` from VM to
the VM host's library roots. Call `mncs.compiler.stream_host.v1::run` with
the same arguments as paged_host.run. Intent 10 selects incremental
observation, cancellation and reap (operations 34 through 36). Start
retains intent zero. The profile delegates other instructions to the
paged host. Only the authorized lifecycle operation can consume bytes.
The executable grant, image digest, effect budget, handle generation and
cleanup checks remain in force.

Each child has two stream offsets. The VM also tracks how much of its
reservation has been populated by any layout. A snapshot can run ahead
of the stream offsets. On the next stream read, the existing paged host
checks the overlap and appends only unseen bytes. Reusing a child slot
starts fresh offsets. Reap retires the guest handle. Reservations and
existing page descriptors stay live for the rest of the run, so the
12288-cell VM pool still bounds combined capture and guest state.

The same `--stream` invocation also exercises all four owned child slots.
Each writer receives its own stdin tag and emits two 1152-byte stdout
chunks. The last byte encodes the writer and round plus five random
bits. All four writers must receive their respective bytes back through
the guest before they can finish. The guest reaps them in reverse order.
The overflow case requests a fifth child with zero capture limits.
The VM charges the attempt, refuses it before dispatch and cancels and
reaps all four live children.

### Reusing a live slot

The same `--stream` check runs [rotate.mncs](rotate.mncs). Three writers
stay owned while a fourth writes a 1152-byte stderr challenge and exits
with code 17 after the guest replies. Its replacement uses the same
request, writes a different stderr challenge and exits with code 23.
The guest reads each peer's stdout and the fourth slot's stderr. It
requires both exit codes to be present to produce 1723. Three continuing
writers and two successive writers reserve 9216 bytes in total.

The `stale` variant starts the replacement and then asks for another read
through the retired handle. The VM charges the request and stops before
provider dispatch. Four cancellations and four more completed reaps
must follow. The test checks that no second-round replies were sent.

### Changing the request inside the loop

With the default `--sources` adapter the stream suite also runs
[dynamic.mncs](dynamic.mncs). It builds a new request inside the loop
using the iteration number as stdin. The writer records bytes 0 and 1
in separate files. This distinguishes guest-supplied input from the
fixed-request test, where the writer infers the round from a marker.
The guest still checks both exit codes and exchanges eight challenges.

The [compact serializer pass](../../bootstrap/gen10/compact-blocks.patch)
runs only after the previous layouts fail. A field can share an earlier
read when the record slot and field ordinal agree inside one basic block.
Literal keys also include the type. Block transitions forget all available
expressions because slots 16 through 31 are rebound. Redirects survive
for existing SSA uses, and function boundaries reset both tables.

The live checker inspects slot 18 specifically. In the loop it holds
the gate request, and at exit it holds a child result. Reading field 0
must produce separate instructions. The distinct-base variant uses the
original request for the writer and the gate for the two control calls.
It checks that even matching field ordinals in the same block remain
separate when the records differ. The checker also exercises five
separate guards and verifies that a sixth exceeds the profile.
