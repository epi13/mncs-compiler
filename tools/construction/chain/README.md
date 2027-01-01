# Construct the checkout compiler from two lowered groups

Generate both inputs using [standalone lowering](../portable/README.md) or the earlier [registration](../registration/README.md) and [function lowering](../bodies/README.md) route. See the [full checkout replay](../../../evidence/convergence/scale/README.md) for the GCC measurements and remaining bootstrap requirements.

Run the [unit controller’s chain entry](../unit/chain.json) in a fresh private directory containing only generated p1 and p5 matching the [independent lowering](../../../evidence/convergence/wave/c11/bridge.md). The controller generates the other nine groups, measures all eleven, assembles C, checks its digest, invokes GCC and validates the executable. It returns the existing 202-byte stage receipt only on success. No intermediate copying or host grouping script is required.

## Invocation

Set ROOT to the compiler checkout, LIB to the Stdlib library directory, CLI to the Gen 10 runner, CACHE to a cache outside the private directory, and BUILD to the completed reconstruction. All five paths must be absolute and trusted. The process provider must support the runner and /usr/bin/gcc. Use real regular files, no other writers or links, and run in the same private directory granted by fs_root. Keep the reviewed input files and the runner, descriptor and source paths immutable during the run.

```
"$CLI" run-app "$ROOT/tools/construction/unit/chain.json" --cache-dir "$CACHE" \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process reader="$CLI" --grant-process compiler=/usr/bin/gcc \
  --grant-sha256 inputs=p1 --grant-sha256 inputs=p5 \
  --grant-sha256 inputs="$BUILD/third/compiler.json" --grant-sha256 inputs="$BUILD/proof.json" \
  --grant-sha256 inputs=/usr/bin/gcc -- "$CLI" \
  "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  "$ROOT/tools/construction/chain/prepare.json" "$ROOT/src" \
  "$ROOT/tools/construction/chain/measure.json" \
  <"$ROOT/evidence/convergence/successor/construction/retained.row"
```

The supervisor grants SHA-256 measurements of the two actual files, the original compiler artifact, reconstruction proof and GCC. As in the original unit path, the supervisor must bind the measurements to the same files and tools that the application uses. The controller checks this ordered vector and the stage row before any writes.

The first preparation child reads p5 and writes p3. The second reads p1 and writes p0, p2, p4, r0 through r3 and s0. Each child receives a fresh execution budget, the two source measurements, and filesystem authority only for the working directory. The same [group producers](../groups/README.md) also retain their separate single-file entry points.

The measurement child returns the runner's eleven actual digest grants in manifest order. The parent combines these with the compiler, proof and tool measurements. GCC uses the same 448-byte verification as the original [fourteen-grant application](../unit/README.md). LLVM uses 480 bytes. Neither generator supplies its own digest. The parent admits the ordered vector, inventory and signature before assembly. Existing C and ELF outputs are always remeasured.

## Alternate LLVM build

Use an independent private directory with only p1 and p5. Keep this work separate from GCC stages because both paths use the same local filenames. The llvm10 receipt identifies a separate control executable. The same stage proof and artifact grants apply. Check that Clang resolves the measured /usr/bin/ld.lld before running. This path assumes immutable system headers, libraries, compiler configuration, tool resolution and process provider.

```
"$CLI" run-app "$ROOT/tools/construction/unit/llvm.json" --no-cache \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process reader="$CLI" --grant-process compiler=/usr/bin/clang \
  --grant-sha256 inputs=p1 --grant-sha256 inputs=p5 \
  --grant-sha256 inputs="$BUILD/third/compiler.json" --grant-sha256 inputs="$BUILD/proof.json" \
  --grant-sha256 inputs=/usr/bin/clang --grant-sha256 inputs=/usr/bin/ld.lld -- "$CLI" \
  "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  "$ROOT/tools/construction/chain/prepare.json" "$ROOT/src" \
  "$ROOT/tools/construction/chain/measure.json" \
  <"$ROOT/evidence/convergence/sprint/llvm/llvm.row"
```

Require a zero exit and exact [LLVM receipt](../../../evidence/convergence/sprint/llvm/llvm.row). The [LLVM manifest](../../../evidence/convergence/sprint/llvm/inputs.sha256) covers fifteen measurements. This route uses Clang C11 at O0 with LLD, compiler-rt, no unwind library and libm. The driver runs with PATH=/usr/bin. Changes to the target, tools or output require new review. Do not use this executable as the retained GCC compiler.

## Resuming either build

A completed group directory can resume at assembly. A directory with those groups and a valid C file can resume at GCC. A full directory revalidates all outputs. After a failed preparation, partial assembly, digest rejection or interruption, start with only the original two files in a fresh private directory. Never publish partial output. A new layout, ABI or toolchain requires renewed review. See the [qualification and failure controls](../../../evidence/convergence/advance/c11/README.md).
