#!/usr/bin/env python3
"""Run existing Gen 8 qualification suites while the VM fixed point is pending.

The resolver explicitly selects a development candidate by digest. Reports keep
that status; promotion requires a separate verified fixed-point binding.
"""
import argparse
from pathlib import Path
from unittest.mock import patch
import compiler_generations as cg

ROOT = Path(__file__).resolve().parent.parent
GEN = "gen8_839a18e71119"
SHA = "3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"
DIR = ROOT / ".build/artifact-custody/compiler-succession/gen-839a18e71119-from-93a3e0c68825"
ART = DIR / "vm_emit_4096_1024_gen_839a18e71119.artifact.json"
PROV = DIR / "vm_emit_4096_1024_gen_839a18e71119.artifact.provenance.json"
original_resolver = cg.resolve_compiler_generation

def candidate_resolver(generation="latest", **kwargs):
    if generation != GEN:
        return original_resolver(generation, **kwargs)
    return original_resolver(generation="latest", compiler_artifact_path=ART,
        compiler_provenance_path=PROV, expected_artifact_sha256=SHA,
        compiler_role=GEN+"_pre_fixed_point", development_candidate=True,
        checkout=kwargs.get("checkout", ROOT), verify_vm_admission=True)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=("baseline", "diagnostics", "rollback"))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with patch.object(cg, "resolve_compiler_generation", candidate_resolver):
        if a.suite == "baseline":
            import family_production_expansion as fam
            refs = [ROOT / "evidence/gen8-core-conformance-initial-4-20261224.json",
                    ROOT / "evidence/gen8-core-conformance-remaining-11-20261224.json"]
            fam.run_expansion_campaign(generation=GEN, conformance_receipt_paths=refs, output_path=a.output)
        elif a.suite == "diagnostics":
            import run_diagnostic_recovery_suite as diag
            report = diag.run_diagnostic_recovery_suite(generation=GEN, workers=2, output_path=a.output)
            if not report["summary"]["promotion_gate_satisfied"]:
                return 1
        else:
            import verify_opt_in_rollback as rollback
            return rollback.main(["--generation",GEN,"--rollback-generation","gen7_e16b2a4","--output",str(a.output)])
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
