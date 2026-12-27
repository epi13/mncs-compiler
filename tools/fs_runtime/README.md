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
