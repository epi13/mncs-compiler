#!/usr/bin/env python3
"""Focused unit tests for generalized compiler succession and ambient capacity pressure."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import compiler_succession as succ  # noqa: E402


def test_module_capacity_pressure_levels() -> None:
    cap = succ.compute_module_capacity_pressure([
        {"source_id": "00_small.mncs", "bytes": 4096, "pages": 4},
        {"source_id": "01_warn.mncs", "bytes": 900 * 1024, "pages": 900},
        {"source_id": "02_decl.mncs", "bytes": 987 * 1024, "pages": 987},
    ])
    assert cap["total_pages"] == 1891, cap
    assert cap["highest_pressure_module"]["source_id"] == "02_decl.mncs", cap
    assert cap["highest_pressure_module"]["pressure_level"] == "critical", cap
    assert cap["highest_pressure_module"]["headroom_pages"] == 37, cap
    assert len(cap["warnings"]) == 2, cap

    exc = succ.compute_module_capacity_pressure([
        {"source_id": "00_huge.mncs", "bytes": 1025 * 1024, "pages": 1025},
    ])
    assert exc["highest_pressure_module"]["pressure_level"] == "exceeded", exc


def test_checkpoint_key_binds_all_inputs() -> None:
    k1 = succ.build_checkpoint_key(
        producer_artifact_sha256="p1",
        producer_artifact_id="id1",
        manifest_sha256="m1",
        target_callable="fn1",
        canonical_vm_sha256="vm1",
        specialization="<4096,1024>",
        sealing_compiler_revision="rev1",
        stage0_revision="s0",
    )
    assert len(k1) == 8, k1
    for field in (
        "producer_artifact_sha256",
        "producer_artifact_id",
        "compiler_source_manifest_sha256",
        "target_callable",
        "canonical_vm_sha256",
        "specialization",
        "sealing_compiler_revision",
        "locked_stage0_revision",
    ):
        assert field in k1, field


def test_resolve_parent_rejects_wrong_sha() -> None:
    import compiler_generations as cg
    try:
        succ.resolve_parent_generation(
            parent_generation="corrected_successor_a08ad74",
            expected_parent_sha256="0" * 64,
        )
    except (AssertionError, cg.GenerationVerificationError) as exc:
        assert "disagrees" in str(exc) or "mismatch" in str(exc), str(exc)
    else:
        raise AssertionError("expected SHA-256 mismatch to raise GenerationVerificationError")


def test_ambient_bootstrap_status_surfaces_capacity_and_latest_gen() -> None:
    bs = compiler_diagnosis.load_bootstrap_status(ROOT)
    assert "latest_verified_self_hosted_generation" in bs, bs.keys()
    assert bs["latest_verified_self_hosted_generation"]["digest_verified"] is True
    assert "module_capacity_pressure" in bs, bs.keys()
    mp = bs["module_capacity_pressure"]
    assert mp["highest_pressure_module"]["module_file"] == "src/compiler/decl.mncs", mp
    assert mp["highest_pressure_module"]["pressure_level"] == "ok", mp
    assert mp["highest_pressure_module"]["headroom_pages"] >= 200, mp
    assert mp["warnings"] == [], mp
    assert "current_development_source_identity" in bs
    assert "remaining_canonical_promotion_requirements" in bs
    import promotion_readiness
    evaluated = promotion_readiness.evaluate_promotion_readiness(checkout=ROOT)
    blockers = [gate["gate"] for gate in evaluated["gates"] if not gate["passed"]]
    assert "explicit_governance_approval" in blockers
    assert bs["remaining_canonical_promotion_requirements"] == blockers
    assert bs["promotion_readiness"]["blocking_gate_count"] == len(blockers)
    assert bs["promotion_readiness"]["eligible_for_canonical_promotion"] == evaluated["promotion_eligible"]
    assert not bs["promotion_readiness"]["canonical_compiler_promotion_claimed"]


def main() -> int:
    test_module_capacity_pressure_levels()
    test_checkpoint_key_binds_all_inputs()
    test_resolve_parent_rejects_wrong_sha()
    test_ambient_bootstrap_status_surfaces_capacity_and_latest_gen()
    print("test_compiler_succession: ALL 4 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
