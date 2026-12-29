# Directory-bound Linux publication

This opt-in process transport resolves the Store compatibility pressure
without changing the archived 64-byte filesystem operand or the on-disk
format. It needs Linux O_TMPFILE, AT_EMPTY_PATH and renameat2 support,
a trusted private directory tree, a serialized writer, and the live
MNCS VM process owner (5694a19). Use a different empty 0700 directory
as the process cwd and fs_root for each invocation. Grant the binding
by exact path. Keep the binding, its sibling target, the source file and
the directories under operator control for the lifetime of the grant.
A device/inode comparison checks configuration drift. It cannot stop
an adversarial concurrent writer or inode reuse.

Build in a private directory with Clang. The operator selects the
destination and optionally a single staged file. No path supplied by
the application can change these roots.

```sh
python3 tools/fs_runtime/build.py "$BINDINGS" "$PRIVATE/create"
python3 tools/fs_runtime/build.py "$GENERATIONS" "$PRIVATE/move" \
  --source "$TRANSACTION/generation.stage"
PYTHONPATH="$STORE/python" python3 -B tools/fs_runtime/check.py \
  "$VM_REPO" "$LANGUAGE_LIBRARY"
```

The MNCS publish entry takes the absolute binding path, workspace, one
bare name (1–255 bytes) and up to 4094 payload bytes. Pass empty data for
a move. A two-byte length precedes stdin data. Creation syncs an unnamed
file, links it exclusively and syncs its directory. Move syncs the reviewed
regular file, performs a same-filesystem no-replace rename, then syncs both
directories. No copy fallback. The Store owner must still coordinate the
journal, HEAD and recovery. Never infer commit from an interrupted reply.

Return 0 means published and synced. Codes 2–5 indicate invalid name,
directory, input/file or link/rename failure respectively. Code 6 means
publication occurred but durability is uncertain. Code 100 means the
provider outcome is uncertain. Reconcile state before retrying. Code 102
refuses an unsafe component before effects.

The included probe preserves the original one-byte application check.
From the compiler root, with an unused name and fresh workspace, run

```sh
mncs-gen10 run-app tools/fs_runtime/probe.json --library "$STDLIB_LIBRARY" \
  --library "$VM_REPO/src" --library tools/fs_runtime \
  --grant-process "process_capability=$PRIVATE/create" --grant-fs "fs_root=$WORK" \
  -- "$NAME" "$PRIVATE/create" "$WORK"
```

The check uses the Store writer's serialization and reader on temporary
69- and 134-byte names. It does not instantiate a production Store session.

### Interrupted generation publication

With the same PYTHONPATH as above, run check_recovery.py in place of
check.py. This opt-in Fedora test uses a real retained StoreSession and
a private store per case. A test-local substitution routes generation.stage
publication through the bound provider. Store itself writes the journal
and HEAD and performs recovery. Two exceptions before HEAD must select
generation zero. Two after replacement must select generation one.
Each case checks payloads, staging cleanup, a second open, integrity and
a follow-up write. These are injected exceptions, not power-loss tests.

### Exact binding recovery on Linux

Build once per trusted, stable bindings directory. Use Clang and the OpenSSL
development library. Keep the pair in a private directory outside Store and
outside the guest workspace. Only grant the adapter to trusted recovery code.
The adapter can inspect and conditionally unlink **any** eligible file in
that directory. Store alone selects generations and authorizes orphans.

```sh
PRIVATE=$(mktemp -d)
python3 -B tools/fs_runtime/build.py "$STORE_ROOT/bindings" "$PRIVATE/recover" --recovery
```

Use the following entries in `mncs.compiler.live.recovery` from
`tools/fs_runtime/recovery.mncs`. Both use the same capabilities and effects
as publish. Supply the VM src and Language library as libraries.

```mncs
record Inspection { status: u64, identity: [byte;32], data: [byte; up_to 4096] }
fn inspect(program: [byte; up_to 1024], cwd: [byte; up_to 1024],
           name: [byte; up_to 255]) -> (result: Inspection)
fn retire(program: [byte; up_to 1024], cwd: [byte; up_to 1024],
          name: [byte; up_to 255], expected: [byte;32]) -> (result: u64)
```

For each call create a fresh empty private mode 0700 workspace. Pass its
absolute path as cwd and `--grant-fs "fs_root=$WORK"`. Use the absolute
adapter path as program and `--grant-process "process_capability=$PRIVATE/recover"`.
Keep the adjacent .target private. Names travel as length-delimited bytes
over stdin. No UTF-8 conversion, enumeration or shell is involved. Only
single-link regular files of 0–4096 bytes are eligible.

| Code | Meaning |
| --- | --- |
| 0 | Complete read and identity, or unlink followed by directory fsync |
| 1 | Absent. Retirement also completed a directory fsync |
| 2 | Stale identity or changed directory. Stop and reverify |
| 3 | Invalid request or component |
| 4 | Unsafe type, lookup or I/O failure, or failed inspection transport |
| 5 | Retirement outcome or durability uncertain. Preserve recovery evidence |
| 6 | File exceeds the read bound |

Only use data and identity on inspection success. The opaque local SHA-256
token covers parent and file device/inode, size, ctime and mtime including
nanoseconds, name length, exact name and contents. Compare the bytes against
Store's verified candidate and committed references before passing identity
as expected. Never refresh a mismatched token just to retry deletion.
After interruption, reverify under locks. If still authorized, retry retirement
with the original token. Even an absent retry syncs the directory. Inspection
alone cannot resolve an uncertain directory barrier.

The synchronous Store owner keeps its shared meta flock for its lifetime
and enters its exclusive publication.lock flock before verification. Keep both
open through all calls, final reap, recovery and journal decisions. The helper
does not reopen the locks. Serialize threads too. As with other cooperative
Store writers, require quiescence of any surviving helpers before restarting
after owner failure. Use a supervisor that drains the operation before
admitting another writer. Linux has no atomic compare-inode-and-unlink.
The final no-follow stat and unlinkat rely on this exclusion and trusted
stable ancestor directories. Uncooperative directory writers are out of scope.

Run this disposable example from the compiler root with Gen-10 on PATH.
It uses Store's actual binding codec and locks, including a test-only build
that simulates directory sync failure after unlink. It never opens a user store.

```sh
PYTHONPATH="$STORE/python" python3 -B tools/fs_runtime/check_binding_recovery.py \
  "$VM_REPO" "$LANGUAGE_LIBRARY"
```

### Linux bounded recursive input view

Compile with `clang -std=c11 -pthread tools/fs_runtime/tree.c -o tree`.
This operator-side filesystem adapter grants a flat consumer a private,
disposable projection of a stable source tree. It is never a guest shell grant.
Use disjoint directories. Create a fresh 0700 view with an empty .tree-view
directory. Reserve all + names for this adapter and .idx- names for the app.
Never point it at an existing data directory. The view owner opens fd 9 on
the view and holds an exclusive flock across refresh and the entire consuming
write. All readers must take a shared lock on the same directory inode.

```sh
mkdir -m 700 "$VIEW" "$VIEW/.tree-view"
(
  set -e
  exec 9<"$VIEW"
  flock -x 9
  ./tree "$SOURCE" 4
  # Run the native writer with fs_root=$VIEW here, keeping fd 9 open.
)
```

Only a zero exit permits the writer to start. On interruption or I/O error
rerun the entire refresh. Projected copies are scratch. Their durability
does not substitute for the application's own commit barriers. Use immutable
or externally quiesced inputs. Per-file identity checks cannot provide a
transaction across a moving source tree.

Keys start with + and encode / as colon. Allow printable ASCII except colon,
backslash and double quote. Reject paths beyond 32 bytes, links, special files,
files over 4096 bytes, more than 256 visited entries or 64 input files.
The projected view including metadata is limited to 1022 entries so the
generation and temporary HEAD can both fit in the 1024-entry provider. Sort before dispatch. One to eight pthreads claim unique jobs from a
sealed bounded array using an atomic cursor. Each gets one initial job when
available. A failed read cancels further admission, workers join before any
writes, and publication order is independent of scheduling. Diagnostics report
file and worker counts. Exit 2 covers admission, 3 worker failure and 4 view
failure. Test with `bash tools/fs_runtime/check_tree.sh`. This parallelizes
source reads only. The application still owns all parsing and indexing.

### Application-lifetime directory leases

The optional MNCS_RUNNER build of tree.c binds absolute runner, application
and library paths at installation. Index scripts/build-leased-tree.sh is
the reference configuration. Supply a private view, stable input tree,
worker count and application command. Configured read commands acquire a
shared lease. Refresh commands and every other command take an exclusive
lease. Busy returns 75 before projection. The descriptor survives exec,
and the grant uses /proc/self/fd/9 so it identifies the locked directory.
Linux releases the lease on final close. The launcher reserves descriptor
9. Keep trusted applications, libraries and input ancestors stable. Use
only as an operator entry point, never as an unrestricted guest grant.
All participants must cooperate. A process invoking run-app directly can
bypass advisory locking. A failed refresh must be repeated before writing.

For parallel refresh commands, define MNCS_WORKER_WIDTH together with
MNCS_PARALLEL_APP to pass the validated worker ceiling as the argument
immediately following the fixed worker path. Serial commands and builds
without this opt-in keep their existing argument layout.

Run `python3 -B tools/fs_runtime/check_lease.py` on Linux to hold the
launched application at a pipe barrier. The test observes the lease
through an independent open, checks contention before projection, and
checks release after normal exit and forced termination. It also passes
two copies of a locked directory to the fixed worker launcher. The parent
must retain exclusion until it closes its final copy. The worker stays
alive on stdin throughout that check. This is a descriptor lifetime test.
Index exercises persistent generation publication separately.
