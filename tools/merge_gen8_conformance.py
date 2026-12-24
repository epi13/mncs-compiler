#!/usr/bin/env python3
"""Join independently executed Gen 8 conformance slices after fixed-point verification."""
import hashlib
import json
from pathlib import Path
import compiler_generations as cg

ROOT = Path(__file__).resolve().parent.parent
GEN = "gen8_839a18e71119"
SHA = "3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"
ORDER = ["doctor-healthy-pair-bare-use","cli-outcome","lang-cre1-combine",
    "lang-cre1-non-exhaustive","vm-batch-summary","vm-request-policy","cli-token",
    "cli-schema","cli-parse","cli-render","cli-dispatch","env-doctor-unavailable",
    "test-compile-verdict","ls-status-query","debug-diagnostic-coherence"]

def main():
    paths = [ROOT / "evidence/gen8-core-conformance-initial-4-20261224.json",
             ROOT / "evidence/gen8-core-conformance-remaining-11-20261224.json"]
    parts = [json.loads(p.read_text()) for p in paths]
    verified = cg.resolve_compiler_generation(GEN, checkout=ROOT, verify_vm_admission=True)
    assert verified["artifact_sha256"] == SHA and verified["generation"] == GEN
    for p in parts:
        assert p["compiler_under_test"]["artifact_sha256"] == SHA
        assert not p["summary"]["discrepancies"]
    for key in ("schema_version","compiler_revision","canonical_vm","family_repository_revisions"):
        assert parts[0][key] == parts[1][key], key
    cases = {}
    for p in parts:
        assert not (set(cases) & set(p["cases"]))
        cases.update(p["cases"])
    assert set(cases) == set(ORDER)
    positive = [x for p in parts for x in p["summary"]["positive_pass_matches_stage0"]]
    negative = [x for p in parts for x in p["summary"]["negative_refusal_matches_stage0"]]
    assert set(positive) | set(negative) == set(ORDER)
    out = dict(parts[0])
    out["compiler_under_test"] = verified
    out["cases"] = {k:cases[k] for k in ORDER}
    out["summary"] = {"total_cases":len(ORDER),
        "positive_pass_matches_stage0":[x for x in ORDER if x in positive],
        "negative_refusal_matches_stage0":[x for x in ORDER if x in negative],"discrepancies":[]}
    oracles = {}
    for p in parts:
        for key,value in p["locked_stage0_oracles"].items():
            if value is not None:
                assert key not in oracles or oracles[key] == value, key
                oracles[key] = value
    out["locked_stage0_oracles"] = oracles
    out["total_wall_seconds"] = round(sum(float(p["total_wall_seconds"]) for p in parts),3)
    out["slice_provenance"] = [{"path":str(p.relative_to(ROOT)),
        "sha256":hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths]
    out["verification_binding"] = "Both slices executed the exact artifact subsequently verified by the fixed-point receipt."
    dest = ROOT / "evidence/gen8-core-conformance-15-20261224.json"
    dest.write_text(json.dumps(out, indent=2)+"\n")
    print(dest)

if __name__ == "__main__":
    main()
