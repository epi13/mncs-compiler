# Native source transport for raw compilers

Use the application with a reviewed --sources --raw compiler and its independently approved SHA-256. This is the variable-length source ABI. The [offline exporter](../offline_image/README.md) uses a different snapshot ABI. The raw command supports both MNCSVM01 (vm) and MNCSFP01 (fp). It returns the payload digest and a newline on success.

Stage source bytes as 00, 01, ... 63 in dependency order in a new private directory, without links or concurrent writers. Supply the original basenames as arguments in that order. A key is its two-digit ordinal, underscore, and basename. The name limit is 253 bytes, the target limit 512. Each file must be nonempty and at most 1 MiB. The entire closure must fit 4,096 pages of 1,024 bytes and the execution budget. A page starts afresh at each file boundary.

Use absolute paths for ROOT (Compiler), STD (Stdlib library) and EXE (raw compiler). Set PIN from a reviewed build receipt. Bind the same immutable executable to both grants and the first argument. The working directory must be the exact filesystem grant. With native_chain.mncs staged as 00, run

```
mncs-gen10 run-app "$ROOT/tools/raw_source/app.json" --no-cache \
  --library "$ROOT/src" --library "$STD" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process process_capability="$EXE" \
  --grant-process link_file=/usr/bin/ln --grant-sha256 producer="$EXE" -- \
  "$EXE" "$PIN" vm mncs:0.2:function:mncs.compiler.live.native_chain::reuse native_chain.mncs
```

The controller stages request q, asks the compiler for r and checks the profile, length and payload digest in MNCS. It links r exclusively to image with /usr/bin/ln -T. Treat both names as immutable aliases and consume image only after successful exit. A refused profile or digest cannot reach the link. If interrupted, discard the directory. The controller checks the requested compiler identity, not the semantics of an arbitrary supplied binary. No shell or Python runs on this path. Process and filesystem capabilities and the Gen 10 application runner remain necessary.

Run controls.json with the same libraries and budget but no grants or arguments. It checks both signatures, their interchange, payload and seal corruption and size boundaries. See the [differential results](../../evidence/convergence/advance/raw/README.md).
