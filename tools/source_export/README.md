# Reconstruct the direct source compiler on Fedora x86-64

These two MNCS applications replace the shell object linker and compressed export builder. The [raw source command](../raw_source/README.md) targets a different executable. The result here accepts a target, a new output path and one or more source filenames directly.

Use absolute paths for ROOT (a trusted Compiler tree), LIB (Stdlib's library directory), CLI (the reviewed Gen 10 application runner) and WORK (a fresh private directory). The process working directory and the filesystem grant must coincide. Use regular files, a trusted immutable toolchain and no concurrent writers. Do not use a shared scratch directory. Only consume WORK/files after a successful return. The 64 stdout bytes are the lowercase SHA-256 of that executable without a newline. Discard the entire workspace on interruption or failure. Even a failed attempt may leave intermediates.

## Link a reviewed object

Set OBJ to the approved relocatable input. The [object catalogue](pins/objects) contains the thirteen reviewed identities. Any change to its order or contents requires a new review.

```
cp -- "$OBJ" "$WORK/files.o"
(cd "$WORK" && "$CLI" run-app "$ROOT/tools/source_export/object.json" --no-cache \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root=. \
  --grant-process reader="$CLI" --grant-process linker=/usr/bin/ld \
  --grant-process protect_file=/usr/bin/chmod --grant-process link_file=/usr/bin/ln \
  -- "$CLI" "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  <"$ROOT/tools/source_export/pins/objects")
```

## Rebuild from a compressed export

Set ARCHIVE to the generated full.c.gz. Supply the trusted checkout's tools/source_files.c with its adjacent process_runtime/release.h and no full.c beside it. Clang must find the reviewed full.c in WORK. Do not substitute a user-provided adapter. The two upstream C files, compiler and system libraries are part of the trusted build environment. The controller independently admits the generated object before linking.

```
cp -- "$ARCHIVE" "$WORK/full.c.gz"
cp -- "$ROOT/tools/source_export/pins/translations" "$WORK/translations"
(cd "$WORK" && "$CLI" run-app "$ROOT/tools/source_export/export.json" --no-cache \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root=. \
  --grant-process reader="$CLI" --grant-process linker=/usr/bin/ld \
  --grant-process protect_file=/usr/bin/chmod --grant-process link_file=/usr/bin/ln \
  --grant-process unpack=/usr/bin/prlimit --grant-process compiler=/usr/bin/clang \
  -- "$CLI" "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  "$ROOT/tools/source_files.c" <"$ROOT/tools/source_export/pins/objects")
```

The fixed prlimit request runs /usr/bin/gzip with a file size ceiling of 32,819,726 bytes. The [translation catalogue](pins/translations) selects binary64 with dispatch for rows 1–3, integer with dispatch for 4–6, and the older integer ABI for 7–14. Both catalogues are hashed and matched in full before use. The digest reader measures full.c after expansion, files.o before linking and .stage after GNU ld. The link uses the Fedora startup objects, libc and libm. The publication helper sets .stage to mode 0500 and hard links it exclusively to files. Both names refer to the same inode.

Each process is bounded to 300 seconds or less. The object controller needs neither Clang nor an unpacking grant. Trusted grants must be supplied exactly as shown. The caller owns the binding between the runner, digest application and library path.

## Check the catalogues

From the Compiler checkout run

```
"$CLI" run-app tools/source_export/controls.json --no-cache --library "$LIB" \
  --step-budget 128000000 --grant-fs fs_root=tools/source_export/pins
```

The control reads both catalogues, checks row identity and rejects corrupted, truncated and cross-catalogue values. See the [live links, full rebuilds and consumer replay](../../evidence/convergence/scale/retire/README.md).
