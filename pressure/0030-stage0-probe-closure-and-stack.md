# CP-0030: Stage0 probe closure and worker stack constrain SSA validation

## Current status

The missing module closure is fixed in the Compiler's Stage0 probe. The large
SSA regression passes with a 16 MiB worker stack. The default Cranelift worker
stack remains smaller, so other large probes should use the same bounded
setting or receive a general backend-owned stack policy.

## Observations

The test probe's embedded compiler module list omitted decl_lex and
decl_prove, although current decl and flow import those modules. The probe
failed during elaboration with MNE173 before it could exercise SSA behavior.
tools/stage0-probe/src/main.rs now includes both modules in its source loader
and dependency closure; the regression module selection includes them as well.

After that fix, the 1,889-instruction fixture overflowed the Stage0 Cranelift
session thread at the default stack setting. Raising RUST_MIN_STACK to 16 MiB
made the full regression pass. This is a worker-stack constraint, not host
memory exhaustion: the lowest sampled available memory was about 14.7 GiB,
swap free remained above 5.2 GiB, and disk free remained about 79 GiB.

## Verification and follow-up

The Stage0 probe was rebuilt offline and its binary SHA-256 is recorded in the
Gen8 SSA evidence. The test harness now sets a bounded 16 MiB Rust worker stack
unless the caller supplies a value. Flow and SSA backend artifacts are cached,
so the final test run completed in 87.7 seconds with both artifacts hitting the
content-addressed cache.

See
[evidence/gen8-ssa-instruction-envelope-20261224.json](../evidence/gen8-ssa-instruction-envelope-20261224.json).
