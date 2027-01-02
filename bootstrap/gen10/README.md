# Gen-10 structured publication

Use a fresh Stage-0 checkout of epi13/mncs-language at
`f06513c35583ab74258b360ca4a903d9b487f14f`. The Rust workspace was retired
from Language main. In Git Bash, from that checkout with the compiler
checkout alongside it, run

```bash
set -eu
git apply --cached ../compiler/bootstrap/gen10/windows-publication.patch
git apply --cached ../compiler/bootstrap/gen10/owned-admission.patch
for file in crates/mncs-model/src/structured.rs crates/mncs-cli/src/main.rs crates/mncs-embed/src/lib.rs crates/mncs-embed/tests/embedding.rs; do
    git show ":$file" > "$file"
done
cargo test --locked -p mncs-embed --test embedding owned_and_frozen_admission_agree -- --exact
cargo test --locked -p mncs-model --lib structured::tests
cargo build --locked -p mncs-cli
```

Applying against the index avoids machine-dependent CRLF conversion.
The compiled executable is target/debug/mncs.exe on Windows. See the
[Windows job](../../.github/workflows/windows-publication.yml) for the exact
Lineage and library revisions and the real destination regression.

The writer syncs and closes a unique temporary file in the destination
directory. Windows commits the same-volume rename with
[MoveFileExW](https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-movefileexw)
using REPLACE_EXISTING and WRITE_THROUGH. No copy/delete fallback is
permitted. Other systems retain the rename, parent sync and grant root
sync. Failed barriers propagate to the caller. Storage hardware and the
filesystem must honor flush requests. The tests exercise the API and
on-disk contents without simulating power loss.

## Linux literal process arguments

The archived Linux process provider passes an explicit argument vector
through systemd-run. Its default expansion can remove an argument such
as `$*` and substitute manager values for `${HOME}` before env -i runs.
The Linux patch disables expansion for the whole command, including
environment entries. It requires systemd-run with --expand-environment=no.
There is no retry with expansion enabled.

Use a fresh disposable checkout of the archive pinned above, separate
from the clean VM oracle. From that checkout on Linux with a user bus,
cgroup v2, Python 3 and jq, run

```bash
git apply ../compiler/bootstrap/gen10/windows-publication.patch
git apply ../compiler/bootstrap/gen10/linux-literal-process.patch
git apply ../compiler/bootstrap/gen10/owned-admission.patch
../compiler/bootstrap/gen10/check-linux.sh ../mncs-stdlib/library
```

The script runs three live provider regressions and uses the rebuilt
debug CLI for the MNCS probe. Only /usr/bin/printf is granted to MNCS.
The probe requires Exited, containment, exact bytes, a successful exit
code, launcher reap and cleanup. Installed runners require a rebuild.

Concurrent observers serialize finalization per child. The final status
includes bytes drained after exit, so an 8192-byte limit accepts exactly
8192 bytes and reports OutputExhausted for 8193. Both waiters and a later
observer must see the same retained prefix and truncation flag. The final
observation takes ownership of the drained buffers. Starting another child
skips copying retained terminal output during registry maintenance.

The Linux service first runs /usr/bin/cat on a fresh 0600 FIFO under
the operator's private /run/user/UID directory. The provider waits for
the matching loaded unit in start-pre and its cgroup.events file, then
opens and closes the FIFO writer to release the reader. The target
inherits the original streams. A nonblocking writer cannot release a
missing reader. The provider stops trying at the earlier of the request
deadline or two seconds. TimeoutStartSec bounds a stalled reader even
if the provider exits. The gate is unlinked on scope exit. A hard crash
can leave a stale FIFO until the runtime directory is retired. Names
are unique per unit and creation refuses collisions. As with the user
bus itself, other processes running as the operator must be trusted.
No late unit lookup alone establishes readiness.

To reproduce Media M-006 on Linux with the user bus available, build with
`linux-literal-process.patch` and use trusted Media
`2f1c1e3962fdab6b9f896164b1e96cc317560947` and Stdlib
`f04c01fb8b7729b1fd00b4419b462c411f2c4413` checkouts. Run
`python3 bootstrap/gen10/check_media_readiness.py CLI MEDIA STDLIB`.
The probe removes the two retry loops in a temporary copy, runs the PNG
checks with ImageMagick and ffprobe and requires eight successful results.
It leaves the user slice CPU quota unchanged. This tests the patched
provider independently of Media's own compiler pin and retry policy.

## Owned backend admission

The pinned bootstrap previously serialized each freshly compiled backend
as JSON and immediately deserialized it for admission. The CLI now releases
the frontend and unused compiler emissions before moving the backend into
the same validator used by frozen JSON. Both paths check callable uniqueness,
artifact identity and legacy normalization. The compilation request and
cache wire format are unchanged. This patch affects bootstrap memory use.
It still requires the reference compiler.

## Live paged observations on Linux

Use the pinned disposable archive above with the Linux literal process
patch. Keep the installed Stdlib unchanged. From the archive root with
COMPILER pointing to this checkout and STDLIB pointing to mncs-stdlib
at 90eaa0c, run

```bash
set -eu
patches="$COMPILER/bootstrap/gen10"
git apply "$patches/paged-observation.patch"
cargo build --locked -p mncs-cli
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/std"
cp "$STDLIB/library/std/process.mncs" "$work/std/"
(cd "$work" && git apply "$patches/paged-process-stdlib.patch")
"$patches/check-rounds.sh" target/debug/mncs "$work"
```

The mncs.std.process.v1 overlay adds observe_pages, cancel_pages
and reap_pages. Each takes a ProcessHandle and returns ProcessPagedObservation
under the existing process_run authority. The fields match ProcessObservation
except stdout and stderr are each [[byte; up_to 4096]; up_to 1024].
Read the cumulative length with captured_length and consume bytes after
the previous length. These snapshots rematerialize the captured prefix.
Truncation means the provider discarded bytes. The original observe
still reports truncation at its 1024-byte transport boundary. Only reap
confirms cleanup.

The fixture grants one executable. Two writers on separate streams wait
for random challenges to be returned at 2048, 4096, 6144 and 8192 bytes.
It checks four flat and eight paged running observations and two paged
reaps. This extension targets the pinned bootstrap CLI. For compiled
guests use VM 3b54504 or later with the optional paged_host profile.
See the [live guest test](../../tools/process_runtime/README.md#paged-lifecycle-hostcalls).

## Bounded application input

Apply `application-stdin.patch` to the bootstrap index after the other
CLI patches and before exporting the staged files for compilation.

```sh
git apply --cached ../compiler/bootstrap/gen10/application-stdin.patch
git show :crates/mncs-cli/src/main.rs > crates/mncs-cli/src/main.rs
cargo test --locked -p mncs-cli --bin mncs application_stdin_tests
cargo build --locked --release -p mncs-cli
bash ../compiler/bootstrap/gen10/inputs/capture.sh target/release/mncs ../mncs-stdlib/library application
```

An application descriptor can select an integer `stdin_limit` from 0
through 4096 bytes. Omission retains 1024. Match the entry record's
stdin capacity to the chosen limit. This is a whole-input interface.
The launcher reads at most one extra byte to detect overflow and rejects
an oversized input before calling the entry. Interactive terminals still
supply empty input. No process, environment or filesystem grant is added.

## Install the Windows command

Run `powershell.exe -NoProfile -File bootstrap\gen10\install-windows.ps1` as the
user that runs workloads. This requires Git, the MSVC Rust toolchain with
Cargo, the Windows SDK and Visual C++ build tools. The script fetches pinned
public Git snapshots, applies the Windows bootstrap patches, handles drive
letters with Rust's platform path parser, and builds the locked release CLI.
Build files stay under %LOCALAPPDATA%\MNCS-Gen10. The installer runs an
MNCS test with the pinned test and standard libraries before publishing
bin\mncs-gen10.exe and updating this user's PATH and MNCS library roots.
It leaves other developer checkouts alone. Reopen the shell and restart
long-running workers to pick up the installation. The compiler snapshot is
`3fd93f6`. Use `--library "$env:MNCS_GEN10_LIBRARY"` for the terminal module.
The optional `-PrepareOnly` switch fetches and patches the pinned sources
under the build directory without compiling, publishing or setting user
variables. Repeating preparation restores the managed source paths from
their pins and preserves Cargo build output.

Verify from a new PowerShell session with the following commands.

```powershell
Get-Command mncs-gen10
mncs-gen10 test "$env:LOCALAPPDATA\MNCS-Gen10\build-d4e700e\gen10-path.mncs" --library "$env:MNCS_TEST_ROOT\native" --library "$env:MNCS_LIBRARY_PATH" --format json
```

### Static proofs

Apply `static-proofs.patch` after the runtime patches in the pinned Language
checkout. For an index-only application also materialize
`crates/mncs-model/src/obligations.rs` and `crates/mncs-compiler/src/frontend.rs`
from the index before building.

```bash
git apply ../compiler/bootstrap/gen10/static-proofs.patch
cargo test --locked -p mncs-model --lib static_proofs
cargo build --locked -p mncs-cli
mkdir -p proofs && target/debug/mncs obligations ../compiler/bootstrap/gen10/static_proofs.mncs > proofs/report
target/debug/mncs run-app ../compiler/bootstrap/gen10/proof_gate.json --no-cache \
  --library ../mncs-stdlib/library --step-budget 128000000 \
  --grant-fs fs_root=proofs --grant-sha256 binary=target/debug/mncs </dev/null && rm -rf proofs
python3 ../compiler/bootstrap/gen10/check_proof_joins.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_interval_cases.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_loop_bounds.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_counted_ranges.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_region_ranges.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_guarded_ranges.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_finite_guards.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_branch_ranges.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_finite_recurrences.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_chain.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_guarded_loops.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_transforms.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_products.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_nested.py target/debug/mncs
python3 ../compiler/bootstrap/gen10/check_chain.py target/debug/mncs crossing
```

Binary64 values propagate in at most three closed intervals per value.
Negative, positive and zero-containing intervals merge separately so
selecting between -3 and 2 preserves nonzero evidence. A selection joins
both arms. Branches carry visible values and bind block arguments in parallel.
Only facts shared by every reachable predecessor survive. The checker drops
implicit incoming facts above 256 tracked values and uses local reasoning if
the graph does not stabilize within 16 rounds. Arithmetic checks all endpoint
combinations across every pair of intervals and refuses division when any
divisor interval includes zero, including zero produced by underflow.
Integer selection joins both arm ranges before arithmetic and index checks.
Integer block parameters use candidate ranges derived from incoming edges.
Every edge, including backedges and opaque inputs, must fit before a candidate
can discharge an obligation. Growing ranges widen to the full declared type
after five rounds. Shadowed names or lack of convergence within twelve rounds
fall back to the original analysis with full block parameter types.
Comparisons
require finite operands. Negation preserves finiteness, and sin/cos produce
finite facts without assuming portable bit patterns. Unknown inputs, overflow
and division by either signed zero retain the trap. Runtime checks stay in place.

For a local integer comparison, each select arm can narrow the compared
value using the predicate or its complement. If the operand ranges determine
the predicate, only the chosen arm contributes to the result range.
Neither rule narrows unrelated values or the eagerly evaluated candidate
expressions. Nonzero divisors
and signed overflow are separate obligations. A signed or unsigned divisor interval
excluding zero propagates quotient bounds from its four endpoint combinations.
Remainder bounds follow the dividend sign. For each sign, the analysis
considers up to 16 consecutive quotient magnitudes. For each quotient it
restricts the divisor to the values that could produce it and bounds the
remainder using both the dividend and divisor. For example, dividends
in [17, 18] and divisors in [7, 8] always give quotient 2 and remainder
in [1, 4]. Subtracting one proves a valid index into four elements.
For wider quotient ranges, the maximum remainder magnitude is bounded by
the dividend magnitude and one less than the largest divisor magnitude.
Results outside the destination type lose their
range fact. Division by zero and signed minimum divided by minus one retain
their own obligations.

For two references to the same finite binary64 SSA value, subtraction yields
zero. Self-division yields one only if the value set excludes both signed
zeros. Two independent values with equal ranges do not qualify. These facts
do not remove the obligation on a preceding comparison or arithmetic step.

Run `check_signed_ranges.py` and `check_finite_guards.py` from this directory
with the patched executable path as argument. Both compare compiler
obligations with verifier output and exercise retained runtime traps.

A successful checked binary64 operation establishes finite operands and a
finite result for subsequent instructions. Successful division also excludes
both signed zeros from the divisor. The original check remains independent.
Underflow can still produce a zero quotient, and later operations must prove
their own result fits even when both operands are finite.

On one block visit, repeating a checked binary64 operation on the same SSA
inputs can cite the first successful check. Addition and multiplication
also allow reversed operands. Reversing subtraction preserves finiteness
under round-to-nearest, but the result and signed zero are evaluated in
source order. Division always requires the original operand order. The
proof table is local to the block and never crosses a branch or loop edge.

A nonnegative integer AND mask bounds the result. Existing interval arithmetic
can propagate that bound through addition, subtraction and multiplication when
the result fits. An index passes only when the entire interval fits the exact
sequence length. Capacity alone cannot establish a lower bound on length.
The fixture checks the same masked index plus one against lengths nine and eight.

## Linux and FreeBSD installation

From a full compiler checkout with sibling mncs-language-stage0, mncs-stdlib
and mncs-test repositories, run the following commands. The builder reads
pinned Git trees and patches a temporary source directory. It does not
modify the checkouts. Override the paths with MNCS_BOOTSTRAP_ROOT,
MNCS_STDLIB_ROOT and MNCS_TEST_ROOT.

```sh
bootstrap/gen10/build-unix.sh x86_64-unknown-linux-musl /tmp/gen10.tgz
sha256sum /tmp/gen10.tgz
```

Use Rust 1.99.1 with the selected target installed. Omit the arguments for
the host target. The Linux musl targets use rust-lld and support x86_64
and aarch64. For x86_64-unknown-freebsd, build on FreeBSD or configure
CARGO_TARGET_X86_64_UNKNOWN_FREEBSD_LINKER with a matching FreeBSD sysroot.
The optimized dev profile keeps the build bounded on small build hosts.

Transfer the archive to the matching machine, verify its hash against the
build output and extract it into a clean directory. From there run
`sh install-unix.sh /usr/local` as administrator, or
`sh install-unix.sh "$HOME/.local"` for a user whose ~/.local/bin is on
PATH. Keep the prefix's bin directory on PATH. The installer runs the
included MNCS test with both libraries and checks the compiler's static
proof records before changing the active version. The Unix package includes
the [MNCS proof checker](proof_gate.mncs). It needs the system timeout
utility for the 60-second obligations command and no Python interpreter.
The archive includes paged and incremental process observations in its
private Stdlib. The installation probe type-checks both interfaces without
launching a child. Live provider qualification below requires Linux and a
user systemd session.
It preserves the previous managed directory alongside the new installation
and refuses to replace an unrelated command.

A command named `mncs-gen10` can point to a different Language build.
Check the proof records before selecting a CLI. If the command is
unmanaged, keep it intact and install the authenticated package under
a fresh prefix. From the unpacked archive:

```sh
prefix=$(mktemp -d "$HOME/.mncs-gen10.XXXXXXXX")
sh install-unix.sh "$prefix"
cat "$prefix/lib/mncs-gen10/static-proofs.log"
```

To repeat the check from the authenticated archive, use an empty private
directory and the same immutable executable for both grants and execution.
The JSON input is the CLI's own 0.2 report (up to 16 KiB with unescaped
keys and values). The checker returns the ordered 15-record summary with
the measured binary digest. A failed invocation has no valid receipt.

```sh
work=$(mktemp -d)
cli="$prefix/lib/mncs-gen10/bin/mncs-gen10"
timeout -s KILL 60 "$cli" obligations static_proofs.mncs >"$work/report" &&
  "$cli" run-app proof_gate.json --no-cache --step-budget 128000000 \
    --library "$prefix/lib/mncs-gen10/mncs-stdlib/library" \
    --grant-fs fs_root="$work" --grant-sha256 binary="$cli" </dev/null
```

The staged executable hosts the checker, so the installation probe depends
on authenticating the archive independently. For a separate implementation
of the check use the source checkout's Python reference below. See the
[private installation and refusal tests](../../evidence/convergence/pure/bootstrap/README.md).

From the compiler checkout, use the absolute executable for each check.
This leaves the current shell and other consumers on their existing PATH.

```sh
for suite in static_proofs finite_guards finite_recurrences bit_ranges \
    branch_ranges counted_ranges guarded_ranges signed_ranges region_ranges \
    loop_bounds proof_joins
do
    python3 -B "bootstrap/gen10/check_$suite.py" "$prefix/bin/mncs-gen10" || exit 1
done
```

For interactive tests, use `mncs-gen10 test SOURCE --library
PREFIX/lib/mncs-gen10/mncs-test/native --library
PREFIX/lib/mncs-gen10/mncs-stdlib/library --format json` with the actual
source and prefix. The Fabric worker sets the library environment for jobs.

## Rolling Gen-10 releases

The Windows installer and Fabric rollout still require Python 3 for their
independent static-proof gates. The expected 15 records include
five UNKNOWN results where the compiler must decline to claim a proof.

On the Fedora controller, run `sh install-rollout.sh` after installing the
Fabric client in its user venv. This enables a systemd user path watcher.
Re-run the installer to update the runner and fixtures. It never pulls a
moving branch or executes commands from the release manifest.

1. Authenticate the release for each platform and store its binary under
   `~/.local/share/mncs-gen10/releases/<lowercase-sha256>`.
2. Provision executable, operator-owned hooks at
   `~/.config/mncs-gen10/hooks/<worker-id>`. Each receives
   `activate DIGEST` or `rollback DIGEST`. Use authenticated transport with
   pinned host keys and a dedicated SSH config if the service namespace
   cannot read global SSH includes. Keep credentials outside the repository.
   For Unix, stream the binary to `sh swap-unix.sh activate DIGEST CLI`
   on the remote host. Use the real managed executable path, not a symlink.
   For Windows, stage the digest-named file in the worker's
   `mncs-fabric-worker/native` directory and invoke `swap-windows.ps1 activate DIGEST`.
   Both helpers support rollback with the same arguments. Activation must
   print only `activated` or `unchanged`. Where unattended promotion is
   unavailable, have an administrator install first and verify the digest
   before returning `unchanged`.
3. Have the release pipeline publish an approved JSON array in canary-first
   order. Each entry has exactly two fields, `worker` (Fabric ID) and
   `sha256` (64 lowercase hex digits). Publish by atomic rename.

```sh
config="$HOME/.config/mncs-gen10"
install -m600 release.json "$config/.next" && mv "$config/.next" "$config/approved.json"
journalctl --user -fu gen10-rollout.service
```

The service checks availability, activates one worker at a time and runs
the fixture through Fabric using the job PATH. It checks the receipt,
binary digest and proof records against the canary. A failed verification
rolls back a newly activated worker and stops the run. Earlier successes
remain active. Inspect uncertain transport failures before retrying with
`systemctl --user start gen10-rollout.service`. Evidence is under
`~/.local/state/mncs-fabric/gen10-rollouts`. For an audit, invoke
`rollout.py release.json` with the Fabric venv interpreter and omit hooks.

### Counted integer loops

For additive or subtractive loops, the checker validates the
initial counter against a constant or an exact sequence length, the positive
counter test, the decrement, all incoming edges and the exhaustion argument.
It computes separate intervals for the state before each update and after
the last update. Both endpoints must fit the declared type. The step can be
a range, including a masked input. A function with more than 16 loop regions
or reused value names retains the general range analysis.

A counter decrement needs a subtraction of one guarded by a positive counter
test. The checker removes the successful edge and checks reachability from
entry and the header. The generated operation name alone carries no proof.
Runtime traps remain enabled. The counted regression suite checks both u8
boundaries, altered control flow, sequence traversal and fixed attempt counts.

### Floating-point comparison guards

A successful binary64 comparison has checked both inputs for finiteness.
Within the same block, a selection using that comparison can narrow either
compared operand on its selected arm. Strict inequalities advance to the next
representable value, including around signed zero. A positive subnormal can
still overflow a reciprocal. The comparison's own obligation stays open for
opaque inputs, as do unsafe eagerly evaluated expressions. The checker clears
local comparison facts on conflicting definitions or after 64 live guards.

Two binary64 selections controlled by the same Boolean in one block visit
can only choose the two matching pairs of arms. When ordinary intervals
cannot prove an arithmetic result finite, the checker tests both pairs
separately and joins their results. Both arms of each selection need finite
input ranges. Independent conditions retain their ordinary interval checks.
The checker remembers at most 64 selections and discards them on block
transitions. Eager argument checks remain in force.

For multi-block loops, the declared body must match the reachable region.
The header is the only entry and every continuing path goes through the
declared backedge. Early returns can use the pre-update interval. Only the
header's exhaustion branch receives the final state. Each phase shares one
range analysis across its blocks. A missing block, extra member or alternate
path to exhaustion disables this refinement. When both arms of an if
terminate, the frontend discards the unused join before recording the region.

### Conditional branch proofs

A comparison in the branching block refines both operands independently on
the true and false edges. Integer arithmetic uses the resulting intervals
only in successor blocks. A successful floating-point comparison establishes
finite inputs on both edges while retaining the comparison's own trap.
Block arguments transfer simultaneously, and a join takes the union of all
incoming possibilities. An unguarded predecessor cancels a path-only fact.

Integer refinements are sparse and require unique value names. The analysis
drops edge refinements above 256 values and falls back to the baseline
ranges if the worklist exceeds 16 visits per block on average. Floating-point
edges use the existing bounded fixed-point iteration. No partial traversal
can supply evidence.

### Counted floating-point loops

For a verified countdown with a known initial range, Gen-10 replays the
binary64 update with rounding at each step. Early returns use the union of
active states. Only counter exhaustion receives the final range. Replay
skips bodies with more than 16 bounded loops and shares 65,536 work units
across a body. An opaque update, possible overflow or insufficient budget
discards that replay. Ordinary dataflow and runtime checks still apply.

A comparison computed in the loop preheader can guard a binary64
`select` in the validated update block. Each replay starts with the
original comparison facts and charges their size against the work budget.
It cannot inherit a comparison made during a previous iteration.
[Regression cases](float_select.mncs) cover moving the comparison out of
the loop, signed zero, a product rounded to zero, empty traversals and
overflow in an eagerly evaluated arm.

When one countdown exits directly into the next preheader, the second
analysis can use the exhausted integer or binary64 range, including
arithmetic in that shared block. The compiler follows control edges
independently of metadata order. Cycles receive no chained proof.

If a growing loop prevents branch analysis from converging, Gen-10
retries once from scratch with unknown loop-carried inputs. Every edge
still participates in joins. An entry guard can bound the initial state
and an immutable integer argument can bound the stride. If the retry
also exceeds its budget, the compiler discards its provisional facts.

Exhausted values can also cross intervening branches. At a join every
incoming edge must have passed through the same exit. Propagation stops
at a loop header or an unaccounted predecessor.

For two nested countdowns, Gen-10 verifies both executable counters
and follows the outer state through the inner seed expression. The
outer update may forward the inner result or adjust it. For integer
addition and subtraction the compiler bounds the net change per outer
iteration, then checks all inner steps from the range of outer seeds.
A later subtraction cannot cancel an earlier overflow. Binary64 replay
rounds each operation and applies the adjustment after every inner loop,
even when the inner state stops changing. Both phases share the replay
budget. Independent outer updates retain their own analysis.
The inner active range applies only on its positive-counter branch.

For additive integer expressions the analysis tracks the smallest and
largest intermediate offsets as well as the final offset from the input.
It checks each phase against the destination type, using separate ranges
for the outer state and transformed inner seed. Binary64 replay evaluates
the seed afresh on each outer iteration, including every rounding step.

### Non-additive integer loops

When additive bounds are unavailable, the compiler can replay integer
updates in execution order. Products, masks, nonnegative quotients and
remainders use the existing interval rules. Integer replay has 65,536
work units per body and uses the same phase order as binary64 replay.
An unsupported or overflowing intermediate cannot supply a later operand.
A failed replay contributes no partial proof.

Integer replay also follows `select` updates. The comparison can be in
the update block or its validated loop preheader. Across other blocks,
only comparisons of uniquely defined function arguments and integer
literals qualify for reuse. Moving `x <= 2` before the loop preserves
the bound on four additions of `select(small, x, 2)`. The resulting
index can reach eight, so nine elements suffice and eight do not.

When a comparison determines the outcome, only the selected range feeds the
next iteration. Otherwise the analysis joins both possible results,
narrowing compared operands on their respective arms. Both arms still
execute and retain their own arithmetic checks. The
[selection cases](select_recurrences.mncs) include a four-state counter
whose fixed 17-step result is one. A variable-length traversal of up to
17 steps can also end at two or three, so indexing two entries still
needs a runtime check.

Repeated uses of one SSA value preserve their correlation. Subtracting
a value from itself gives zero. Division by itself gives one and remainder
gives zero only when the range excludes zero.

Checked and trapping integer addition, subtraction and multiplication up to
64 bits can use selections controlled by one Boolean within the same block.
Both matching pairs must fit the destination type before the compiler uses
their combined range for later operations. For example, adding
`select(p, 7, 0)` and `select(p, 0, 7)` always gives seven, which fits an
eight-element array. Independent conditions can produce fourteen and retain
the index check. Run `check_proof_joins.py CLI` to exercise both paths.

### Guarded sequence access

The Stage-0 obligation pass can use a comparison on a mandatory control
edge. Removing that edge must disconnect the access from entry. Only
function parameters and identical field projections of immutable parameters
are matched across blocks. The pass limits this analysis to functions
with at most 128 blocks and 512 operations.

For a bounded view, the index must be below the actual length or a minimum
clamped to that same length. A selected window offset also needs a
nonempty view, a bounded count excluding addition wrap, a checked end,
and a strict live-arm comparison on the same iteration. For replacement
in an exact sequence, the guarded index must be strictly below its size.
The runtime checks remain in place. An unguarded slice in a separate
function cannot inherit the caller's invariant.

A direct strict comparison of the selected slot with a clamped length
also works when its addition wraps. The proof checks the actual result
or an identical addition on the same block visit. A true conjunction
can supply the comparison. A disjunction cannot. The zero fallback
requires a nonempty source or a positive exact length.

A dominating equality to a constant establishes a lower bound on the
actual length of an immutable sequence. This includes the continuing
edge after an early return for a mismatched length. The full index
interval must be nonnegative and strictly below that length. Comparing
a different field or bypassing the guard leaves the runtime check in place.

Run check_guarded_sequences.py with the built CLI. The fixture covers
eight proofs, 34 controls, six exact returns and two failing reads.

### Guarded suffix lengths in Web

The [selected suffix proof](selected-suffix.patch) checks both possible
minuends of an unsigned subtraction independently. In Web's
`build_chunk`, returning when `start >= limit || start >= buf.len`
makes `select(limit <= buf.len, limit, buf.len) - start` safe. Repeated
length reads are equivalent for the same immutable argument or field.
Equal view capacities alone give no such guarantee. The select must be
defined in the subtraction's block. No caller contract is assumed.

Run `python3 bootstrap/gen10/check_selected_suffix.py CLI` for 312 cases
on each of five backends. The controls include an insufficient disjunction
and a different view that can be empty. Run
`python3 bootstrap/gen10/check_web_bounds.py CLI WEB` with Web at
`922b4bb4aa173c64e451314431895b5b4f240094` for the original parser,
including the guarded copy. The subtraction and copy also passed at
Web `7133c79` on Linux. This covers the bootstrap verifier and leaves the
WEB-P-009 lifecycle and runtime check elimination open.

For a copy count returned by a single-block, non-generic helper of up
to 32 operations, the verifier follows nested unsigned minima. In Web,
`clamp_take` limits the count to both 256 and a checked difference
between a length capped by the source and the copy start. This proves
both windows. The proof records the helper identity, block and operations.
The subtraction retains its own independent obligation. Web's
`stage_append` still lacks a local destination bound.

Run `python3 bootstrap/gen10/check_clamped_copy.py CLI` for 80 cases per
backend and a changed-helper control. The cases include a wrong select
arm, inconsistent constants, wrapping subtraction, shifted source,
insufficient destination and another view with the same capacity.

### Guarded copy windows and empty views

Web's `emit_span` limits a copy by both remaining source length and
destination space. The verifier follows up to 32 local operands of nested
unsigned minima. A wrapping difference supplies a window only when a
dominating comparison rules out underflow on the same stable operands.
Each window needs its own evidence. In Index's `slice_raw_line`, a
successful copy into an exact array also establishes that its count
fits a prefix view of the result. This later proof retains the copy
as a dependency even when the copy itself still needs a runtime check.

Run `python3 bootstrap/gen10/check_guarded_copy.py CLI` for seven guard
mutations and 984 cases per backend. These include empty views with
empty input storage. The Cranelift JIT now passes an installed empty
arena to the result decoder. An absent arena, an attempted nonempty
read from zero bytes and a length above capacity still fail.

The Web bounds command above checks the encoder. To replay Index at
`a2c1d433f8912b00b611e2de324482f91f506b20` with Stdlib
`6006ca2dd34b58bb40a0d4ee2b78bc23cc71addc`, set `CLI`, `INDEX` and
`STDLIB` to absolute paths. Stage the three unchanged sources under
their module names. All three obligations for `slice_raw_line` must pass.

```bash
lib=$(mktemp -d)
mkdir -p "$lib/mncs/index/native"
cp "$INDEX/src/extract.mncs" "$lib/mncs/index/"
cp "$INDEX/src/native/"{encoding,declarations}.mncs "$lib/mncs/index/native/"
MNCS_LIBRARY_PATH="$lib:$STDLIB/library" "$CLI" obligations \
  "$lib/mncs/index/native/declarations.mncs" > "$lib/report.json"
python3 - "$lib/report.json" <<'PYTHON'
import json, sys
rows = [r for r in json.load(open(sys.argv[1]))["obligations"]
        if ":mncs.index.native.declarations.v1::slice_raw_line::" in r["subject"]]
assert sorted(r["identity"].split(":")[4] for r in rows) == [
    "integer-overflow", "sequence-copy-bounds", "view-range-valid"]
assert all(r["status"] == "PASS" and not r.get("fallback") for r in rows)
PYTHON
```

### Stdlib byte writer capacity

The verifier follows a non-generic helper with one record argument,
at most 16 blocks and 64 operations. Every returning path must yield
zero or a checked unsigned literal ceiling minus the same field of that
argument. A positive result establishes a strict cursor bound. A count
no larger than the result establishes space for a copy when the cursor
is independently in bounds or the comparison forces positive space.
Zero alone cannot validate a cursor beyond the destination.

For `mncs.std.byte_writer.v1`, the helper is `remaining`. Both append
operations check their source spans separately. In `put`, the completed
replacement bounds a repeated read of the immutable cursor for the
increment. A write to a different index cannot establish that bound.

Run `python3 bootstrap/gen10/check_writer_capacity.py CLI STDLIB` with
Stdlib at `f04c01fb8b7729b1fd00b4419b462c411f2c4413` or
`6006ca2dd34b58bb40a0d4ee2b78bc23cc71addc`. The check selects the 19
obligations owned by the writer, compares verifier decisions and exercises
nine mutations in isolated sources. The execution corpus calls the real
writer through [three entry points](writer_capacity.mncs), including
exact fills, invalid cursors, empty spans and decimal conversion of the
largest unsigned 64-bit input. Imported modules retain separate obligations.

### Guards in converted applications

For a division or remainder, the verifier searches for paths that reach
the operation with a zero divisor. For signed operands it also checks the
minimum value paired with minus one. It evaluates comparisons and Boolean
expressions under each exceptional input separately. A zero factor makes
an unsigned wrapping product zero, so a smaller unsigned value cannot
exist on that path. The proof does not assume that wrapping multiplication
preserves order.

Unsigned addition uses the equivalent overflow condition `y > MAX - x`.
An unsigned product can use a bound such as `w <= budget / channels / h`.
On paths where these checked divisions completed, both divisors are
positive. The bound therefore covers both `w * h` and `w * h * channels`.
The verifier tracks up to eight factors with multiplicity, expanding only
checked or trapping intermediate products in the same block. A guard
missing a factor leaves the corresponding final product checked.

Products can also match repeated reads of the same field on one immutable
argument. A precomputed factor such as a channel count must refer to the
same SSA result from a block that cannot be revisited. Two calls with
the same arguments do not establish identity. Run
`python3 bootstrap/gen10/check_media_budget.py CLI MEDIA STDLIB` with the
Media and Stdlib revisions above to test the original decoded-byte budget,
altered guards and loop behavior.

Arithmetic path searches use immutable arguments and block-local expressions.
Indeterminate conditions preserve both branches. The search skips bodies
above 128 blocks or 512 operations. An immutable sequence projected from
an argument at a literal or argument index can carry a length guard across
blocks. For slices the exclusive end may equal the guaranteed length.
For span copies the verifier checks both offsets plus the count against
the source length and exact destination size independently.

For a product with a loop-carried factor, the overflow search starts at
entry and at every block that binds a fresh factor, including the result
of a division or call inside the loop. A check before the
loop cannot justify later iterations. For unsigned subtraction from an
immutable parameter, the verifier follows both arms of a selection and
checked differences for up to 16 work items. Each difference needs its
own ordering proof at the subtraction site. A strict guard on an index
also bounds its same-block checked successor by the guard limit. A
missing premise keeps the runtime check.

For unsigned interval subdivision, a dominating `lo <= hi` proves that
`lo + (hi - lo) / d` fits for a positive literal divisor. Adding one more
requires both `lo < hi` and `d >= 2`. The calculation must use the same
lower endpoint and checked operations in one block. This arithmetic
proof establishes no relationship to a particular sequence length.

The same ordering proof applies to repeated projections of a field from
one immutable function argument. A field of a different argument or a
loop-carried record needs its own proof. A lower bound on
`min(limit, line.len)` also bounds the actual length. Only a controlling
branch establishes the premise. Eager Boolean operands can still trap.

Large exact array coercions use the two adjacent unsigned constants
emitted for the range from zero to the declared length. Their proof
checks the source shape and destination capacity without expanding the
512-operation graph analysis. Run `check_view_spans.py CLI` for explicit
and repeated literals through 1024 elements and an overlong dynamic end.

Run `python3 bootstrap/gen10/check_guard_audit.py CLI` to compare obligation
and verification results and exercise the runtime guards, including
off-by-one lengths, mismatched inputs and repeated factors.

### Successful sequence accesses

Within one basic block, a successful runtime-checked projection or
functional update proves that the same SSA index fits the same immutable
sequence. The proof also applies to another exact-length sequence if its
length covers the first sequence's capacity. A larger capacity on another
view does not establish its actual length. Each proof names the earlier
operation in its dependencies.

For unsigned 64-bit indices in the same block, a successful access at
`i + k` or `i | k` covers `i`. An access at `i` covers `i - k`, `i & k`,
`i / k` and `i % k`. A remainder also fits below its nonzero divisor.
These relations compose through earlier SSA operations. Each proof names
the arithmetic path and the earlier access. Addition, subtraction, division
and remainder must be checked or trapping. Overflow and zero-divisor
checks remain in force. Bitwise AND and OR also admit wrapping intent.
Across blocks, any successful access establishes that index zero fits.
An access at a literal slot also covers an index whose current range
is nonnegative and ends at or below that slot.

A successful checked read or functional update also bounds its actual
unsigned 64-bit index below the sequence capacity for subsequent checked
addition, subtraction and multiplication in the same block. Each used
access is an explicit proof dependency. For example, after reading
`offsets[cell]` from 257 entries, `cell + 1` cannot overflow, but it
can equal 257. The following access still needs a bounds check. This
local proof examines at most 512 preceding operations in functions with
at most 128 blocks and requires unique value names.

For a derived offset, the compiler follows the current operands back
through unsigned 64-bit operations in the same block. It then reapplies
range arithmetic with the bounds from successful reads and replacements.
For example, after reading `a[i]` with capacity eight, `31 - (i * 4 + 3)`
is safe. Replacing 31 with 30 leaves a possible underflow at index seven.
A read can narrow an earlier computed value for subsequent uses, while
the earlier computation retains its original overflow obligation.
Wrapping arithmetic breaks the chain. Bitwise AND, OR and XOR can
propagate intervals because their bitwise semantics are exact.

The same derived range can prove an exact array read or functional
update. After reading `a[i]` with capacity eight, `b[i * 4 + 3]` fits
an array of length 32. A length of 31 or a view with capacity 32 still
requires a check. Grid offsets can use several earlier reads. Each proof
records the checked accesses and the arithmetic that narrowed the offset.

A successful read at a variable slot also supplies a minimum length for
that same view within the block. For example, if `b[7 + (j & 3)]` succeeds,
then `b` contains at least eight elements. A successful read of `a[i]`
with capacity four now justifies `b[i * 2 + 1]`. Both reads are proof
dependencies. A weaker later read does not discard the stronger minimum,
and an unrelated view of the same capacity gains no length guarantee.

A checked unsigned product also orders accesses in the same block.
If `a[i * stride]` succeeds and the stride interval excludes zero, then
`a[i]` is in bounds. The same rule works with the factors reversed and
after a successful replacement. The proof records the multiplication
and the earlier access. The first access and arithmetic overflow still
need their own checks. A zero stride or a wrapping product can turn a
large index into a small slot, so neither supplies this ordering.

For arithmetic across blocks, the compiler follows predecessors back to
a successful check on each path. At a block parameter it follows the
argument supplied by each incoming edge. This tracks the seed and each
update of a loop-carried index separately. A check of the previous
index cannot bound an unchecked replacement. A newly computed value
stops the search unless it projects the same immutable parameter field.
The proof
uses the largest capacity among the incoming checks. For example, after
checking an index against either four or eight slots, subtracting it from
seven is safe, but subtracting it from three still requires a runtime
check. A path reaching entry without a check defeats the refinement,
including the zero-trip path around a loop. A forwarded value can retain
its seed bound through repeated iterations. The search visits each
(block, value) pair once, with a limit of 512 pairs per operand in
functions of at most 512 operations and 128 blocks.

For cross-block identity comparisons, the index and destination must be immutable function inputs
or direct field projections of those inputs. The compiler searches from
entry, stopping each path at a sufficient checked access. It accepts the
proof only if no path can reach the use without such a check. At a join
both branches can supply separate premises. A check on just one arm or
inside a possibly empty loop cannot justify an access after it. The search
tests for arrival before scanning the use block, so an access cannot
justify itself through a backedge.

Run `check_access_success.py` with the built CLI to compare the verifier
and obligation records and exercise the first-access and later-access traps.

### Unsigned subtraction after comparisons

For checked or trapping unsigned x - y, the compiler tracks whether x >= y
holds on every path to the operation. A true conjunction or a false
disjunction can establish the order. Rebinding either operand clears it.
Signed differences still require range evidence because an ordered pair
can overflow the signed result. The branch suite checks both directions,
all six predicates, four widths, joins and a stale loop guard.

### View construction and narrowing

For a slice [start..end], the Stage-0 obligation pass checks endpoint
order, end against actual source length, and span against result capacity.
An exact array provides its length. A bounded view provides only a ceiling.
A matching actual length, a mandatory comparison, or the minimum of the
live length and a u64 limit can prove a view endpoint. For example,
`select(a.len < 3, a.len, 3)` proves both the source and destination
bounds of a prefix with capacity three. The comparison and both selected
arms must agree within the same block visit. A different sequence or a
larger limit can leave the obligation UNKNOWN. A symbolic capacity must come
from the same source Nat. A subsequent narrowing has its own obligation
and can use the span of a successful same-block construction.

For an endpoint computed by wrapping addition of invariant inputs, both
guards must constrain the same computed result. A nonempty guard on the
matching view also proves index zero and length minus one, including a
prefix ending before the final byte. Neither rule removes runtime checks.

Run check_view_spans.py with the built CLI. The suite checks both obligations
when a three-element slice is widened in length to four without changing
its destination capacity. Construction still passes, narrowing stays
UNKNOWN, and execution traps. The unguarded array prefix also stays UNKNOWN
when the endpoint comes from an unrestricted parameter.

## Doctor provider import regression

Run this optional family test from the compiler checkout with Doctor,
Commons and Test as siblings. Doctor must expose its provider at
`mncs/doctor/projection/provider.mncs` under its library root.

```sh
mncs-gen10 test bootstrap/gen10/doctor_imports.mncs \
  --library ../mncs-test/native --library ../mncs-doctor/mncs \
  --library ../MNCS-Commons/src/mncs_commons/mesh --format json
```

All three tests must pass without fallback. They call the provider through
its public module and exercise the nested aliases for health, provenance
and repair. This covers the compiler side of MNCS-COMPILER-3ED14D656459.
Forge artifact publication and the retained C ABI require separate checks.

## Native backend input isolation

From a fresh Language checkout at `f06513c35583ab74258b360ca4a903d9b487f14f`
with the compiler alongside it, run the same patch sequence as the Unix build.

```bash
bash ../compiler/bootstrap/gen10/apply-unix.sh
cargo test --locked -p mncs-codegen --lib concurrent_call_files_are_private_and_scoped
cargo test --locked --no-fail-fast -p mncs-cli --test abi_boundary \
  --test host_generic_entrypoints --test pressure_record_field_identity -- --test-threads=4
```

The native C11, LLVM IR and Cranelift object runners pass composite arguments
through a per-invocation file. Creation is exclusive, with owner-only permissions
on Unix. A write error prevents child launch. The runner removes the file on
normal return and error unwinding. An abrupt process kill can leave a file
behind. A later invocation skips occupied names and fails after 128 collisions.
Scalar invocations clear inherited `MNCS_CALL_FILE` before launching the driver.

The three suites include the Forge reports for mask-only exports, repeated
generic instantiations and nested record field identity. A successful replay
establishes behavior on the tested toolchain. It does not identify the cause
of an earlier intermittent failure.

### Concurrent cold builds

Run `bash ../compiler/bootstrap/gen10/check-cold-cache.sh` from the patched
Language checkout on Linux with Cargo, jq and Clang. It starts eight copies
of the repeated host generic test against one empty temporary cache.

The executable marker protects readers only after publication. On a miss,
the C11, LLVM IR and Cranelift object builders now lock the cache entry
before writing any source or object, then check the marker again. The
lock file stays in the cache so concurrent openers always lock the same
object. The lock is released before executing the program. Use a fresh
temporary root when testing alongside older compilers that ignore the lock.

## Finite values in the Gen-10 call schema

For `mncs call`, the argument file is a JSON array of `HostExecutionValue`
requests. The `mncs.application-call/1` success envelope contains an array
of resolved `ExecutionValue` observations under `call.returned`. These
representations are directional, including inside records and sequences.

For example, `mncs.doc.region::empty` accepts this argument file.

```json
[{"finite":{"type":"RegionStatus","variant":"Valid"}}]
```

The returned `RegionDecision` record has a `record.fields` array of
`[name, value]` pairs. The value of its `status` field is

```json
{"finite":{
  "discriminant":2,
  "type_identity":"mncs:0.2:finite-type:mncs.doc.region::RegionStatus",
  "variant_identity":"mncs:0.2:finite-variant:mncs.doc.region::RegionStatus::Valid"
}}
```

| Request field under `finite` | Source when forwarding a trusted result |
| --- | --- |
| `type` | Copy `type_identity` in full. A declared type name also works. Omission uses the expected type. |
| `variant` | Copy `variant_identity` in full. A declared variant name also works. |
| `payload` | Convert the returned list of field pairs to a name-keyed object of host requests. Reject duplicate names before building the object. Omit it for a variant with no fields. |

Keep the identities intact across modules. The receiving callable validates
them and resolves the discriminant itself. Forwarding the returned object
unchanged fails with `invalid_request` and `bad_typed_arguments` because it
lacks `variant`. Check the response status before reading `call.returned`.

For a payload-bearing `Verdict.Accept`, the output field pair
`["score",{"integer":{"type":{"bits":32,"signed":true},"value":7}}]`
becomes `"payload":{"score":{"integer":{"value":7}}}` on input. Apply the
same directional conversion recursively. The declared parameter supplies
the integer width and signedness.

Run the contract check from the compiler checkout against sibling Doc and
pinned Language sources.

```bash
python3 bootstrap/gen10/check_finite_wire.py mncs-gen10 \
  ../mncs-doc/native/mncs/doc/region.mncs \
  ../mncs-language-stage0/examples/source/profile06-payload-sums.mncs
```

### Checked Store decoder

Run `python3 check_decoder.py /absolute/path/to/mncs` for Store P1-021.
The Profile 0.19 fixture uses ordinary checked operations in the four-byte
namespace decoder. The maximum sum fits exactly in u32. Adding one must
retain a possible overflow. A doubled byte plus one indexes 512 slots safely
and can exceed a 511-slot table. The gate compares both proof surfaces and
executes both boundaries. This covers the bootstrap call backend only.

Run `python3 check_decoder_backends.py /absolute/path/to/mncs` for the
cross-backend P1-B01 regression. Each of research bytecode, C11, LLVM IR,
Cranelift and portable WASM must return 263 exact typed results and reject
the two invalid inputs. The sample covers every high byte with the low 24
bits set, the original Store canary values, and adjacent successful and
failing additions and table lookups. This does not exhaust all u32 inputs.

### Bitwise integer intervals

Run `python3 check_bit_ranges.py /absolute/path/to/mncs` to check the
proof records, verifier and runtime together. For signed and unsigned AND, OR and XOR,
the solver tracks which operand prefixes still match each interval endpoint.
It chooses the lowest and highest feasible output one bit at a time, accounting
for signed ordering. This gives exact extrema for independent intervals.
Repeated uses of one SSA value also permit exact cancellation under XOR.
Distinct operands with identical ranges cannot use this identity.
The model test `bitwise_intervals_match_signed_and_unsigned_four_bit_pairs`
compares both extrema against every concrete pair in all subintervals of
[-8, 15]. For example, masking an integer in [8, 15] with 11 gives
[8, 11]. Subtracting 8 then proves an index into four elements. Three
elements still require a bounds check.

A completed binary64 comparison establishes finiteness for both inputs
on its normal successor, independent of the boolean result. Successful
negation, sine and cosine establish finite input and output. These facts
preserve narrower known intervals. They imply neither a nonzero divisor
nor an overflow bound. The first operation keeps its own obligation.

After checked binary arithmetic succeeds, downstream operations can reuse
the result interval computed from the now-finite operands. For example,
`x * 0.5` retains its check for an unknown input. Doubling its result is
safe, while tripling it can still overflow. A successful `x - x` gives
zero and a successful `x / x` gives one. A checked square is nonnegative
but can round to zero even for nonzero inputs. Its reciprocal therefore
still needs a check. These rules require the same SSA operand on both
sides for the correlated cases.

A successful scale also limits the magnitude of its input. For example,
after `x * 4.0` succeeds, `x * 2.0` is finite. For products the compiler
uses the smallest possible factor magnitude. For division it uses the
largest divisor magnitude. Squaring and doubling use the same input on
both sides. A bounded search over nonnegative binary64 bit patterns finds
the last finite result using the actual rounded operation. This leaves
the original overflow check in place. A possible zero multiplier gives
no tighter input bound. The argument reader uses round-trip JSON number
parsing so the decimal for half the largest finite binary64 stays distinct
from the next larger number, whose double overflows.

A [checked unsigned operation](checked-index.patch) can prove a later
array access in the same block. For example, a successful `u64` product
`x * 2305843009213693952` implies `x <= 7`. The access `a[x]` then fits
an eight-element array. Addition uses the remaining headroom and
`limit - x` establishes `x <= limit`. The proof records the earlier
operation and any intervening inequalities. It requires an exact array
length and preserves the original arithmetic trap. Run the ten proof cases and twenty boundary calls from the compiler root
on Linux with a user systemd session.

```sh
cli=$(command -v mncs-gen10)
"$cli" run-app bootstrap/gen10/index/app.json --no-cache --library ../mncs-stdlib/library \
  --step-budget 128000000 --grant-process "compiler=$cli" -- "$cli" </dev/null
```

[Derived offsets](checked-offsets.patch) retain these bounds through later
expressions in the same block. After `3 - x` succeeds, `x * 2 + 1` lies
in 1 through 7 and fits an eight-element array. The proof records the contributing operations as dependencies. Wrapping arithmetic,
later checks and checks on sibling branches cannot establish this bound.
A successful access can also constrain the source of a computed index.
For an eight-element array, completing `a[x * 2 + 1]` establishes
`x <= 3` for a later `a[x + 4]`. Completing `a[x / 2]` allows `x == 15`,
so `a[(x + 1) / 2]` still needs its bounds check. The reverse pass
follows up to 32 local checked u64 operations in prefixes of at most
512 operations. It requires a singleton operand for addition and
subtraction, a positive singleton factor for multiplication, or a
positive singleton divisor. The original access keeps its check.
Run `python3 check_checked_offsets.py /path/to/mncs` to check 68
obligations and 399 cases per backend across five backends.

A [successful division](surviving-divisor.patch) can also establish a
lower bound on the divisor magnitude. After `4.0 / x` succeeds, `2.0 / x`
is finite, while `8.0 / x` still needs a check. The compiler searches for
the smallest positive binary64 divisor that yields a finite quotient for
the least possible numerator magnitude. It intersects the two sign ranges
separately. A possible zero numerator supplies no extra magnitude bound.
The first division keeps its check. A path bypassing that division cannot
inherit its refinement. The regression exercises both signed zeros and
the adjacent values at the smallest normal divisor for numerator four.

When only some endpoint calculations overflow, the normal successor
retains the finite portion of the result range. For example, if `v >= 1.0`,
`v * 2.0` still needs an overflow check, but every successful product lies
in `[2.0, MAX]`. Its reciprocal is safe. A merely positive lower bound can
admit subnormals, so that reciprocal keeps its check. The interval analysis
separates divisor signs before using endpoint bounds. This refinement
changes proof evidence only and never saturates runtime arithmetic.

The finite guard gate checks both signed zeros and the nearest nonzero
binary64 values. A successful comparison excluding zero splits the value
range by sign. This permits self-division while keeping ordinary reciprocal
overflow and underflow to zero visible. A product of the same finite SSA
operand uses the extrema of its square, including zero for intervals that
cross it. The proof still requires finite endpoint products.

A successful comparison of a finite SSA value with itself fixes the
predicate outcome. For different operands, a selection can discard an
arm only if no pair of values in their ranges satisfies that outcome.
For example, a lower bound of 1 rules out a value below 1 but still
allows equality. The comparison and both eager arm expressions keep
their own obligations. The discarded-arm regression checks that division
by negative zero still traps before selection.

### Commons selection evidence

Run `python3 bootstrap/gen10/check_llvm_selections.py MNCS LIFECYCLE`
with the patched CLI and the Commons pressure lifecycle source pinned in
the backend workflow. The gate needs llvm-as and llvm-dis on PATH. It
recompiles the module, binds selected SSA to the LLVM artifact, and checks
the ordered loads, predicate, select and store in each requested block of
the assembled and disassembled IR. It rejects an inverted predicate,
exchanged candidates and an equivalent branch/phi replacement.

The result concerns only the contiguous scalar selection sequences in
this LLVM emitter and fixture. It does not establish absence of branches
elsewhere, native instruction selection, or constant-time execution.
Source obligations stay UNKNOWN. A changed emitter layout needs review.

### Web and Commons conditional moves

Run `python3 bootstrap/gen10/check_web_selections.py MNCS WEB LIFECYCLE`
with the Web checkout and Commons lifecycle source pinned in the backend
workflow. This also requires Clang and llvm-objdump. Pass an optional final
argument naming a new directory to retain the original objects. CI publishes
the JSON report and objects as `x86-selection-evidence`. From the extracted
artifact run `python3 /path/to/check_selection_objects.py selections.json selection-objects`
with llvm-readobj and llvm-objdump to recheck the hashes, symbols, widths,
addresses and opcode file offsets. This checks the saved objects against
the report. Reproducing the source mapping requires the full replay.

The replay binds 52 distinct Web and three Commons requests to scalar LLVM
selections. Seven imported sites occur again in the message object, giving
62 instruction checks across nine objects. The replay starts from SSA
and compiles each module for x86_64-unknown-linux-gnu at -O0. For each
site it inverts only the named LLVM predicate and recompiles. The entire
ELF object must differ by one opcode byte (0F 44 versus 0F 45). Disassembly
must show one distinct conditional move changing polarity in the expected
symbol with unchanged operands, width and address.

`conditionalMoveReplay` describes this specific object comparison.
The general machine-code promise, source obligations and constant-time
properties remain UNKNOWN. Other targets, optimizations and compiler
versions need their own evidence.

### Integer literals at arithmetic boundaries

The pinned frontend already accepts left and right integer literals in
wrapping arithmetic. Gen-10 now checks the literal against its inferred
integer or byte type before applying the operator. For example, adding
one to the largest `u64` with `+%` wraps to zero. Writing 2^64 as a
single `u64` literal is an elaboration error (MNE118) at that literal.
Executable-body validation also rejects out-of-range scalar constant
payloads in semantic JSON (MNB013). Comparisons keep their existing
operand typing rules.

Run the Store P1-011 arithmetic cases and the original WEB-P-005 source:

```bash
python3 bootstrap/gen10/check_literal_ranges.py mncs ../mncs-web/repro/literal-left-coercion.mncs
```

### Index proofs for aggregate loop state

A verified countdown bounds its remaining count inside the loop body
even when the carried state is a sequence or record. Gen-10 checks the
actual control edges, initial count, positive guard and unit decrement
before propagating that fact. It leaves the final header and exit alone.
For a 32-trip traversal, the resulting index interval is 0 through 31.
The two output positions `2*i` and `2*i+1` fit a 64-element sequence.
Wrapping expressions keep a narrow interval only when justified.

`python3 bootstrap/gen10/check_aggregate_indices.py mncs` checks the
interleaved output, altered guards and decrements, a short destination
and unsigned subtraction at zero. The last two retain runtime failures.
The Environment pressure regression checks all nine indexed reads and
updates across three imported Stdlib formatting functions.

### Checked additions to record fields

For a carried record, the compiler can bound an unsigned 64-bit field
updated by direct checked addition on the verified backedge. The seed
and update must construct the same record layout, and the projected field
must be the one being updated. With at most N trips, the value before
the addition includes at most N - 1 prior increments. The proof checks
that the largest seed plus N maximum increments still fits. It does
not substitute that active range at the exit.

The aggregate regression tests both addition orders and four overflowing
variants. On Environment fa304fc the compiler proves all seven guarded
argument reads and the increment of the pressure plan's current count.
The remaining twelve unknowns are exact iteration costs and machine intent.

### Inspect traversal costs before execution

Build the full Unix patch set with `apply-unix.sh` or follow the Windows
workflow through `terminal.patch`. From the compiler checkout run

```bash
mncs iteration-steps ../mncs-web/src/web/router.mncs
python3 bootstrap/gen10/check_web_steps.py mncs ../mncs-web
```

For source with imports, both `iteration-steps` and `obligations` accept
repeated `--library ROOT` after the source path. Explicit roots replace
`MNCS_LIBRARY_PATH` for this invocation. Source-local resolution and
duplicate-module rejection still apply. For example:

```bash
mncs iteration-steps ../mncs-environment/src/environment/pressure_sync.mncs --library ../mncs-stdlib/library
# From the compiler root on Linux with a user systemd session
cli=$(command -v mncs-gen10)
"$cli" run-app bootstrap/gen10/imports/app.json --no-cache --library ../mncs-stdlib/library \
  --step-budget 128000000 --grant-process "compiler=$cli" -- "$cli" </dev/null
```

The validator and cost analysis use the declaring semantic identity plus
the unqualified function name. The test resolves two aliased functions
named `cost` in separate libraries and executes their caller at the
predicted 14-step budget. With Environment fa304fc and Stdlib f04c01f,
`valid` has a successful reference execution range of 43 to 18,999 steps.
The six reports from Commons coverage run 52380913429 returned true in
2,678 to 2,727 steps. The application entry `run` is covered below. These results concern source validation and say nothing
about whether Commons accepted a pressure.

For a DERIVED row, read N from the named preheader value `countValue`.
A normal traversal from its first header up to, but excluding, the exit
block costs `finalHeader + N * perTrip` local reference steps. A sequence
capacity gives an upper bound. Only an exact sequence or fixed countdown
guarantees the stated trip count. For example, Web route_match visits 16
entries and spends 339 local steps. Add the actual descendant frame costs
of fold_route and the work outside the traversal for a whole-call budget.

The command reports UNKNOWN with a null formula for unsupported shapes,
including nonlinear outer loops. An early exit or a trap invalidates the
normal exhaustion premise. Predicted local steps do not settle the general
resource obligation. The Web regression separately reconstructs child
frames from complete traces and tests the whole-call budget boundary.

### Including descendant frames

When `formula.inclusive` is present, add `finalHeader` to N times
`minPerTrip` or `maxPerTrip` for the lower or upper traversal charge.
These values already include local work, call operations and descendant
frames. `ceiling` uses the maximum trip count. `exactPerTrip` means both
charges agree. It does not fix the sequence length or the outside path.

The compiler follows direct calls by semantic identity, counts repeated
calls separately and joins alternative paths. It summarizes verified
countdowns in callees, including strictly nested regions. Branch extremes can be infeasible
together, so the upper bound can be loose. Unsupported cycles, unresolved
calls, unmodeled host operations, analysis limits or arithmetic overflow leave the
inclusive field null while a local formula may still be available.

Web token_valid spends 16 local steps and 64 in is_token_char per byte.
For a valid one-byte window over a 1,024-byte buffer, eager evaluation
still calls the helper 1,024 times. The traversal costs 81,923 steps.
The pinned entry and return path adds 27. The regression predicts 81,950
before execution and checks exhaustion at 81,949.

### Entry-to-return bounds

The separate `returningCalls` array covers successful reference calls from
function entry through return, including descendant frames. Each record
names its semantic subject. Non-null `bounds` give inclusive `minSteps`
and `maxSteps`. Equal bounds set `exact`. The top-level exhaustion scope
describes the existing `iterations` formulas only.

The compiler follows both branches of guards, including returns before
a traversal. Inside a verified countdown it tracks paths that reach the
backedge separately from paths that return from the function. An early
return can follow at most N - 1 updates. It skips the final header and
exhaustion suffix. A directly failing block cannot contribute a successful
return. A null estimate means the analysis could not bound the call.

For nested loops, each inner countdown must have a verified header and
decrement and fit entirely inside its parent region. Only exhaustion
continues at the inner exit. A return bypasses all enclosing exits.
The nested search test covers all 57 matrices of up to two Boolean rows
of length zero through two. Its predicted and measured extrema are 7 and
81 steps. Changing any guard or decrement invalidates the whole-call bound.

The reference interpreter charges `structured_read` and `structured_write`
one operation each with no child frame. The bound excludes provider time,
I/O volume and durability. At Environment fa304fc and Stdlib f04c01f the
pressure-sync entry spans 16 to 88,086,292 reference steps. This capacity
ceiling can overestimate correlated branch costs. Replaying all six sources
from Commons run 52380913429 took 23,941 steps with an explicit snapshot
grant and reproduced the published plan byte for byte. The regression
checks current, stale, missing, duplicate and malformed inputs:

```bash
python3 bootstrap/gen10/check_pressure_steps.py mncs \
  ../mncs-environment/src/environment/pressure_sync.mncs ../mncs-stdlib/library
```

These bounds make no promise of success, failure cost or tightness for
correlated conditions. Keep the execution budget and runtime traps.
`check_return_steps.py` enumerates 78 search and repeated-call inputs and
checks a separate isolated failure. The Web regression now uses the
compiler's whole-call maximum directly for the 81,950-step boundary.

### Exact reference steps on exhausted traversals

Run `python3 bootstrap/gen10/check_iteration_steps.py MNCS LIFECYCLE`
with the same CLI and Commons source as the LLVM selection gate.
The report in `evidence/gen10-native/commons-iteration-steps.json`
counts interpreter operations and terminators. It excludes wall time,
memory, backend instructions and paths that exit a traversal early.

For these single-block sequence traversals, let N be the length supplied
to the preheader. The checker follows the unsigned positive guard and
checked decrement by one. A normally exhausted traversal visits the
header N + 1 times and the body N times. The exact local charge is
`finalHeader + N * perTrip`. This includes the call operation itself.
Add the steps of its child frames and descendants once to obtain the
inclusive traversal cost. The report separates preheader and other
outside steps from the traversal, including calls made outside the loop.

The checker reconstructs descendant charges from canonical block sizes
and complete frame paths. It requires agreement with observed steps,
then replays at that budget and one step below. Nested calls and paths
outside the loop depend on input values. For example, the two-transition
fixture reaches a conflict sooner and can finish in fewer steps than
the one-transition fixture. These results leave the general source
resource obligations UNKNOWN.

For equal-length byte arrays, the call-free path costs 12 + 11N steps
including entry and return. The checker follows the unequal-length test's
false edge and straight-line preheader, then counts the exit separately.
At N = 256 the observer would truncate its event stream. This case uses
the static path and checks the expected Boolean return at 2,828 steps
and budget exhaustion at 2,827. The cases at lengths 0, 1 and 2 compare
the same static calculation against complete observations.

### Length ranges and nested comparison costs

Gen-10 seeds an exact sequence length as [N, N] and a capacity as [0, N].
The operand type must agree with the operation bound and both definitions
must be unique. Generic bounds remain unresolved. An index equal to a
capacity of four needs at least five elements in the target array.

The MNCS model in `sequence_steps.mncs` predicts the reference budget
before executing the pinned Commons functions. Unequal lengths return
after six steps. For N repositories and a search key of length L, let K
be the number of candidates of length L. Eager comparison visits every
candidate, so the cost is 7 + 16N + K(6 + 11L). The maximum is 90,823
steps for 32 candidates of 256 bytes and a 256-byte key. These constants
depend on the pinned body layout. Recheck them with
`python3 bootstrap/gen10/check_sequence_steps.py MNCS LIFECYCLE` whenever
the kernel or interpreter changes. This gate tests reference steps only.
It leaves general resource costs and unproved loop arithmetic open.

For a single-block traversal of a sequence with capacity N, the actual
length can be any integer from zero through N. Gen-10 checks the length
producer, operand bound, countdown and backedge. Integer range transfer
and bounded integer and binary64 replay cover active states before each
update. At exit the analysis joins those states with the state after N
updates. This includes the seed of an empty traversal and intermediate
rounded zeros. For a nested traversal with a single-block inner update,
each row starts a fresh set of prefixes. Its possible exits are joined
before the outer adjustment. The outer exit includes its own seed only
when the outer count can be zero. Variable inner counts use budgeted
replay and cannot use a fixed displacement based on capacity.

The nested view gate checks all 21 length combinations for up to two
rows of up to three bytes, plus mixed fixed and variable traversals.
It changes the actual outer and inner decrement separately and requires
the dependent bounds and finiteness proofs to revert to UNKNOWN.

The comparison budget model now counts equal lengths without a defensive
post-loop guard. The sequence gate checks all five lengths of a capacity
four input for additive, multiplicative and binary64 updates. It also
requires runtime traps on unsafe empty, intermediate and full inputs.

### Doctor bounded views

Commons pressure `MNCS-COMPILER-F124E232DEB3` concerns nested records with
variable-length byte sequences. Use Doctor `8344c56` immediately before
the fixed-width workaround, Stdlib `f04c01f` and Commons `2a61412`.
Run `python3 bootstrap/gen10/check_doctor_views.py MNCS DOCTOR STDLIB COMMONS`
with the patched CLI and the three checkout roots.

Each backend compiles the original family and checks all ten corpus
results. The checker reopens that same artifact with nine direct
FileClassInput records. Prefix, suffix and extension have independent
lengths, including zero and 64. An embedded zero after the extension must
prevent a match. The gate checks execution and reports the separate
experiment verdict, which may retain unresolved proof obligations.

### TCP application exchange (Unix)

The patched `run-app` boundary can grant one IPv4 loopback exchange.
A Profile 0.19 application descriptor must set both `tcp_exchange` and the
single entry of `required_capabilities` to the same role. The endpoint
comes exclusively from the operator, never the application.

| Role | Required option | Application input | Successful application stdout |
| --- | --- | --- | --- |
| `tcp_listen` | `--grant-tcp-listen 127.0.0.1:0` | Received request | Sent as the response |
| `tcp_connect` | `--grant-tcp-connect 127.0.0.1:PORT` | Normal bounded stdin | Sent as the request |

The listener can use a specific port or let the OS choose with port zero.
Its readiness line on stderr reports the actual bound address. After one
accept the listener closes. The connector prints the received response on
local stdout. Application diagnostics stay local. A failed entry sends no
application output. Ordinary applications retain their stdin/stdout behavior.

Each sender half-closes after its message. By default each receiver reads to EOF and
rejects oversize input before delivery. The server uses its descriptor's
stdin limit (default 1024). Network output and connector response limits are
4096 bytes. Accept, connect, read and write phases each have a 30-second
budget. These limits do not bound compilation or guest execution. A peer
can observe a partial write on transport failure. No automatic retry occurs.

For protocols where the peer keeps writing open while waiting for a reply,
set `"tcp_frame_end": [13, 10, 13, 10]` in the receiving descriptor to end
at the first CRLF CRLF sequence. Any nonempty marker of up to 32 bytes that
fits the receive limit is allowed. The listener applies it to the request,
the connector to the response. The received frame includes the marker.
The sender still supplies all bytes itself. No delimiter is appended.
EOF before the marker and reaching the byte cap without a complete marker
both fail with exit 3. A complete marker ending exactly at the cap succeeds.
Only one frame is delivered. Bytes following it are discarded and the
connection is never reused. This example suits bodyless Web requests only.
Protocols with bodies, escaping or pipelining need their own framing.

Use a trusted local machine. Loopback does not authenticate clients. Other
host grants, environment imports, launchers, DNS names and non-loopback
addresses are refused. Grant role and requested endpoint participate in the
cache key. No socket survives an invocation. This is application transport,
not a portable guest socket API. WEB-P-001 still needs source-level effects,
explicit connection lifetimes and streaming backpressure.

Run `python3 bootstrap/gen10/check_tcp_exchange.py /path/to/mncs /path/to/mncs-web /path/to/mncs-stdlib`
to test real loopback traffic and refusal controls.

### Foreground terminal (Profile 0.19)

Add `"terminal":"foreground"` and include `"terminal"` in
`required_capabilities`. Supply the compiler's `bootstrap/gen10/library`
alongside the standard library, import `mncs.runtime.terminal.v1` and run
`mncs run-app apps/live.json --library /path/to/bootstrap/gen10/library --grant-terminal terminal`.
A filesystem grant can coexist under a separate capability. The terminal
requires console stdin and stdout, no launcher or admitted providers, and a
single input reader. Redirected streams and ordinary structured grants cannot
activate it. Linux requires the same controlling tty and foreground process
group. Windows uses the attached console input and screen buffer, without
checking desktop keyboard focus.

Declare `capability terminal` and the effects `structured_read authorized_by
terminal` and `structured_write authorized_by terminal`. See
[the probe](terminal_probe.mncs) and [module](library/runtime/terminal.mncs).
`acquire()` enters raw mode. It, `dimensions()` and `read(timeout_ms: u64)`
return `Event { status: u64, columns: u64, rows: u64, bytes: [byte; up_to 1024] }`.
Statuses are 0 success, 1 timeout, 2 resize, 3 EOF and 4 error. Timeouts
range from 0 to 60000 ms. Retain incomplete UTF-8 and VT sequences between
reads. Windows translates Unicode key events and arrows, Home/End, Page
Up/Down, Insert and Delete. Unsupported non-text keys are skipped.
`write(data: [byte; up_to 1024])`, `flush()` and `release()` return u64
1 on success or 0 on failure. Send complete UTF-8 chunks to Windows.
Release explicitly before returning. Scope cleanup also attempts restoration
on return, guest traps and panic unwind. Forced termination, a disconnected
device or OS restoration failure can prevent cleanup. Applications own
screen contents and VT sequences such as cursor visibility.

Run `python3 bootstrap/gen10/check_terminal.py /path/to/mncs /path/to/mncs-stdlib`
on Linux. Run the Windows console test alone because it attaches a new
console to the test process.

### Verified SSA and dependency invalidation

From a patched Language export run
`bash /path/to/mncs-compiler/bootstrap/gen10/check_verified_reuse.sh`.
The C11 suite executes checked and wrapping scalar arithmetic and rejects
unsupported arithmetic and malformed verifier evidence (CP-0018). The
model suite checks reuse against body, profile, declaration witness,
callee interface, implementation, effect and capability changes (CP-0027).
The gate requires named tests to pass even if Cargo accepts an empty
filter. These tests do not measure application build latency or parse
reuse after trivia edits.

### Bounded child stdin and paged output

For Commons `MNCS-LANG-9342C3B5FB80`, use Profile 0.19 and a Stdlib
with `mncs.std.process.v1.ProcessCapture` (tested with `f04c01f`). Run
the following from the compiler checkout on Linux with a user systemd
session and cgroup v2.

```sh
bash bootstrap/gen10/inputs/capture.sh /path/to/mncs ../mncs-stdlib/library process
```

[The MNCS entry](process_input.mncs) takes a 4096-byte application input
and passes it to a child through `ProcessRequest.stdin`. The fixture
uses only `--grant-process copier=/usr/bin/cat`, an empty environment,
a 10-second deadline and explicit stdout and stderr limits. The first
case reproduces the reported 1158-byte size with synthetic binary data.
The continuation cases append a three-byte marker and another copy of
the input through `stdin_chunks`. The driver compares all 2319 or 8195
returned bytes, including zero bytes and page boundaries. It also checks
missing authority and a 4097-byte application input are refused.

The application input limit is independent of the child request capacity.
The latter admits one 4096-byte prefix plus up to 256 nonempty 4096-byte
continuations. In the patched Language export run

```sh
cargo test --locked -p mncs-embed --test process_lifecycle \
  process_stdin_streams_the_full_mncs_capacity_without_loss_or_reordering -- --exact
```

This checks a digest across all 1,052,672 bytes and rejects an excess
byte, mismatched count and empty continuation. Input is assembled before
launch. Neither test certifies interactive streaming or Forge adoption.

To exercise a built Windows CLI in a private console, run the following
from the compiler checkout in a separate Python process.

```powershell
python bootstrap/gen10/check_windows_terminal.py (Get-Command mncs-gen10).Source $env:MNCS_LIBRARY_PATH
```

The driver detaches only itself from the caller's console and allocates a
private one. It runs the MNCS entry twice, delivers a Unicode key after
raw acquisition, reads back the console cells and checks both saved modes.
One call releases explicitly and the other traps on an invalid index.
No interactive desktop, filesystem grant or child process grant is required
by the MNCS entry.

### Incremental process output on Linux

For a Unix archive installation, select the packaged library explicitly.
From the compiler checkout on Linux with a user systemd session, run

```bash
prefix="$HOME/.local"
library="$prefix/lib/mncs-gen10/mncs-stdlib/library"
bash bootstrap/gen10/check-live-slots.sh "$prefix"
bash bootstrap/gen10/check-rounds.sh "$prefix/bin/mncs-gen10" "$library" stream
```

The first check runs the same dynamic MNCS guest as the sealed VM suite
through direct CLI execution. It first requires refusal without a grant.
Three persistent writers send stdout challenges while a fourth sends
stderr and exits. Its successor receives distinct stdin. Eight live
observations must release the writers, the two exit codes must combine
to 1723, and all five reaps must report cleanup. The sole process grant
names the temporary writer. The second check interleaves snapshots and
incremental reads, including tails returned during reap.

For a source-only build using `apply-unix.sh`, prepare a disposable library
from the original Stdlib as in the paged example. From the build root run

```bash
set -eu
patches="$COMPILER/bootstrap/gen10"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/std"
cp "$STDLIB/library/std/process.mncs" "$work/std/"
bash "$patches/prepare-process-library.sh" "$work"
bash "$patches/check-rounds.sh" target/debug/mncs "$work" stream
```

In `mncs.std.process.v1`, `observe_stream`, `cancel_stream` and `reap_stream`
each take a single `ProcessHandle` and return `ProcessStreamObservation`
with the fields of `ProcessPagedObservation`. They use the same executable
grant and process_run effect. Each call consumes both channels since the
last stream call on that child, starting at offset zero. Copies of a handle
share the cursors. Page zero starts at the new suffix, even mid-page in
the cumulative buffer. Empty page lists can occur while running. Keep
the bytes returned by cancellation and reap for final output and cleanup.
Repeated terminal reads retain status and return no additional bytes.

Start, flat and paged snapshots leave the cursors unchanged. The provider
retains cumulative bytes for those callers. Reading does not replenish
the request's capture limits (up to 4 MiB per channel). Truncation still
applies to the entire capture. The Unix package already includes these interfaces.
For sealed guests use the [incremental profile](../../tools/process_runtime/README.md#sealed-incremental-output).

### Interactive child stdin on Linux

Profile 0.19 adds two operations in the packaged `mncs.std.process.v1`.
They require the same `process_run` effect and executable grant as start.
Use the direct Gen-10 CLI with a user systemd session. This extension
does not change the sealed VM interface or the Windows provider.

```mncs
fn start_interactive(request: ProcessRequest) -> (result: ProcessStartResult)
fn write_stdin(handle: ProcessHandle, data: [byte; up_to 4096]) -> (result: u64)
```

Start with empty stdin and no chunks. The provider retains a nonblocking
writer for that child. Ordinary `start` still closes stdin after the launch
payload. Pass an empty byte sequence to `write_stdin` to close the pipe
and deliver EOF after queued bytes. Send EOF before waiting on a reader
that requires it. Handle copies share the writer and its 4 MiB lifetime
budget. Cancellation, observed exit and session teardown release the pipe.

| Return | Meaning |
|---|---|
| 0 with empty input | EOF sent |
| 0 with nonempty input | Nothing queued. Drain output and retry within a bounded loop. |
| 1–4096 | Number of bytes queued. Advance only by this count. |
| 4097 | Closed, expired or unavailable input |
| 4098 | Write would exceed the budget |
| 4099 | Provider write error |

The count describes pipe acceptance. Application acknowledgement must
come from the child. A foreign handle or a mismatched executable grant
fails the call before writing. Close is explicit and a second close
returns 4097. No operation sends a shell command or accepts a PID.

From the compiler checkout with the prefix and library above, run

```bash
bash bootstrap/gen10/check-interactive.sh "$prefix/bin/mncs-gen10" "$library"
```

Two live writers each issue independent 2048-byte binary challenges on
stdout and then stderr. The guest uses snapshots for readiness, consumes
each incremental page and writes it back to the same child. Both require
EOF before emitting their final four bytes. The script checks grant refusal,
four replies, both closes, a refused post-close write and both reaps.
For provider backpressure and budget checks run this in the patched export

```bash
cargo test --locked -p mncs-model --lib process_runtime::tests::interactive_input_limits_and_cleanup -- --ignored --exact
```

### Numerics P-010 and binary64 vectors

The Gen-10 [float vector extension](float-vectors.patch) accepts the original
Profile 0.16 Numerics probe for Commons `MNCS-LANG-5A9472D38CCB`.
Run it and the [lane tests](float_vectors.mncs) with

```sh
python3 bootstrap/gen10/check_float_vectors.py /path/to/mncs /path/to/mncs-numerics/repros/P-010-float-vectors/repro.mncs
```

`vec<f64, N>` uses the existing bounded lane count and vector ABI.
Construction, splat, extraction, replacement and mask selection preserve
binary64 bits. Checked addition, subtraction and multiplication expand
in lane order to scalar float operations with individual finiteness checks.
`reduce_sum_checked` folds from the first lane, trapping on an overflowing
intermediate. `reduce_min` and `reduce_max` retain the first equal lane.
The gate checks signed zero, subnormals, dynamic bounds and packed u32
vectors across all five backends.

All six float comparisons produce masks for `select`. The compiler
compares binary64 values before packing predicates, so signed zeros
compare equal. `vec_min` and `vec_max` retain the left lane on ties.
Integer wrapping and saturating arithmetic
are rejected for floats. This extension makes no hardware SIMD claim.
The upstream Language profile and Numerics sequence kernels are unchanged.

The [lane analysis](lane-ranges.patch) tracks up to 64 immutable vector
results per basic block. Extraction joins only the lanes reachable under
the integer index range. A dynamic replacement joins old and new values
at every possible destination, leaving other lanes unchanged. A mask
selection requires both candidates to be finite at each selected position.
[Cross-block propagation](lane-flow.patch) binds each successor parameter
from the original predecessor state. A lane survives a join only if every
incoming edge supplies a finite range. Other lanes remain independent.
At most 64 vectors and 256 lanes cross each edge. Exceeding either budget
discards the vector facts on that edge. The scalar and vector analyses
must stabilize together within 16 rounds. Otherwise loops restart with
unknown header inputs and a second failure discards the provisional facts.

For example, `extract_lane(vector_value, i & 3)` fits a four-lane vector.
An unrestricted `i` keeps its bounds check. Even in that case, a successful
extraction from a splat of `2.0` can safely feed an addition of `1.0`.
The [range fixture](lane_ranges.mncs) checks these independent obligations,
all 16 four-lane masks, overflow in a single lane and preservation of the
original vector after replacement. The [control-flow fixture](lane_flow.mncs)
also checks guarded extraction, vector arguments carried around loops,
replacement by opaque inputs, and a doubling recurrence that overflows.
The [repeated lane fixture](lane_reuse.mncs) checks two independent rules
for [reusing a successful access](lane-reuse.patch).

* An index that worked for a smaller vector fits a larger one. Across
  blocks, the index must be an immutable function argument and every
  path must pass through an earlier check. The proof lists the checks
  that cover those paths. A bypass or a narrower target keeps its check.
* A floating-point range belongs to the same immutable vector and lane.
  Within a block, repeated reads can use the same computed index. Across
  blocks, the vector must come from a function argument or one of its
  record fields, and the index must be a literal or a function argument.
  Replacing a lane produces a different vector.

The P-010 command above runs all four fixtures.


### Application library priority

The Gen-10 CLI resolves the application identity module from the first
selected library containing `std/sha256.mncs`. Explicit libraries precede
descriptor roots. The build-time library is a fallback. Application cache
keys bind the ordered canonical roots and each root's sorted file contents.
The identity session separately binds its selected source and library.
The versioned key format causes a cold miss for prior entries.

Replay [Environment admission](../../evidence/gen10-native/library-priority.json)
with a copied CLI after moving the build checkout away from its original
path. The checker stages the actual pressure-sync descriptor and module
from Environment e12a20e and four modules from stdlib 6006ca2 in a
temporary directory. The two trace entries are application then hasher.

```sh
python3 tools/check_library_priority.py "$CLI" ../mncs-environment ../mncs-stdlib
```

All six successful runs must produce the same one-source plan. Reversing
two roots or changing the selected module's bytes must invalidate both
entries. Restoring the source must hit both. With no selected or fallback
hash source, admission must fail without publishing a plan.

## Bounded spatial queries

For Engine ENG-PRESSURE-0015, use `--library bootstrap/gen10/library` and
`use mncs.spatial.grid as grid;`. The [module](library/spatial/grid.mncs)
has no host dependencies or grants.

- `build(cells: [u64; up_to 1024]) -> (result: Grid)` takes one cell ID
  per lane. For the 16 by 16 lattice use `16 * y + x` after checking each
  coordinate is in 0..15. An invalid coordinate pair can alias a valid ID.
- `grid_query(grid: Grid, cell: u64) -> (result: [u64; up_to 1024])`
  returns original lane indices in increasing order, including all lanes
  at coincident positions. Empty cells return an empty view. Cell IDs
  above 255 trap in both functions. Only query grids returned by build.

Build counts into shifted offsets, computes a prefix sum, then scatters
in input order using separate cursors. Each lane appears exactly once.
Rebuild after moving or reordering lanes. A query reads two offsets and
slices the packed lanes. This describes logical operations. Backend costs
for copying immutable arrays or materializing slices may differ.

[The consumer](grid_probe.mncs) counts neighbors at squared distance
less than two using the center and four orthogonal cells. This equivalence
requires integer coordinates. The four-lane example from mncs-engine
67c65ba returns 992. Run the independent all-pairs comparison with

```sh
python3 bootstrap/gen10/check_grid.py /path/to/mncs
```

On research bytecode, 1,024 evenly distributed lanes yielded 18,432
directed neighbors excluding self, versus 1,047,552 possible ordered
pairs. All lanes in one cell yielded all 1,047,552 neighbors. These
are result counts, not timing measurements. The module does not change
Engine's production simulation or supply a general unbounded map.

## Generic span copies

Numerics P-015 uses two chained `copy_span` operations to rotate an
exact-length array. The Gen-10 [specialization patch](generic-span.patch)
accepts exact symbolic destinations such as `[f64; N]`. It substitutes
the element type and each bound independently, including the capacity
of a view source. Both concrete and symbolic view destinations remain
invalid. Runtime windows still check the actual source length.

Use the Unix patch series or apply this patch to the pinned bootstrap
before building the CLI. The Windows installer pins the same span patch as the Windows
publication workflow and checks the generic fixture before installation.

With mncs-numerics at `1ac49c1d0ff200e6bc9ce732973537a4bb6af72f`, run

```sh
python3 bootstrap/gen10/check_generic_span.py /path/to/mncs /path/to/mncs-numerics
```

The checker compares the original corpus with each backend's typed
binary64 result. It also tests overlapping copies in both directions,
a generic element type, unequal capacities, empty windows, offsets near
the unsigned limit, dynamic length failures and both view refusals.

### Numerics P-016 and generic checked_index

Specialization now substitutes the bound in retained `checked_index` operations
and rejects unresolved bounds before backend lowering. Exact arrays use their
specialized length. Views still check their actual length at runtime, including
when a generic caller forwards a view to another function.

Run from the compiler root with mncs-numerics at
`1ac49c1d0ff200e6bc9ce732973537a4bb6af72f`.

```sh
python3 bootstrap/gen10/check_generic_index.py /path/to/mncs /path/to/mncs-numerics
```

The original `gather_sum<3>` must return 60.0 on all five backends. The 21
additional cases per backend include empty and short views, the maximum u64
index, and an index checked against a different sequence.

### Ordered differences and two-logit normalization

The [order analysis](ordered-differences.patch) retains up to 64 binary64
operand pairs per block. At joins it intersects the incoming relations.
Rebinding a value discards its previous relations. In a branch where
`x >= y`, a successful `y - x` is nonpositive, so `exp(y - x)` is finite.
The proof also follows chains such as `x <= y` and `y <= z` to establish
that a successful `x - z` is nonpositive. Equality contributes edges in
both directions, including on the false branch of `!=`. The search visits
each reachable operand once and uses only surviving edges. It never
stores inferred paths across a join. A shared upper bound for two
operands gives no ordering between them. The subtraction can still
overflow when the inputs have opposite signs.

The [P-017 consumer](normalization.mncs) computes the first softmax weight
and log-sum-exp for two logits. With opposite signs and a maximum above
750, the smaller weight rounds to zero. Returning early avoids an
overflowing subtraction. The [oracle](check_normalization.py) uses decimal
exponential and logarithm at two precisions, rounding each step to binary64.
Run `python3 bootstrap/gen10/check_normalization.py /path/to/mncs` for
71 proof obligations (36 proved and 35 retaining checks) and 110 cases
per backend, including signed zero, subnormals, maximum finite arguments
and nine required traps. The same command checks the 64-edge limit
with 32 and 33 equalities and with 64 and 65 chained inequalities.
The bootstrap CLI reserves a 16 MiB worker stack in debug builds for
the larger unoptimized frames encountered while lowering long guards.
Release builds retain the 8 MiB worker stack.

On Linux the P-010 vector and P-017 softplus reproducers from Numerics
`1d1bf85232765463df8010eb590726e6cb1e5d2a` passed on research bytecode,
C11, LLVM IR, Cranelift and portable Wasm MVP. These compiler fixtures do
not establish adoption in Numerics or change the Commons lifecycle.

### Numerics P-017 and binary64 library functions

The [Gen-10 math extension](binary64-math.patch) provides seven pure
functions with one `f64` argument and one `f64` result. Unqualified calls
resolve existing declarations first. These are compiler extensions to
the float profile. No upstream Language release is implied.

| Function | Behavior |
|---|---|
| `exp` | Natural exponential. Overflow traps. Underflow to zero is finite. |
| `log` | Natural logarithm. Zero and negative arguments trap. |
| `sqrt` | Square root. Negative arguments trap. Signed zero is preserved. |
| `floor`, `ceil`, `trunc` | Round toward negative infinity, positive infinity and zero respectively. |
| `round` | Round to nearest with ties away from zero. |

All operations trap on nonfinite inputs and results. Like `sin` and `cos`,
these operations use the host math implementation. The gate checks exact
bits on the same host. It makes no cross-platform last-bit guarantee.
Portable WASM consumers must supply the corresponding unary `mncs` imports.

The analyzer proves `exp` for finite inputs bounded above by 700,
`log` for strictly positive ranges and `sqrt` for nonnegative ranges.
The [fixture](binary64_math.mncs) includes a stable softplus that avoids
overflow by evaluating the exponential only on nonpositive inputs.
The original Numerics probe intentionally traps at 710.

```sh
python3 bootstrap/gen10/check_binary64_math.py /path/to/mncs /path/to/mncs-numerics/repros/P-017-exp-log-absence/repro.mncs
```

After a checked unary call succeeds, the [continuation proof](intrinsic-success.patch)
retains the domain of the input and the range of the finite result. A
successful `log(x)` establishes `x > 0`. A successful `sqrt(x)` permits both
signed zeros. A finite `exp(x)` can underflow to zero, so `log(exp(x))`
still needs a domain check. These facts cannot discharge the call that
established them. The [regression](check_intrinsic_success.py) checks each
operation’s proof status and runs 120 inputs on five backends.

```sh
python3 bootstrap/gen10/check_intrinsic_success.py /path/to/mncs
```

[Real power](binary64-power.patch) adds `pow(base, exponent) -> f64`
with two binary64 arguments. It uses the host power function directly.
Both arguments must be finite even when the host would otherwise return
a finite identity. Zero raised to zero returns one. Negative bases
accept integral exponents. Fractional powers of negative bases, zero
raised to a negative exponent and overflowing results trap. Underflow
to a subnormal or signed zero is allowed. Portable WASM imports
`mncs.pow(f64, f64) -> f64` in base-first order.

The proof checks the entire exponent range. Integer endpoints alone
cannot exclude fractional values between them. A negative exponent
requires a base range separated from zero. A previous successful power
can justify the same ordered operands. Swapping them needs a new check.

```sh
python3 bootstrap/gen10/check_binary64_power.py /path/to/mncs
cli=/absolute/path/to/mncs
"$cli" run-app tools/verification/math/app.json --no-cache --library ../mncs-stdlib/library \
  --step-budget 128000000 --grant-process "compiler=$cli" -- "$cli" </dev/null |
  diff -u evidence/gen10-native/math-surface.json -
```

These Gen-10 fixtures address the named operations in Commons
`MNCS-LANG-BA0CEB347965` and `MNCS-LANG-35EF41F1B6E5`. They do not
change the host rounding mode or establish adoption in downstream libraries.

### Numerics P-018 and view capacity inference

With the same Numerics revision, run
`python3 bootstrap/gen10/check_view_inference.py /path/to/mncs /path/to/mncs-numerics`.
The original Profile 0.16 reproducer must produce selected SSA. A pair
of views with conflicting capacities must still produce MNE220.
The checker removes only the explicit capacity from `sum_view<N>(view)`
in a temporary copy. It compares both versions against the committed
39-case reduction corpus on all five backends, including the empty and
nonempty mean and four expected runtime failures. It also compares trap
reasons between versions. UNKNOWN proof status remains visible in the
experiment reports. This verifies the compiler side of Commons
`MNCS-LANG-C20E8604EB31`. Consumer adoption is tracked separately.

For the guarded mean, the compiler reuses a nonzero length from an
immutable argument across repeated reads. Unsigned-to-binary64 conversion
rounds both interval endpoints. The reduction call contributes a finite
value only when every return carries a finite accumulator, including the
empty path. The division proof records the producer operations as
dependencies. The addition can still overflow. The unguarded minimal
reproducer still needs its division check.

Run `python3 bootstrap/gen10/check_converted_divisor.py CLI` to compare
exact binary64 bits and zero-divisor traps across five backends, including
rounding boundaries near 2^53, 2^63 and 2^64.

### Module-local scalar constants (Rights LF-3)

Gen-10 profile 0.19 supports typed scalar declarations at module scope.
For example, the bounds checker sees the following index as exactly 7.

```mncs
mncs 0.19;
module policy.codes;
const BASE: u64 = 3;
const ALLOW: u64 = (BASE * 2) | 1;
fn read(xs: [u64; 8]) -> (result: u64) { return xs[ALLOW]; }
```

Initializers may refer to earlier constants of the same type. Integers
support checked arithmetic, remainder and bitwise AND, OR and XOR. Binary64
supports finite arithmetic and exact integer literals through 2^53 in
magnitude. Booleans support negation, conjunction and disjunction.
The compiler validates unused declarations too. It rejects duplicate
module values (MNE305) and unsupported, cyclic, forward, trapping or
ill-typed initializers (MNE306). Expression folding stops beyond depth 128.
Calls, imported constants, composite constants and type-level substitution
are outside this implementation. Parameters and local bindings shadow
module constants. Uses lower to the same literals as inline source, with
no initializer function or additional runtime storage.

From the compiler root, run
`bash bootstrap/gen10/constants/capture.sh /path/to/mncs ../mncs-stdlib/library`
for scope, canonical equivalence, bounds and 19 diagnostic checks. The
launcher captures exit codes and raw replies in a private temporary directory.
The MNCS verifier compares both complete canonical envelopes and checks
diagnostic codes on the top-level diagnostic objects. Run
`python3 check_rights_constants.py CLI RIGHTS BASELINE` with Rights
`989033b` and the independent `1aaad66` checkout. This compares the published
Gen-10 policy against its literal form after canonicalization. It also checks
all 72 gate, evaluation and severity cases on five backends against the original
corpora, including every pair for combination and enforcement. The pinned
Gen 8 policy remains separate.

### Finite match defaults (Service SVC-P-007 and Rights LF-2)

Gen-10 profile 0.19 permits one final bare underscore arm when the finite
type has no variant named `_`. For example, `match phase { Ready => true,
_ => false }` checks the explicit variant and sends all remaining cases to
one shared block. The default may ignore heterogeneous payloads. It cannot
bind their fields. Only the selected expression executes.

The compiler rejects a non-final or redundant default (MNE139). It still
checks explicit variants, payload fields, exhaustiveness and result types.
A declared underscore variant always takes precedence, including in older
profiles. Integer and boolean match rules are unchanged.

Run `python3 check_finite_default.py CLI SERVICE BASELINE` with
the Gen-10 executable, Service `ca3360e`, the explicit-arm Service baseline
`0b79baf`. The test executes the published Service
lifecycle module with appended probes for all nine phases and fourteen
decisions. The baseline supplies the independent verdicts and original
lifecycle corpus.

### Numerics P-019 and exact literal dimensions

In the Gen-10 Profile 0.19 bootstrap, a generic parameter in an exact
array position can be inferred from a list or a literal repeat count.
For example, `take_sum([1.0, 2.0], 1)` infers N = 2. The compiler walks
nested literals without expanding repeats. It solves the dimensions
alongside constraints from typed arguments, then checks each element
against the resulting signature.

An actual length cannot determine an `up_to N` capacity. An untyped
literal alone also cannot choose a generic element type. Ambiguous
dimensions, conflicting rows and missing types retain MNE220. Zero and
over-limit counts supply no Nat constraint. Earlier profiles retain
their existing behavior.

Run `python3 bootstrap/gen10/check_literal_dimensions.py /path/to/mncs /path/to/mncs-numerics`
with Numerics at `1ac49c1d0ff200e6bc9ce732973537a4bb6af72f`. The
original 0.16 reproducer must still report MNE183. Changing only its
profile to 0.19 must return the exact binary64 bits for 1.0 on all five
backends. The checker includes the 4096-element limit, nested arrays,
typed fallback arguments and negative cases.

### Numerics P-020 and generic prefix views

From Profile 0.14 onward, a slice of a generic array or view can use a
concrete destination capacity directly. The construction checks the endpoints
against the live source length and the span against the destination capacity.
This avoids an intermediate view at the model maximum that triggered MNE182
under Profile 0.16. The definition site's profile ceiling still applies.

Run the five original cases and ten controls on each backend with the same
Numerics checkout as P-016.

```sh
python3 bootstrap/gen10/check_prefix_view.py /path/to/mncs /path/to/mncs-numerics
```

### Store and Web view pressure replay

Run the following from the compiler root with Store at
`ddff37e6abadd94033f6743ddeb68f271aaf2d48` and Web at
`922b4bb4aa173c64e451314431895b5b4f240094`.

```sh
python3 bootstrap/gen10/check_family_views.py /path/to/mncs /path/to/mncs-store /path/to/mncs-web
```

The release build passed 352 cases per backend on
research bytecode, C11, LLVM IR, Cranelift and portable WASM MVP. The
Commons identifiers below refer to the records at `23c2121`.

| Source pressure | Commons ID | Executed behavior |
|---|---|---|
| WEB-P-002 | MNCS-LANG-E0ECD53CAE1F | The unchanged Profile 0.13 direct and record-field calls both report 1024, independently of the supplied length 7. |
| Store P1-012 | MNCS-LANG-8D86843C5F1C | The eight-byte slice passes through a 64-byte view parameter. |
| Store P2-002 | MNCS-LANG-3214070482A7 | Store's header encoder feeds its validator through an eight-byte view. Short views, malformed fields and nonzero counts without records return their specific error codes. |
| Store P1-013 | MNCS-LANG-5B2AD8F659B6 | The host requests a Nat argument of eight and observes live lengths zero through eight. |
| Store P2-003 | MNCS-LANG-ECDA8EDB6183 | One host-instantiated tail predicate and four original Store predicates agree with the padding oracle for widths 4, 8, 16 and 32. |

The Profile 0.13 control still rejects widening at all three call sites
with MNE117 and MNE133. The checker extracts Store functions into temporary
Profile 0.16 modules. Store's profile and host dispatch remain unchanged.

The [generic tail fixture](store_tail.mncs) accepts the payload width for
framing and the encoded length for projection. It uses a 36-byte workspace
and returns live views. The four supported payload widths are caller inputs.
The gate compares all frame and payload bytes with Store's exact-array
functions and an independent encoding for zero-filled and high-byte inputs.

The [digest and verification functions](store_tail_digest.mncs.inc) join
that fixture and the generic padding predicate in one module. With
`--grant-crypto store_chunk`, research bytecode, C11, LLVM IR, Cranelift JIT and portable WASM
each passed 160 cases across
all five operations, including Store's original width-specific counterparts.
The checker binds Store's digest comparison locally and checks SHA-256
against Python hashlib. A modified tag, version, reserved byte or length
must fail even with a matching digest. A changed payload must fail with
the old digest. Both ungranted calls were refused.

The checker reruns both denied calls on each backend and verifies the
reported backend identity. Store's dispatch table remains unchanged.

### Retained digest sessions

The [session tests](digest_session.rs) require actual preparation on all
five backends. They hold the input constant while removing, changing and
restoring grants on the same session. They compare Record and Realize,
then disable effects with both grants still supplied. Two concurrent
Cranelift sessions also use separate input ranges and grant sequences.
The two default tests check isolation. The optional benchmark measures throughput.

Run from a patched Linux bootstrap with the compiler checkout in
`../compiler` and both native toolchains available.

```bash
mkdir -p crates/mncs-codegen/tests
cp ../compiler/bootstrap/gen10/{digest_session.rs,wasm_digest.mncs} crates/mncs-codegen/tests/
cargo test --locked -p mncs-codegen --test digest_session
```

### Retained Cranelift throughput

After copying the session fixtures above, run the fixed-work benchmark.

```bash
CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_PROFILE_RELEASE_LTO=false \
  cargo test --locked --release -p mncs-codegen --test digest_session \
  retained_jit_throughput -- --ignored --nocapture
```

Each trial distributes 16,384 calls to `paired` across prepared sessions.
Every worker warms up on all 256 inputs before timing starts. Timed work
includes dispatch, two granted digests per call, byte comparison and
effect-order checks. Each run rotates the worker counts over four rounds.
The [raw measurements](jit-throughput.csv) include setup and warmup
separately. Four local runs on an eight-core Intel Core i7-9700 with
compiler `506e79b` gave these ranges of per-run medians.

| Workers | Checked calls per second | Speedup over one worker |
| ---: | ---: | ---: |
| 1 | 95,905–97,380 | 1.00× |
| 2 | 189,778–192,006 | 1.96–1.99× |
| 4 | 357,996–373,603 | 3.69–3.90× |
| 8 | 553,591–668,373 | 5.76–6.88× |

These figures cover warm, in-memory digest requests. They exclude disk
access, indexing and cold application startup. CI checks session correctness
without imposing a timing threshold.

### Cranelift JIT digest calls

The [JIT patch](jit-digest.patch) binds each call site to the compiled
module's capability and operation identity. One-shot and retained calls
install fresh thread-local authority and drain effects on success or
failure. The [JIT arena patch](thread-arenas.patch) gives each executing
thread a separate arena, failure state, diagnostic and allocation profile.
Independent sessions can execute concurrently. Each thread may retain its
peak arena capacity until it exits. Site labels and graph definitions remain
shared so compiled identifiers have the same meaning across threads.
The provider reads at most 64 byte slots and
allocates 32 result slots. The grant checks and SHA-256 provider are shared
with C11 and LLVM.

### Cranelift linked object execution

The [object patch](object-digest.patch) collects call sites while emitting
the host object. The linked C driver maps each ordinal to its capability and
operation identity. The executable cache key includes the object and the
complete driver. Each invocation supplies fresh grants and receives its
own effects through the process protocol. Digest-free objects retain the
ordinary driver.

Set `MNCS_CRANELIFT_OBJECT=1` to bypass JIT preparation and exercise the
same object path used when executable memory is unavailable. This requires
a host linker (Clang or GCC). Run
`python3 bootstrap/gen10/check_wasm_digest.py /path/to/mncs --object`
on Linux to verify the linked artifacts in a fresh temporary directory and
check the results, refusals and effect order. The flag selects the Gen-10
runner and does not provide a standalone host for arbitrary object files.

### C11 and LLVM process digest calls

The [process backend patch](process-digest.patch) lowers a digest call to
`mncs_host_sha256_v1`. The module passes the call site, capability, byte
descriptor and arena capacity. A linked C driver checks the live range and
reserves space for 32 canonical result slots. It sends at most 64 operand
bytes and 8192 metadata bytes as hex over the private child pipes. The
parent checks the request's effect policy and matching grant before using
the existing Rust SHA-256 provider. The reply contains only 64 hex digits.
The child resumes execution with a fresh byte view. The driver and module
participate in the executable cache key. Authority and effect history are
local to each invocation, including calls on a retained executable.

Missing authority returns Unsupported. A mismatched grant or oversized
operand returns InvalidRequest. The parent reaps the child on rejection
and preserves earlier successful effects. The implementation covers the
Gen-10 process runner. Standalone C11 or LLVM consumers must supply the
import themselves.

Run `python3 bootstrap/gen10/check_wasm_digest.py /path/to/mncs --native`
on a host with the C11 and LLVM toolchains to include both process backends and the Cranelift JIT.
The suite checks changing grants on identical inputs, a rejected second
digest after a successful first effect, and a subsequent successful retry.
The paired entry calls audit and then review in one invocation. The suite
checks both grant orders, each single grant and no grants. With audit alone,
the denied review call must leave exactly one audit effect.

### Portable WASM digest import

The Gen-10 WASM interpreter implements `sha256_digest` using the sha2 crate.
Each call site imports an `(i64) -> i64` function from `mncs`. Its name is
`sha256_digest:` followed by a JSON pair containing the capability and
operation identity. Sorted names determine the import indices. The module
contains no grant. A caller must supply the matching capability on each
request under Record or Realize policy. External engines would have to
implement the same import and arena conventions.

The operand is a packed byte-view descriptor. Bit 63 selects eight-byte
cells for exact arrays and their slices. A clear marker selects packed
bytes. Only the live length is read, up to 64 bytes. The result is a
fresh packed 32-byte view in the checked arena. A successful call records
one effect with the call site, capability and `crypto:sha256` provenance.
Other host operations retain their own admission rules.

Run `python3 bootstrap/gen10/check_wasm_digest.py /path/to/mncs` to check
all lengths from zero through 64, odd offsets, exact arrays, chained hashes,
the 65-byte refusal and missing or mismatched authority against independent
digest bytes and expected effects.

### Artifact admission and Index timing

The [artifact decoder](artifact-hex.patch) validates ASCII hex pairs with
a lookup table. Digest validation still feeds the existing SHA-256 library
in 4096-byte blocks. Loading artifact bytes uses the same pair checks and
rejects signed, non-ASCII, odd-length and malformed input without slicing
UTF-8 strings at byte offsets. The streaming JSON reader remains independent.

The [Index probe](check_index_admission.sh) extracts pinned Index, Platform,
stdlib and optional VM sources from local Git repositories. Choose a private,
executable, disk-backed temporary directory. Linux requires Bash, Clang and
jq. The four-worker run also requires a working user service manager.

```bash
export TMPDIR=/path/to/private/disk-directory
bash bootstrap/gen10/check_index_admission.sh /path/to/baseline/mncs /path/to/candidate/mncs /path/to/projects 1
bash bootstrap/gen10/check_index_admission.sh /path/to/baseline/mncs /path/to/candidate/mncs /path/to/projects 4
```

Each run compares a candidate build against a serial baseline on eight files
in two directories. It requires identical JSON receipts, generation bytes
and head bytes. Both executables then run unchanged watch steps on the
same baseline view at the selected width. The first call per executable
warms the cache. Each measured call requires two cache hits, eight reused
documents, no changes and no publication barriers. The CSV reports the
main artifact's byte validation and streaming decode times, followed by
total application time including the identity helper. Projection before
application startup is outside the timer.

[Local Btrfs measurements](index-admission.csv) compare the pre-change
runtime from `506e79b` with this decoder on an i7-9700, release opt-level
1 and LTO disabled. Each row below gives the median of three warm calls
per executable. A separate Cargo test build was active during the
four-worker sample. The parallel launcher uses a different application
and child processes. Compare revisions within each row.

| Workers | Byte validation before / after (ms) | Stream decode before / after (ms) | Application before / after (ms) |
| ---: | ---: | ---: | ---: |
| 1 | 234 / 215 | 274 / 273 | 1940 / 1939 |
| 4 | 306 / 288 | 367 / 358 | 4669 / 4579 |

The serial total was effectively unchanged. The small sample and overlapping
timings do not establish an end-to-end speedup.

### Concurrent artifact validation

[Parallel admission](parallel-admission.patch) overlaps validation of the
decoded payload digest with recomputation of the full artifact identity
when the encoded field is at least 4 MiB and the host reports multiple
available CPUs. The caller retains identity serialization and the helper
borrows the same immutable artifact. Validation still requires the structural
checks, payload digest and envelope identity to agree. The helper streams
decoded bytes through the existing 4096-byte buffer.

At most one helper runs per process. A busy permit, a single available CPU,
an unknown CPU count or a thread creation failure selects serial execution.
A helper panic fails validation. The Index probe reports main-artifact
identity wall time and counts parallel checks across the application and
identity helper. Byte validation overlaps identity work, so adding the
two durations would double-count that time.

[Local Btrfs comparison](parallel-admission.csv) against `fc937d7` on an
i7-9700 with release opt-level 1 and LTO disabled. Each cell shows the
median of three warm watch steps before and after this patch. The fixture
has eight documents. Both executables use the same worker count per row.

| Workers | Main artifact identity (ms) | Total application (ms) |
| ---: | ---: | ---: |
| 1 | 512 → 297 | 1913 → 1675 |
| 4 | 646 → 380 | 4364 → 3883 |

All measured candidate calls reported two parallel validations. Pinning
the candidate to one CPU disabled both and preserved the watch receipt.
The large-artifact regression also passed on one and two CPUs, rejecting
metadata drift and a resealed artifact with a stale payload digest.
These measurements cover unchanged watch steps, not cold build throughput.

### SSA session preparation

The [session fingerprint patch](session-fingerprint.patch) feeds compact
SSA JSON through a 32 KiB buffer into the existing SHA-256 writer. This
avoids materializing a second module-sized JSON string for fingerprinting.
The public canonical JSON operation remains available. A regression compares
its bytes with the streamed digest across buffer boundaries, escaped text
and Unicode.

After program and module validation, sessions with at least 32 SSA functions
can fingerprint the program and module concurrently. This shares the same
process-wide helper permit as artifact admission. A busy permit, missing
CPU information, single-CPU affinity or thread creation failure preserves
the serial path. Both fingerprints are required before constructing the
validation receipt. With `MNCS_RUNTIME_PROFILE=1`, `parallel_fingerprints`
reports elapsed time for the overlapping work. The Index probe's
`session_ms` includes validation, fingerprinting and index preparation
for the main application.

[Local Btrfs measurements](session-fingerprint.csv) compare this change
against `60072c5` on an i7-9700 with release opt-level 1 and LTO disabled.
Each row gives the median of three warm unchanged Index watch steps per
executable, with identical receipts, generation and head bytes.

| Workers | Session preparation (ms) | Total application (ms) |
| ---: | ---: | ---: |
| 1 | 423 → 303 | 1678 → 1560 |
| 4 | 524 → 385 | 3881 → 3582 |

A separate one-worker run on tmpfs alternated the two binaries on the
same warm view. GNU time reported maximum resident sizes of 188028,
188032 and 187944 KiB before, and 181732, 181444 and 181680 KiB after.
These are process peaks for this fixture. They do not isolate allocator
costs or predict memory use for larger applications.

### Web pipe windows

Run `python3 bootstrap/gen10/check_pipe_capacity.py CLI WEB` with a Web
checkout. The check uses the actual transport module and requires agreement
between obligations and verify for both copies and both cursor additions.
A checked copy that returns bounds the sum of either offset and its count.
Across forward branches the copy proof follows nested minima and checks
each capacity helper's returns against the same immutable cursor. A zero
fallback can hide invalid state, so a positive count or a separate cursor
bound is essential. This does not discharge the separate machine-intent
obligations on selections.

Ten source mutations exercise rejection. The [pipe wrapper](pipe_capacity.mncs)
runs 100 boundary cases per backend including invalid cursors, maximum
requests, backpressure, zero padding and the last byte of a full pipe.

### Guarded decimal windows

Run `python3 bootstrap/gen10/check_digit_window.py CLI WEB` against the
pinned Web checkout. For a selected index `start +% i` with a zero fallback,
the live arm must imply `i < count` on this iteration. The proof follows
true conjunctions, false disjunctions and negation in the same block.
It also requires a valid start, a count bound excluding unsigned wrap and
a checked window end within the live sequence. The fallback is safe because
a valid start implies a nonempty sequence.

The test checks the actual Web message parser, two equivalent guards and
seven weakened variants. It runs 189 cases per backend covering invalid
digits, short buffers, extreme offsets and the unsigned 32-bit decimal limit.

### Equal generic lengths

Two exact array parameters declared with the same Nat dimension have
equal lengths. A nonempty guard on one therefore permits division by the
other length and a last-element read from either array. Subtracting those
lengths is safe even when both are zero. Explicit instantiation with zero
is admitted, so an unguarded reciprocal still requires its runtime check.
Different dimensions and views with a shared capacity retain independent
live lengths.

Run `python3 bootstrap/gen10/check_paired_lengths.py CLI` to compare the
obligation and verifier decisions, replay 116 cases per backend, and
confirm that inconsistent host arguments fail before execution.

Run `python3 bootstrap/gen10/check_empty_reductions.py CLI NUMERICS`
with the pinned Numerics checkout to verify that explicit zero dimensions
retain the division check in `mean` and the index checks in `min`, `max`
and `linf`. All four calls must trap on each backend.

### Generic views paired with exact arrays

For immutable inputs `xs: [T; N]` and `ys: [U; up_to N]`, the compiler
uses `ys.len <= xs.len`. A lower bound on the view transfers to the
exact length. An upper bound on the exact length transfers to the view.
These facts prove spare-capacity subtraction, indexing the exact array
under the view's limit, and division by the exact length after checking
the view is nonempty. A last-element read at `ys.len - 1` still needs
a nonempty view, even when the exact array is known to be nonempty.

Run `python3 bootstrap/gen10/check_mixed_lengths.py CLI` to compare
obligations with verifier decisions and execute 326 cases per backend.
The controls cover unequal dimensions, reversed inequalities, empty
views, wrapping subtraction and out-of-bounds traps.

## Selector admission on read-only roots

The structured-grant-root patch removes one forced selector cache setting. The trusted launcher now admits the native selector with the existing uncached default, before any application can choose a route. No cache error is swallowed or retried. Applications using run-app or call keep their own cache options. An explicit cache still requires writable private storage.

Apply the Unix series to the pinned Stage-0 export. Build with cargo build --release --locked -p mncs-cli and put that candidate first on PATH as mncs-gen10. Run Atlas context mncs-environment and Environment status from read-only family checkouts. Exercise an unset then empty MNCS_NATIVE_APPLICATION_CACHE_DIR, followed by a fresh private cache and a repeat. With MNCS_NATIVE_CACHE_TRACE enabled, the selector emits no cache operations. For opt-in applications the first cached invocation should miss and the second should hit, with identical outputs to uncached runs. A caller-selected unusable cache must refuse cached execution and an unknown route must return 2.
