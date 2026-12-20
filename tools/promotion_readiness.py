#!/usr/bin/env python3
"""Machine-readable canonical compiler promotion readiness evaluation.

Mirrors the machine-native semantic law in
`src/compiler/qualification_policy.mncs::evaluate_promotion_readiness` and
evaluates every explicit gate required before canonical compiler promotion
may ever be claimed. Preserves `canonical_compiler_promotion_claimed: false`
until all technical and governance gates pass with executable evidence.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import compiler_succession  # noqa: E402
import ecosystem_inventory  # noqa: E402

PROMOTION_SCHEMA = "mncs.compiler.canonical-promotion-readiness/1"

DEFAULT_CRITERIA = {
    "min_verified_fixed_point_generations": 2,
    "min_ecosystem_coverage_bps": 7500,  # 75.00% of corrected ecosystem production modules
    "max_genuine_discrepancies": 0,
    "max_hosted_runtime_traps": 0,
    "required_non_vm_backends_qualified": 1,
    "min_diagnostic_and_recovery_controls": 10,
    "max_allowed_module_page_percent": 85.0,
    "max_allowed_total_page_percent": 85.0,
    "max_allowed_step_budget_percent": 85.0,
    "require_safe_opt_in_and_rollback": True,
    "require_explicit_governance_approval": True,
}


def evaluate_promotion_readiness(
    *,
    checkout: Path = ROOT,
    qualification_receipt: Path | None = None,
    diagnostic_receipt: Path | None = None,
    non_vm_backend_receipt: Path | None = None,
    non_vm_backends_qualified: int | None = None,
    rollback_verified: bool = True,
    governance_approved: bool = False,
) -> dict[str, Any]:
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    latest = compiler_generations.resolve_compiler_generation("latest", checkout=checkout, verify_vm_admission=False)
    all_gens = compiler_generations.load_verified_generation_catalog(checkout=checkout)
    eco = ecosystem_inventory.discover_ecosystem_inventory(ws)
    eco_denom = int(eco["summary"]["distinct_production_modules"])

    # Measure current live compiler source closure capacity pressure
    closure = compiler_succession.freeze_compiler_closure()
    cap = closure["capacity_pressure"]
    max_mod = cap["highest_pressure_module"]
    max_mod_pct = float(max_mod["utilization_pct"]) if max_mod else 0.0
    total_page_pct = float(cap["total_utilization_pct"])

    matrix = json.loads((checkout / "evidence/SELF-HOST-MATRIX.json").read_text(encoding="utf-8"))

    # Load qualification metrics if provided or discover authoritative latest from matrix
    qual_doc: dict[str, Any] = {}
    if qualification_receipt is not None and qualification_receipt.is_file():
        qual_doc = json.loads(qualification_receipt.read_text(encoding="utf-8"))
    else:
        candidates: list[str] = []
        pfp = matrix.get("production_family_parity") or {}
        if pfp.get("evidence_artifact"):
            candidates.append(str(pfp["evidence_artifact"]))
        if pfp.get("campaign_key"):
            ck_obj = matrix.get(pfp["campaign_key"]) or {}
            if ck_obj.get("evidence_artifact"):
                candidates.append(str(ck_obj["evidence_artifact"]))
        for key in (
            "gen6_production_qualification",
            "phase3_gen5_qualification_20261219",
            "gen5_production_qualification",
            "gen4_production_qualification_superseding_20261216",
            "gen4_production_qualification_20261216",
        ):
            rec_rel = (matrix.get(key) or {}).get("receipt") or (matrix.get(key) or {}).get("evidence_artifact")
            if rec_rel:
                candidates.append(str(rec_rel))
        for rec_rel in candidates:
            if (checkout / rec_rel).is_file():
                qual_doc = json.loads((checkout / rec_rel).read_text(encoding="utf-8"))
                qualification_receipt = checkout / rec_rel
                break

    qsum = qual_doc.get("summary") or {}
    qacc = qual_doc.get("qualification_accounting") or {}
    eco_cov = qual_doc.get("corrected_ecosystem_inventory_coverage") or {}
    eco_verified = int(
        eco_cov.get("behaviorally_verified_modules")
        or qsum.get("cumulative_behaviorally_verified_modules")
        or 0
    )
    cov_bps = int((eco_verified * 10000) // eco_denom) if eco_denom > 0 else 0
    discrepancies = int(qacc.get("genuine_discrepancies", qsum.get("genuine_compiler_discrepancies", 0)))
    traps = int(qacc.get("hosted_compiler_runtime_traps", qsum.get("hosted_compiler_runtime_traps", 0)))
    diag_controls = int(
        qacc.get("diagnostic_and_recovery_controls_verified", qsum.get("negative_and_diagnostic_controls_verified", 0))
    )

    # Optional dedicated diagnostic & recovery qualification receipt
    if diagnostic_receipt is None:
        dr_rel = (matrix.get("diagnostic_and_recovery_qualification") or {}).get("evidence_artifact")
        if dr_rel and (checkout / dr_rel).is_file():
            diagnostic_receipt = checkout / dr_rel
    if diagnostic_receipt is not None and diagnostic_receipt.is_file():
        diag_doc = json.loads(diagnostic_receipt.read_text(encoding="utf-8"))
        diag_controls = max(
            diag_controls,
            int((diag_doc.get("summary") or {}).get("verified_controls_count") or 0),
        )

    # Optional non-VM backend qualification receipt
    if non_vm_backend_receipt is None:
        nv_rel = (matrix.get("non_vm_backend_qualification") or {}).get("evidence_artifact")
        if nv_rel and (checkout / nv_rel).is_file():
            non_vm_backend_receipt = checkout / nv_rel
    if non_vm_backends_qualified is None:
        if non_vm_backend_receipt is not None and non_vm_backend_receipt.is_file():
            non_vm_doc = json.loads(non_vm_backend_receipt.read_text(encoding="utf-8"))
            non_vm_backends_qualified = int(
                (non_vm_doc.get("summary") or {}).get("qualified_backends_count") or 0
            )
        else:
            non_vm_backends_qualified = 0

    # Check latest fixed-point self-rebuild step headroom
    fp_steps = None
    fp_step_pct = None
    fp_rec_rel = (latest.get("fixed_point_receipt") or {}).get("path")
    if fp_rec_rel and (checkout / fp_rec_rel).is_file():
        fp_doc = json.loads((checkout / fp_rec_rel).read_text(encoding="utf-8"))
        for candidate in (
            ((fp_doc.get("rebuilt_generation") or {}).get("generation_vm") or {}).get("steps"),
            (fp_doc.get("self_rebuild_fixed_point") or {}).get("steps"),
            (fp_doc.get("build2_self_rebuild") or {}).get("steps"),
            ((fp_doc.get("fixed_point") or {}).get("run2_resources") or {}).get("steps"),
        ):
            if isinstance(candidate, int) and candidate > 0:
                fp_steps = candidate
                fp_step_pct = round(100.0 * candidate / 100_000_000_000, 2)
                break

    gates: list[dict[str, Any]] = [
        {
            "gate": "fixed_point_reproducibility",
            "required": f"byte-identical fixed point verified across >= {DEFAULT_CRITERIA['min_verified_fixed_point_generations']} generations",
            "observed": {
                "latest_generation": latest["generation"],
                "provenance_verified": latest["provenance_verified"],
                "verified_generations_count": len(all_gens),
            },
            "passed": bool(latest["provenance_verified"]) and len(all_gens) >= DEFAULT_CRITERIA["min_verified_fixed_point_generations"],
        },
        {
            "gate": "production_ecosystem_coverage",
            "required": f">= {DEFAULT_CRITERIA['min_ecosystem_coverage_bps'] / 100:.2f}% ({DEFAULT_CRITERIA['min_ecosystem_coverage_bps']} bps) of corrected ecosystem production modules",
            "observed": {
                "verified_modules": eco_verified,
                "ecosystem_denominator": eco_denom,
                "coverage_bps": cov_bps,
                "coverage_pct": round(cov_bps / 100.0, 2),
            },
            "passed": cov_bps >= DEFAULT_CRITERIA["min_ecosystem_coverage_bps"],
        },
        {
            "gate": "zero_discrepancies_and_runtime_traps",
            "required": "0 genuine discrepancies and 0 hosted compiler runtime traps in qualification corpus",
            "observed": {
                "qualification_evidence_present": bool(qual_doc),
                "genuine_discrepancies": discrepancies,
                "hosted_runtime_traps": traps,
            },
            "passed": bool(qual_doc)
            and discrepancies <= DEFAULT_CRITERIA["max_genuine_discrepancies"]
            and traps <= DEFAULT_CRITERIA["max_hosted_runtime_traps"],
        },
        {
            "gate": "non_vm_backend_qualification",
            "required": f">= {DEFAULT_CRITERIA['required_non_vm_backends_qualified']} non-VM backend qualified with parity evidence",
            "observed": {"non_vm_backends_qualified": non_vm_backends_qualified},
            "passed": non_vm_backends_qualified >= DEFAULT_CRITERIA["required_non_vm_backends_qualified"],
        },
        {
            "gate": "diagnostic_and_recovery_coverage",
            "required": f">= {DEFAULT_CRITERIA['min_diagnostic_and_recovery_controls']} negative/diagnostic/recovery controls with exact span parity",
            "observed": {"diagnostic_controls_verified": diag_controls},
            "passed": diag_controls >= DEFAULT_CRITERIA["min_diagnostic_and_recovery_controls"],
        },
        {
            "gate": "module_capacity_and_resource_headroom",
            "required": (
                f"max module <= {DEFAULT_CRITERIA['max_allowed_module_page_percent']}% of 1024 pages, "
                f"total <= {DEFAULT_CRITERIA['max_allowed_total_page_percent']}% of 4096 pages, "
                f"self-rebuild steps <= {DEFAULT_CRITERIA['max_allowed_step_budget_percent']}% of 100B"
            ),
            "observed": {
                "highest_module": max_mod["source_id"] if max_mod else None,
                "highest_module_pages": max_mod["pages"] if max_mod else None,
                "highest_module_pct": max_mod_pct,
                "total_pages": cap["total_pages"],
                "total_page_pct": total_page_pct,
                "latest_self_rebuild_steps": fp_steps,
                "latest_self_rebuild_step_pct": fp_step_pct,
            },
            "passed": (
                max_mod_pct <= DEFAULT_CRITERIA["max_allowed_module_page_percent"]
                and total_page_pct <= DEFAULT_CRITERIA["max_allowed_total_page_percent"]
                and (fp_step_pct is None or fp_step_pct <= DEFAULT_CRITERIA["max_allowed_step_budget_percent"])
            ),
        },
        {
            "gate": "safe_opt_in_and_rollback",
            "required": "opt-in self-hosted comparison preserves independent Stage-0 authority and clean rollback",
            "observed": {"rollback_verified": rollback_verified},
            "passed": bool(rollback_verified),
        },
        {
            "gate": "explicit_governance_approval",
            "required": "explicit human/family governance approval for canonical compiler promotion",
            "observed": {"governance_approved": governance_approved},
            "passed": bool(governance_approved),
        },
    ]

    blocking_gates = [g["gate"] for g in gates if not g["passed"]]
    return {
        "schema_version": PROMOTION_SCHEMA,
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "policy_module": "mncs.compiler.qualification_policy.v1::evaluate_promotion_readiness",
        "canonical_compiler_promotion_claimed": False,
        "promotion_eligible": len(blocking_gates) == 0,
        "blocking_gate_count": len(blocking_gates),
        "blocking_gates": blocking_gates,
        "criteria": DEFAULT_CRITERIA,
        "evaluated_generation": latest["generation"],
        "qualification_receipt": (
            str(qualification_receipt.relative_to(checkout))
            if qualification_receipt is not None and qualification_receipt.is_relative_to(checkout)
            else (str(qualification_receipt) if qualification_receipt is not None else None)
        ),
        "ecosystem_inventory_sha256": eco["inventory_sha256"],
        "gates": gates,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--qualification-receipt", type=Path, default=None)
    ap.add_argument("--non-vm-backends", type=int, default=None)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    doc = evaluate_promotion_readiness(
        qualification_receipt=args.qualification_receipt,
        non_vm_backends_qualified=args.non_vm_backends,
    )
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "evaluated_generation": doc["evaluated_generation"],
        "canonical_compiler_promotion_claimed": doc["canonical_compiler_promotion_claimed"],
        "promotion_eligible": doc["promotion_eligible"],
        "blocking_gate_count": doc["blocking_gate_count"],
        "blocking_gates": doc["blocking_gates"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
