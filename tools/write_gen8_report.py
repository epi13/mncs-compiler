#!/usr/bin/env python3
"""Write the Gen 8 engineering report from verified receipts."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
E=ROOT/"evidence"
def load(name): return json.loads((E/name).read_text())
def main():
    fp=load("stage2-gen8-839a18e71119-fixed-point-20261224.json")
    q=load("phase3-gen8-production-qualification-20261224.json")
    ready=load("gen8-promotion-readiness-20261224.json")
    ops=load("gen8-operational-evidence-20261224.json")
    m=load("SELF-HOST-MATRIX.json")["stage2_gen8_839a18e71119_fixed_point_20261224"]
    assert fp["status"]=="passed" and q["qualification_passed"]
    s=q["summary"]; perf=m["self_rebuild_performance_vs_parent"]
    before=m["build1_from_parent"]; after=fp["rebuilt_generation"]["generation_vm"]
    step_change=-perf["same_manifest_step_reduction_pct"]
    wall_change=-perf["same_manifest_wall_reduction_pct"]
    cov=q["corrected_ecosystem_inventory_coverage"]
    doc=f"""# Generation 8 compiler

Generation `{q["generation"]}` is an opt-in, verified fixed-point compiler.
The frozen compiler source manifest is
`{m["compiler_source_manifest_sha256"]}`; the sealed VM artifact is
`{q["compiler_under_test"]["artifact_sha256"]}`.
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

The {m["module_count"]}-module, {m["total_pages"]}-page closure rebuilt to
identical wire results, return digest, sealed bytes, artifact ID and inventory.
The standalone C11 compiler also reached a native fixed point; its executable
payload matches the VM artifact. Its lowering references differ, so its
sealed artifact identity differs. The
[native parity receipt](../evidence/gen8-native-payload-parity-20261224.json)
records the field comparison.

On the same Gen8 closure, the Gen7 producer used {before["steps"]:,} VM
steps and {before["execution_wall_seconds"]:.2f} seconds; the Gen8 producer
used {after["steps"]:,} steps and {after["execution_wall_seconds"]:.2f}
seconds. On this same closure, Gen8 used {step_change:+.3f}% VM steps and
{wall_change:+.3f}% elapsed time relative to Gen7 (positive values are higher).
These wall times are observations on this host. The
[resource receipt](../evidence/gen8-operational-evidence-20261224.json)
records host pressure and the VM's peak RSS.

## Production qualification

Core conformance: {s["core_conformance_passed"]}/{s["core_conformance_total"]}.
Baseline: {s["baseline_expansion_passed"]}/{s["baseline_expansion_total"]}.
Ecosystem: {s["ecosystem_expansion_passed"]}/{s["ecosystem_expansion_total"]}
targets and {s["ecosystem_behavioral_cases_passed"]} behavior cases passed.
The supplemental crypto helper passed {s["supplemental_crypto_cases_passed"]}
cases. The union contains {cov["behaviorally_verified_modules"]}/
{cov["denominator_modules"]} production modules ({cov["behaviorally_verified_percent"]}%)
across {cov["verified_repositories_count"]} repositories, with
{s["gen7_verified_modules_retained"]} Gen7 modules retained and
{s["gen7_regressions"]} module regressions. All 17 diagnostic and recovery
controls, C11 qualification and opt-in rollback passed. See the qualification
receipt for the exact component digests.

## Limits and next generation

The {len(q["compiler_refusals"])} ecosystem compiler refusals remain open;
there were no hosted runtime traps or parity failures. The new
[crypto call pressure](../pressure/0033-imported-crypto-call-type-mismatch.md)
needs a focused type differential. Other limits include host effects and SIMD
types. The {q["skipped_candidates"]} candidates skipped before compilation
are not counted as verified.

Generation 9 can start from this fixed point and the retained artifact. The
[readiness assessment](../evidence/gen8-promotion-readiness-20261224.json)
reports {len(ready["gates"])-ready["blocking_gate_count"]}/{len(ready["gates"])}
canonical promotion gates; blocking gates: {", ".join(ready["blocking_gates"]) or "none"}.
Canonical Stage-0 authority remains in place.

## Restore and [verify the retained generations](../tools/gen8_integrity/README.md)

Follow the [native custody guide](../tools/custody/README.md) for both the
compiler artifact and Stage-0 corpus. Use a separate directory for each pair.

The archives and provenance are checked by SHA-256 before restoration. The
fixed-point receipt retains the original host paths; the resolver can also use
the repository-relative custody path. Reproducing a full VM fixed point is
expensive. The published receipt and restored artifact can be checked without
repeating the compilation.
"""
    path=ROOT/"docs/GENERATION-8.md"
    path.write_text(doc)
    print(path)
if __name__=="__main__": main()
