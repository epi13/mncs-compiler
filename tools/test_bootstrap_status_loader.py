#!/usr/bin/env python3
"""Focused tests for compiler_diagnosis.load_bootstrap_status() authoritative fixed-point loading."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402


def _write_matrix_fixture(tmp: Path, matrix: dict, receipt_rel: str | None = None, receipt_bytes: bytes | None = None) -> Path:
    ev_dir = tmp / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    (ev_dir / "SELF-HOST-MATRIX.json").write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")
    if receipt_rel is not None and receipt_bytes is not None:
        rpath = tmp / receipt_rel
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_bytes(receipt_bytes)
    return tmp


def test_live_checkout_reports_verified_fixed_point() -> None:
    status = compiler_diagnosis.load_bootstrap_status(ROOT)
    assert status["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT", status
    assert status["stage1_claimed"] is True, status
    assert status["stage2_claimed"] is True, status
    assert status["canonical_compiler_promotion_claimed"] is False, status
    assert status["compiler_runtime_specialization"] == [4096, 1024], status
    assert status["hosted_callable"] == "mncs.compiler.vm_emit.v1::compile_and_emit_project_vm_callable<4096,1024>", status
    assert status["self_host_matrix"]["latest_campaign_key"] == "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point", status
    assert status["self_host_matrix"]["selection_source"] == "authoritative_bootstrap_campaign", status
    assert status["supporting_evidence"]["present"] is True, status
    assert status["supporting_evidence"]["digest_verified"] is True, status
    assert status["supporting_evidence"]["status"] == "verified", status
    assert status["missing_rebuild_evidence"] == [], status
    gens = status.get("verified_fixed_point_generations", [])
    assert len(gens) == 4, gens
    assert gens[0]["campaign_key"] == "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point"
    assert gens[0]["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT"
    assert gens[0]["digest_verified"] is True
    assert gens[1]["campaign_key"] == "vm_hosted_vm_emit_4096_corrected_successor_fixed_point"
    assert gens[1]["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT"
    assert gens[1]["digest_verified"] is True
    assert gens[1]["canonical_compiler_promotion_claimed"] is False
    assert gens[2]["campaign_key"] == "stage2_gen3_17e820c_fixed_point_and_parity_20261214"
    assert gens[2]["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT"
    assert gens[2]["digest_verified"] is True
    assert gens[2]["canonical_compiler_promotion_claimed"] is False
    assert len(gens[2]["corrections_incorporated"]) == 5
    assert gens[3]["campaign_key"] == "stage2_gen4_b5b93b4_fixed_point_20261216"
    assert gens[3]["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT"
    assert gens[3]["digest_verified"] is True
    assert gens[3]["canonical_compiler_promotion_claimed"] is False
    assert len(gens[3]["corrections_incorporated"]) == 9
    pf = status.get("production_family_parity")
    assert isinstance(pf, dict), status
    assert pf["digest_verified"] is True, pf
    assert pf["selected_conformance_generation"] == "gen4_b5b93b4", pf
    assert pf["canonical_compiler_promotion_claimed"] is False, pf
    assert "vm-batch-summary" in pf["coverage"], pf
    assert "vm-request-policy" in pf["coverage"], pf
    assert "debug-diagnostic-coherence" in pf["coverage"], pf


def test_missing_receipt_degrades_safely() -> None:
    with tempfile.TemporaryDirectory(prefix="mncs_boot_missing_") as td:
        tmp = Path(td)
        receipt_rel = "evidence/fixed-point-receipt.json"
        matrix = {
            "authoritative_bootstrap_campaign": {
                "campaign_key": "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point",
                "evidence_artifact": receipt_rel,
                "evidence_sha256": "a" * 64,
            },
            "current_campaign_stage1_compiler_self_consumption_20261129": {
                "stage1_to_stage2_rebuild": "UNKNOWN",
                "stage1_claimed": False,
                "stage2_claimed": False,
            },
            "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point": {
                "stage1_to_stage2_rebuild": "PASS_BYTE_IDENTICAL_FIXED_POINT",
                "stage1_claimed": True,
                "stage2_claimed": True,
                "canonical_compiler_promotion_claimed": False,
                "compiler_runtime_specialization": [4096, 1024],
                "evidence_artifact": receipt_rel,
                "evidence_sha256": "a" * 64,
            },
        }
        _write_matrix_fixture(tmp, matrix)
        status = compiler_diagnosis.load_bootstrap_status(tmp)
        assert status["stage1_to_stage2_rebuild"] == "UNVERIFIED_RECEIPT_MISSING", status
        assert status["stage1_claimed"] is False, status
        assert status["stage2_claimed"] is False, status
        assert status["canonical_compiler_promotion_claimed"] is False, status
        assert status["supporting_evidence"]["present"] is False, status
        assert status["supporting_evidence"]["digest_verified"] is False, status
        assert status["supporting_evidence"]["status"] == "missing", status
        assert len(status["missing_rebuild_evidence"]) == 3, status


def test_mismatched_receipt_digest_degrades_safely() -> None:
    with tempfile.TemporaryDirectory(prefix="mncs_boot_mismatch_") as td:
        tmp = Path(td)
        receipt_rel = "evidence/fixed-point-receipt.json"
        receipt_bytes = b'{"status": "passed", "tampered": true}\n'
        matrix = {
            "authoritative_bootstrap_campaign": {
                "campaign_key": "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point",
                "evidence_artifact": receipt_rel,
                "evidence_sha256": "b" * 64,
            },
            "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point": {
                "stage1_to_stage2_rebuild": "PASS_BYTE_IDENTICAL_FIXED_POINT",
                "stage1_claimed": True,
                "stage2_claimed": True,
                "canonical_compiler_promotion_claimed": False,
                "compiler_runtime_specialization": [4096, 1024],
                "evidence_artifact": receipt_rel,
                "evidence_sha256": "b" * 64,
            },
        }
        _write_matrix_fixture(tmp, matrix, receipt_rel, receipt_bytes)
        status = compiler_diagnosis.load_bootstrap_status(tmp)
        assert status["stage1_to_stage2_rebuild"] == "UNVERIFIED_RECEIPT_DIGEST_MISMATCH", status
        assert status["stage1_claimed"] is False, status
        assert status["stage2_claimed"] is False, status
        assert status["supporting_evidence"]["present"] is True, status
        assert status["supporting_evidence"]["digest_verified"] is False, status
        assert status["supporting_evidence"]["status"] == "digest_mismatch", status
        assert len(status["missing_rebuild_evidence"]) == 3, status


def test_later_unrelated_campaign_preserves_authoritative_fixed_point() -> None:
    with tempfile.TemporaryDirectory(prefix="mncs_boot_later_") as td:
        tmp = Path(td)
        receipt_rel = "evidence/fixed-point-receipt.json"
        receipt_bytes = b'{"status": "passed", "fixed_point": true}\n'
        receipt_sha = hashlib.sha256(receipt_bytes).hexdigest()
        matrix = {
            "authoritative_bootstrap_campaign": {
                "campaign_key": "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point",
                "evidence_artifact": receipt_rel,
                "evidence_sha256": receipt_sha,
            },
            "current_campaign_stage1_compiler_self_consumption_20261129": {
                "stage1_to_stage2_rebuild": "UNKNOWN",
                "stage1_claimed": False,
                "stage2_claimed": False,
            },
            "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point": {
                "stage1_to_stage2_rebuild": "PASS_BYTE_IDENTICAL_FIXED_POINT",
                "stage1_claimed": True,
                "stage2_claimed": True,
                "canonical_compiler_promotion_claimed": False,
                "compiler_runtime_specialization": [4096, 1024],
                "evidence_artifact": receipt_rel,
                "evidence_sha256": receipt_sha,
            },
            "current_campaign_unrelated_experiment_20261215": {
                "stage1_to_stage2_rebuild": "UNKNOWN",
                "stage1_claimed": False,
                "stage2_claimed": False,
            },
            "vm_hosted_unrelated_conformance_20261215": {
                "stage1_to_stage2_rebuild": "UNKNOWN",
                "stage1_claimed": False,
                "stage2_claimed": False,
            },
        }
        _write_matrix_fixture(tmp, matrix, receipt_rel, receipt_bytes)
        status = compiler_diagnosis.load_bootstrap_status(tmp)
        assert status["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT", status
        assert status["stage1_claimed"] is True, status
        assert status["stage2_claimed"] is True, status
        assert status["canonical_compiler_promotion_claimed"] is False, status
        assert status["self_host_matrix"]["latest_campaign_key"] == "vm_hosted_vm_emit_4096_stage1_and_stage2_fixed_point", status
        assert status["supporting_evidence"]["digest_verified"] is True, status
        assert status["missing_rebuild_evidence"] == [], status


def test_unchanged_reentry_reuses_without_compiler_rebuild() -> None:
    doc1 = compiler_diagnosis.evaluate_cached_diagnosis(ROOT)
    doc2 = compiler_diagnosis.evaluate_cached_diagnosis(ROOT)
    assert doc1["bootstrap_status"]["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT", doc1
    assert doc1["bootstrap_status"]["canonical_compiler_promotion_claimed"] is False, doc1
    assert doc1["measurements"]["heavyweight_compile_launched"] is False, doc1
    assert doc2["bootstrap_status"] == doc1["bootstrap_status"]
    assert doc2["measurements"]["heavyweight_compile_launched"] is False, doc2


def main() -> int:
    test_live_checkout_reports_verified_fixed_point()
    test_missing_receipt_degrades_safely()
    test_mismatched_receipt_digest_degrades_safely()
    test_later_unrelated_campaign_preserves_authoritative_fixed_point()
    test_unchanged_reentry_reuses_without_compiler_rebuild()
    print("test_bootstrap_status_loader: ALL 5 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
