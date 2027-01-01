# Restore the archived Generation 8 compiler and corpus

The controller restores two fixed archives. It authenticates the whole manifest, verifies the granted archive and proof, checks each staged copy and measures the decompressed bytes before publishing either name. Only the two checked-in manifests are accepted. Restoring a new generation requires a separate review. This command never repacks a generation or changes compiler selection.

Use the trusted Fedora checkout, installed Gen 10 runner and sibling Stdlib. Start from Compiler. Keep DEST private with no links, concurrent writers or stale staging files. Use an empty directory for the first run. The original destination may also contain unrelated files within the runner's directory limits and the 1,024-entry bound. Override DEST to test an isolated restore.

For the compiler set

```
ROOT=$PWD
ARCHIVE=$ROOT/artifacts/gen8/compiler.artifact.json.gz
PROOF=$ROOT/artifacts/gen8/compiler.artifact.provenance.json
MANIFEST=$ROOT/artifacts/gen8/manifest.json
DEST=$ROOT/.build/artifact-custody/compiler-succession/gen-839a18e71119-from-93a3e0c68825
```

For the Stage-0 corpus set

```
ROOT=$PWD
ARCHIVE=$ROOT/artifacts/gen8/stage0-corpus.json.gz
PROOF=$ROOT/artifacts/gen8/stage0-corpus.sources.json
MANIFEST=$ROOT/artifacts/gen8/stage0-corpus.manifest.json
DEST=$ROOT/.build/campaign-artifacts
```

Run the following once for each selection. Bind the exact same trusted immutable files to the corresponding grants and arguments. The working directory and filesystem grant must coincide. Use GNU coreutils with support for `--update=none-fail`.

```
CLI=$(command -v mncs-gen10)
LIB=$ROOT/../mncs-stdlib/library
umask 077
mkdir -p -m 700 -- "$DEST" &&
(cd "$DEST" && "$CLI" run-app "$ROOT/tools/custody/restore.json" --no-cache \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root=. \
  --grant-sha256 inputs="$ARCHIVE" --grant-sha256 inputs="$PROOF" \
  --grant-process reader="$CLI" --grant-process copier=/usr/bin/cp \
  --grant-process mover=/usr/bin/mv --grant-process unpack=/usr/bin/prlimit \
  -- "$CLI" "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  "$ARCHIVE" "$PROOF" <"$MANIFEST")
```

Require exit zero and the 64-byte lowercase SHA-256 of the restored payload on stdout. Repeating the command verifies existing bytes and only restores a missing member. File publication is exclusive and sequential, proof first. Interrupted work may leave .witness, .custody.gz or .custody. The next invocation refuses these names. Preserve any pre-existing data and retry in a fresh directory after examining the failure. Each child process has a 300-second deadline. The gzip file-size limit equals the exact expected payload size.

The [qualification record](../../evidence/convergence/sprint/retire/README.md) includes the independent VM admission. Run the manifest checks from Compiler with

```
mncs-gen10 run-app tools/custody/controls.json --no-cache --library ../mncs-stdlib/library \
  --step-budget 128000000 --grant-fs fs_root=artifacts/gen8
```
