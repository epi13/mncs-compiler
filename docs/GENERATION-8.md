# Generation 8 compiler

Generation `gen8_839a18e71119` is an opt-in, verified fixed-point compiler.
The frozen compiler source manifest is
`839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e`; the sealed VM artifact is
`3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f`.
The source and artifact are bound by the
[fixed-point receipt](../evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json)
and [qualification receipt](../evidence/phase3-gen8-production-qualification-20261224.json).

## Changes

The Value SSA instruction walks now cover the existing 8,192-value envelope
in bounded chunks. This admits the production UTF-8 validation target with
1,889 instructions in one block. The artifact codec accepts up to 9,000,000
expanded nodes while retaining its depth, reference, reachability and
expansion checks. The succession driver can recover a verified batch
checkpoint using the exact producer VM and batch digest.

## Verification

The 15-module, 2637-page closure rebuilt to
identical wire results, return digest, sealed bytes, artifact ID and inventory.
The standalone C11 compiler also reached a native fixed point; its executable
payload matches the VM artifact. Its lowering references differ, so its
sealed artifact identity differs. The
[native parity receipt](../evidence/gen8-native-payload-parity-20261224.json)
records the field comparison.

On the same Gen8 closure, the Gen7 producer used 51,205,315,455 VM
steps and 4791.33 seconds; the Gen8 producer
used 51,206,793,606 steps and 4959.81
seconds. On this same closure, Gen8 used +0.003% VM steps and
+3.516% elapsed time relative to Gen7 (positive values are higher).
These wall times are observations on this host. The
[resource receipt](../evidence/gen8-operational-evidence-20261224.json)
records host pressure and the VM's peak RSS.

## Production qualification

Core conformance: 15/15.
Baseline: 91/92.
Ecosystem: 374/387
targets and 1522 behavior cases passed.
The supplemental crypto helper passed 4
cases. The union contains 384/
478 production modules (80.33%)
across 44 repositories, with
383 Gen7 modules retained and
0 module regressions. All 17 diagnostic and recovery
controls, C11 qualification and opt-in rollback passed. See the qualification
receipt for the exact component digests.

## Limits and next generation

The 13 ecosystem compiler refusals remain open;
there were no hosted runtime traps or parity failures. The new
[crypto call pressure](../pressure/0033-imported-crypto-call-type-mismatch.md)
needs a focused type differential. Other limits include host effects and SIMD
types. The 91 candidates skipped before compilation
are not counted as verified.

Generation 9 can start from this fixed point and the retained artifact. The
[readiness assessment](../evidence/gen8-promotion-readiness-20261224.json)
reports 7/8
canonical promotion gates; blocking gates: explicit_governance_approval.
Canonical Stage-0 authority remains in place.

## Restore and [verify the retained generations](../tools/gen8_integrity/README.md)

Follow the [native custody guide](../tools/custody/README.md) for both the
compiler artifact and Stage-0 corpus. Use a separate directory for each pair.

The archives and provenance are checked by SHA-256 before restoration. The
fixed-point receipt retains the original host paths; the resolver can also use
the repository-relative custody path. Reproducing a full VM fixed point is
expensive. The published receipt and restored artifact can be checked without
repeating the compilation.
