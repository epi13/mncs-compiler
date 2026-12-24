#!/usr/bin/env python3
"""Bind Gen 8 qualification receipts to the verified compiler identity."""
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
E=ROOT/"evidence"
ART="3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"
GEN="gen8_839a18e71119"
FILES={
 "fixed_point":"stage2-gen8-839a18e71119-fixed-point-20261224.json",
 "core_conformance":"gen8-core-conformance-15-20261224.json",
 "baseline_expansion":"gen8-baseline-expansion-precheck-20261224.json",
 "ecosystem_expansion":"phase3-gen8-ecosystem-expansion-20261224.json",
 "crypto_regression":"gen8-crypto-helper-regression-20261224.json",
 "diagnostics":"gen8-diagnostic-recovery-precheck-20261224.json",
 "non_vm_c11":"gen8-non-vm-c11-qualification-20261224.json",
 "native_fixed_point":"gen8-native-compiler-fixed-point-20261224.json",
 "native_payload_parity":"gen8-native-payload-parity-20261224.json",
 "ssa_regressions":"gen8-ssa-regression-suite-20261224.json",
 "sequence_focused":"gen8-sequence-replace-focused-20261224.json",
 "rollback":"gen8-opt-in-rollback-verification-20261224.json",
 "inventory":"ecosystem-production-inventory-20261220.json"}
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()
def main():
    paths={k:E/v for k,v in FILES.items()}
    d={k:json.loads(p.read_text()) for k,p in paths.items()}
    fp=d["fixed_point"]
    assert fp["status"]=="passed" and fp["existing_generation"]["artifact_sha256"]==ART
    assert fp["rebuilt_generation"]["artifact_sha256"]==ART and fp["layer_comparison"]["fixed_point_reached"]
    for k in ("core_conformance","baseline_expansion","diagnostics"):
        assert d[k]["compiler_under_test"]["artifact_sha256"]==ART,k
    for k in ("ecosystem_expansion","crypto_regression","non_vm_c11"):
        assert d[k]["compiler_artifact_sha256"]==ART,k
    assert d["native_fixed_point"]["input_artifact_sha256"]==ART
    assert d["native_payload_parity"]["vm_artifact_sha256"]==ART
    assert d["rollback"]["new_generation_artifact_sha256"]==ART
    assert d["core_conformance"]["summary"]["total_cases"]==15 and not d["core_conformance"]["summary"]["discrepancies"]
    assert d["diagnostics"]["summary"]["promotion_gate_satisfied"]
    assert d["non_vm_c11"]["qualification_status"]=="PASS"
    assert d["native_fixed_point"]["passed"] and d["native_payload_parity"]["passed"]
    assert d["ssa_regressions"]["passed"] and d["sequence_focused"]["passed"] and d["rollback"]["all_checks_passed"]
    base,eco,supp=d["baseline_expansion"],d["ecosystem_expansion"],d["crypto_regression"]
    assert not base["genuine_compiler_discrepancies"] and not base["hosted_compiler_runtime_traps"]
    assert eco["summary"]["parity_or_admission_failures"]==0 and eco["summary"]["hosted_compiler_runtime_traps"]==0
    assert supp["summary"]["targets_passed"]==1 and not supp["summary"]["parity_or_admission_failures"]
    inv=d["inventory"]["production_module_records"]
    flat=lambda m:{x for xs in m.values() for x in xs}
    modules=(flat(base["behaviorally_verified_modules_by_repository"]) |
        flat(eco["verified_modules_by_repository"]) | flat(supp["verified_modules_by_repository"]))
    assert modules <= set(inv) and len(inv)==478
    byrepo=defaultdict(list)
    for mod in sorted(modules): byrepo[inv[mod]["repository"]].append(mod)
    prev=json.loads((E/"phase3-gen7-production-qualification-20261221.json").read_text())
    old=set(prev["corrected_ecosystem_inventory_coverage"]["verified_module_names"])
    hist=flat(d["inventory"]["historical_120_cohort"]["modules_by_repository"])
    entries={r["module"]+"::"+r["function"] for r in base["results"] if r["status"]=="behaviorally_verified" and r["module"] in inv}
    for part in (eco,supp):
        entries.update(r["module"]+"::"+r["function"] for r in part["results"] if r["verdict"]=="PASS")
    refs={k:{"path":str(p.relative_to(ROOT)),"sha256":sha(p)} for k,p in paths.items()}
    feature={(r["module"],r["function"]):r.get("feature","unclassified_refusal")
        for r in prev["unsupported_language_features"]}
    feature[("mncs.crypto.sig","verify_status")]="imported_nominal_call_type_mismatch_CP0033"
    refusals=[dict(r,feature=feature.get((r["module"],r["function"]),"unclassified_refusal"))
        for r in eco["results"] if r["verdict"]!="PASS"]
    summary={"core_conformance_passed":15,"core_conformance_total":15,
        "baseline_expansion_passed":base["summary"]["targets_behaviorally_verified_in_campaign"],
        "baseline_expansion_total":base["summary"]["targets_attempted_in_campaign"],
        "ecosystem_expansion_passed":eco["summary"]["targets_passed"],
        "ecosystem_expansion_total":eco["summary"]["candidates_attempted"],
        "supplemental_crypto_cases_passed":supp["summary"]["behavioral_cases_passed"],
        "cumulative_behaviorally_verified_modules":len(modules),
        "cumulative_behaviorally_verified_percent":round(100*len(modules)/len(inv),2),
        "verified_repositories_count":len(byrepo),"distinct_behaviorally_verified_entrypoints":len(entries),
        "ecosystem_behavioral_cases_passed":eco["summary"]["behavioral_cases_passed"],
        "gen7_verified_modules_retained":len(old & modules),"gen7_regressions":len(old-modules),
        "modules_gained_vs_gen7":sorted(modules-old),"genuine_compiler_discrepancies":0,
        "hosted_compiler_runtime_traps":0,"resource_and_infrastructure_failures":0,
        "diagnostic_and_recovery_controls_verified":d["diagnostics"]["summary"]["verified_controls_count"],
        "non_vm_backends_qualified":d["non_vm_c11"]["summary"]["qualified_backends_count"],
        "opt_in_rollback_all_checks_passed":True}
    out={"schema_version":"mncs.compiler.phase3-production-qualification/2",
        "observed_at":datetime.now(timezone.utc).isoformat(),"generation":GEN,
        "qualification_passed":True,"evidence_accounting_policy":"strict_generation_bound_zero_historical_inheritance",
        "compiler_under_test":{"generation":GEN,"artifact_sha256":ART,
            "artifact_id":fp["existing_generation"]["artifact_id"],
            "manifest_sha256":"839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e",
            "fixed_point_receipt":refs["fixed_point"]},
        "precheck_binding":"Pre-fixed-point reports executed the exact SHA-256 subsequently verified by the fixed-point receipt.",
        "component_receipts":refs,"summary":summary,
        "qualification_accounting":{"genuine_discrepancies":0,"hosted_compiler_runtime_traps":0,
            "parity_or_admission_failures":0,"resource_and_infrastructure_failures":0,
            "diagnostic_and_recovery_controls_verified":d["diagnostics"]["summary"]["verified_controls_count"],
            "unsupported_language_feature_refusals":len(refusals)},
        "historical_120_cohort_coverage":{"denominator_modules":len(hist),
            "behaviorally_verified_modules":len(modules & hist),
            "behaviorally_verified_percent":round(100*len(modules & hist)/len(hist),2)},
        "corrected_ecosystem_inventory_coverage":{"denominator_modules":len(inv),
            "behaviorally_verified_modules":len(modules),"behaviorally_verified_percent":round(100*len(modules)/len(inv),2),
            "verified_repositories_count":len(byrepo),"verified_by_repository":dict(byrepo),
            "verified_module_names":sorted(modules)},
        "compiler_refusals":refusals,"skipped_candidates":eco["summary"]["candidates_skipped_before_compile"],
        "canonical_compiler_promotion_claimed":False}
    qual=E/"phase3-gen8-production-qualification-20261224.json"
    qual.write_text(json.dumps(out,indent=2)+"\n")
    matrix=E/"SELF-HOST-MATRIX.json"
    m=json.loads(matrix.read_text())
    key="phase3_gen8_qualification_20261224"
    assert key not in m
    m[key]={"kind":"phase3-gen8-production-qualification","generation":GEN,
        "selected_compiler_artifact_sha256":ART,"selected_compiler_artifact_id":fp["existing_generation"]["artifact_id"],
        "coverage":summary,"component_receipts":refs,"evidence_artifact":str(qual.relative_to(ROOT)),
        "evidence_sha256":sha(qual),"canonical_compiler_promotion_claimed":False}
    m["production_family_parity"]={"campaign_key":key,"evidence_artifact":str(qual.relative_to(ROOT)),"evidence_sha256":sha(qual)}
    dr=refs["diagnostics"]
    m["diagnostic_and_recovery_qualification"]={"generation":GEN,
        "verified_controls_count":summary["diagnostic_and_recovery_controls_verified"],
        "total_controls":d["diagnostics"]["summary"]["total_controls"],
        "exact_span_matches":d["diagnostics"]["summary"]["exact_span_matches"],"promotion_gate_satisfied":True,
        "evidence_artifact":dr["path"],"evidence_sha256":dr["sha256"]}
    nv=refs["non_vm_c11"]; ns=d["non_vm_c11"]["summary"]
    m["non_vm_backend_qualification"]={"generation":GEN,"backend_id":d["non_vm_c11"]["backend_id"],
        "qualified_backends_count":ns["qualified_backends_count"],"targets_passed":ns["applications_passed"],
        "cases_passed":ns["behavioral_cases_passed"],"compiler_flag_sanitizer_matrix_passed":ns["compiler_flag_sanitizer_matrix_passed"],
        "native_compiler_milestones_passed":"gen8_native_fixed_point","evidence_artifact":nv["path"],"evidence_sha256":nv["sha256"]}
    matrix.write_text(json.dumps(m,indent=2)+"\n")
    print(json.dumps(summary,indent=2))
if __name__=="__main__":
    main()
