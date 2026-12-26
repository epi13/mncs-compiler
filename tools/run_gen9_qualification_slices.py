"""Run existing qualification suites with the pinned experimental Gen 9 candidate."""
import argparse
from pathlib import Path
from unittest.mock import patch
import compiler_generations as cg

ROOT = Path(__file__).resolve().parent.parent
GEN = "experimental_gen9_b54e6748bacb"
SHA = "cdcfe4ca20add9075f3c7f35e8da7e2b6f4deadb6de91ca1d99d4bac36925b1e"
DIR = ROOT / ".build/gen9-native-b54e6748bacb"
ART = DIR / "stage1.artifact.json"
original_resolver = cg.resolve_compiler_generation

def candidate_resolver(generation="latest", **kwargs):
    if generation not in (GEN, "development_candidate"):
        return original_resolver(generation, **kwargs)
    return original_resolver(generation="latest", compiler_artifact_path=ART,
        expected_artifact_sha256=SHA,
        compiler_role=GEN, development_candidate=True,
        checkout=kwargs.get("checkout", ROOT), verify_vm_admission=True)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=("baseline", "diagnostics", "rollback"))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with patch.object(cg, "resolve_compiler_generation", candidate_resolver):
        if a.suite == "baseline":
            import family_production_expansion as fam
            refs = [DIR / "core.json",
                    DIR / "rest.json"]
            fam.run_expansion_campaign(generation=GEN, conformance_receipt_paths=refs, output_path=a.output)
        elif a.suite == "diagnostics":
            import run_diagnostic_recovery_suite as diag
            report = diag.run_diagnostic_recovery_suite(generation=GEN, workers=2, output_path=a.output)
            if not report["summary"]["promotion_gate_satisfied"]:
                return 1
        else:
            import verify_opt_in_rollback as rollback
            return rollback.main(["--generation",GEN,"--rollback-generation","gen8_839a18e71119","--output",str(a.output)])
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
