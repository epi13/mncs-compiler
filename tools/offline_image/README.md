# Offline image export

Use the installed Gen 10 application runner and an independently reviewed image compiler. The old Python arguments are replaced by a private directory, explicit process and digest grants and the semantic target. Set ROOT to the absolute Compiler checkout, STD to the Stdlib library, EXE to the trusted immutable compiler, and TARGET to the full callable identity. Use the same executable for all three bindings.

Stage one to 64 regular files in dependency order, root last. Prefix each basename with its two-digit ordinal and underscore, starting at 00. The full key must fit in 64 bytes and be printable UTF-8. For example, use 00_process.mncs and 01_process_live.mncs. No symlinks, concurrent writers, untrusted tools or other files. From inside that private directory run

```
mncs-gen10 run-app "$ROOT/tools/offline_image/emit.json" --no-cache \
  --library "$ROOT/src" --library "$STD" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process process_capability="$EXE" \
  --grant-sha256 producer="$EXE" -- "$EXE" "$TARGET"
```

Only consume image after exit zero and a complete JSON receipt on stdout. Capture stdout outside the private directory. Keep q (request) and r (raw reply) for diagnosis if needed. Discard the whole directory on error and use a fresh one on retries. The typed compiler accepts at most 512 target bytes, 1 MiB per source and 4,096 pages total. The application runner can exhaust its step budget first. Standard output binds the target, ordered source digests, image, payload and granted compiler. The supervisor must bind the digest to the exact executable. This transport never executes the sealed result.

The controller reads each source page once, updating project and file hashes while staging that page. It writes the completed project digest into the fixed request header, verifies the write, and runs the compiler once with a 180-second deadline. Only a complete response passes. Accept raw MNCSVM01 or the compiler's status-ok and value-array JSON object, in either field order, within 32 KiB. Refuse surplus fields, non-byte values, malformed records, invalid digest, and decoded lengths outside 52 through 4,096. The previous general Python JSON parser permitted unrelated fields. Image creation is exclusive with readback. No cache entry provides authority to reuse a result after source, grant, target or tool changes.

Run the permanent no-grant controls from Compiler with

```
mncs-gen10 run-app tools/offline_image/controls.json --no-cache --library src \
  --library ../mncs-stdlib/library --step-budget 128000000
```
