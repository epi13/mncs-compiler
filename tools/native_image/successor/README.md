# Paged source constructor

This directory owns the versioned implementation from 560a662. The
historical cold constructor still uses the parent directory. Keep their
module search roots disjoint. The new descriptor admits one source page
and returns a single page of at most 4096 bytes after independent image
pin verification. It exposes no filesystem or process grant.

Run from Compiler on the reviewed Fedora toolchain. Capture stdout in a
fresh file and check the exit status before consuming any bytes.

```
env -i PATH=/nonexistent HOME="$HOME" "$HOME/.local/bin/mncs-gen10" run-app \
  tools/native_image/successor/wide_source.json --no-cache \
  --library tools/native_image/successor --library src --library ../mncs-vm/src \
  --library ../mncs-stdlib/library --step-budget 100000000 -- \
  native_literal_gap.mncs mncs:0.2:function:mncs.compiler.live.native_literal_gap::literal_gap \
  35880900fdad5203e9db2255d24d24c8d5f125afcab606649d450aee508955f8 \
  <tests/fixtures/native_literal_gap.mncs >literal-gap.elf
```

Changing the leading 3 of the expected image digest to 4 must exit 4
with E on stderr and no stdout. An invalid hex pair must exit 3 before
construction. The compiler's flat exit still refuses oversized results.
The independent historical pin tests cover the original closure only.
