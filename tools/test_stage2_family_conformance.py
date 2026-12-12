#!/usr/bin/env python3
"""Focused unit tests for strict conformance verdict classification."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import run_stage2_family_conformance as conf  # noqa: E402


EXPECTED_CRE1_NEG = conf.EXPECTED_NEGATIVE_DIAGNOSTICS["lang-cre1-non-exhaustive"]


def test_exact_negative_refusal_passes() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=False,
        project_diagnostics=[{
            "kind": "ProofFailed",
            "source_id": "00_cre1_non_exhaustive.mncs",
            "start": 208,
            "end": 290,
        }],
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE", verdict


def test_wrong_span_cannot_pass_negative() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=False,
        project_diagnostics=[{
            "kind": "ProofFailed",
            "source_id": "00_cre1_non_exhaustive.mncs",
            "start": 100,
            "end": 120,
        }],
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict == "COMPILER_NEGATIVE_DIAGNOSTIC_MISMATCH", verdict


def test_wrong_category_or_source_cannot_pass_negative() -> None:
    verdict1, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=False,
        project_diagnostics=[{
            "kind": "ParseFailed",
            "source_id": "00_cre1_non_exhaustive.mncs",
            "start": 208,
            "end": 290,
        }],
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict1 == "COMPILER_NEGATIVE_DIAGNOSTIC_MISMATCH", verdict1

    verdict2, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=False,
        project_diagnostics=[{
            "kind": "ProofFailed",
            "source_id": "wrong_file.mncs",
            "start": 208,
            "end": 290,
        }],
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict2 == "COMPILER_NEGATIVE_DIAGNOSTIC_MISMATCH", verdict2


def test_budget_exhausted_vm_cannot_pass_negative() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=False,
        vm_outcome="budget_exhausted",
        emitted_ok=False,
        project_diagnostics=[{
            "kind": "ProofFailed",
            "source_id": "00_cre1_non_exhaustive.mncs",
            "start": 208,
            "end": 290,
        }],
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict == "COMPILER_VM_BUDGET_EXHAUSTED", verdict


def test_crashed_vm_cannot_pass_negative() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=False,
        vm_crashed=True,
        vm_outcome=None,
        emitted_ok=False,
        expected_negative=EXPECTED_CRE1_NEG,
    )
    assert verdict == "COMPILER_VM_CRASH", verdict


def test_admission_failure_recorded_separately() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=False,
        app_exec_passed=None,
    )
    assert verdict == "GENERATED_APP_ADMISSION_REFUSED", verdict


def test_missing_admission_cannot_pass_positive() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=None,
        app_exec_passed=True,
        expected_exec_cases=6,
        executed_exec_cases=6,
    )
    assert verdict == "GENERATED_APP_ADMISSION_MISSING", verdict


def test_missing_execution_cannot_pass_positive() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=True,
        app_exec_passed=None,
        expected_exec_cases=6,
        executed_exec_cases=6,
    )
    assert verdict == "GENERATED_APP_EXECUTION_MISSING", verdict


def test_empty_corpus_cannot_pass_positive() -> None:
    for exp, obs in ((0, 0), (6, 0), (None, 0), (6, None)):
        verdict, _ = conf.classify_case_outcome(
            stage0_valid=True,
            vm_crashed=False,
            vm_outcome="completed",
            emitted_ok=True,
            app_admitted=True,
            app_exec_passed=True,
            expected_exec_cases=exp,
            executed_exec_cases=obs,
        )
        assert verdict == "GENERATED_APP_EMPTY_CORPUS", (exp, obs, verdict)


def test_incomplete_corpus_cannot_pass_positive() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=True,
        app_exec_passed=True,
        expected_exec_cases=9,
        executed_exec_cases=8,
    )
    assert verdict == "GENERATED_APP_INCOMPLETE_CORPUS", verdict


def test_execution_mismatch_cannot_pass_positive() -> None:
    verdict, _ = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=True,
        app_exec_passed=False,
        expected_exec_cases=6,
        executed_exec_cases=6,
    )
    assert verdict == "GENERATED_APP_EXECUTION_MISMATCH", verdict


def test_affirmative_positive_pass_requires_all_evidence() -> None:
    verdict, detail = conf.classify_case_outcome(
        stage0_valid=True,
        vm_crashed=False,
        vm_outcome="completed",
        emitted_ok=True,
        app_admitted=True,
        app_exec_passed=True,
        expected_exec_cases=6,
        executed_exec_cases=6,
    )
    assert verdict == "COMPILER_PASS_MATCHES_STAGE0", verdict
    assert detail["executed_exec_cases"] == 6


def test_missing_expected_negative_diagnostic_cannot_pass() -> None:
    for bad_expected in (None, {}, {"kind": "ProofFailed", "source_id": "a.mncs"}):
        verdict, _ = conf.classify_case_outcome(
            stage0_valid=False,
            vm_crashed=False,
            vm_outcome="completed",
            emitted_ok=False,
            project_diagnostics=[{
                "kind": "ProofFailed",
                "source_id": "a.mncs",
                "start": 10,
                "end": 20,
            }],
            expected_negative=bad_expected,
        )
        assert verdict == "COMPILER_NEGATIVE_EXPECTED_DIAGNOSTIC_MISSING", (bad_expected, verdict)


def test_build_refusal_diagnosis_surfaces_attribution_and_span() -> None:
    diag = conf.build_refusal_diagnosis(
        compiler_info={
            "compiler_role": "corrected_successor",
            "artifact_sha256": "707a6f58202719d8246727551623217a468128cd25153053598d79b5d4fdfbae",
            "artifact_id": "sha256:ff48f05a",
        },
        target_callable="mncs:0.2:function:mncs.cli.app.v1::dispatch",
        vm_outcome="completed",
        usage={"steps": 1000, "max_memory_cells": 500},
        emit_detail={"phase": 1, "error_code": 1},
        proj_diag={
            "vm_outcome": "completed",
            "resource_exhaustion": None,
            "diagnostics": [
                {"kind": "ProofFailed", "source_id": "07_app.mncs", "start": 4089, "end": 4099, "snippet": "OptionKind"},
            ],
        },
        known_correction={"id": "unqualified_imported_unit_enum_variant", "requires_successor_rebuild": True},
    )
    assert diag["compiler_generation"] == "corrected_successor", diag
    assert diag["compiler_artifact_sha256"].startswith("707a6f58"), diag
    assert diag["failing_callable"] == "mncs:0.2:function:mncs.cli.app.v1::dispatch", diag
    assert diag["declaring_module"] == "mncs.cli.app.v1", diag
    assert diag["earliest_failing_phase_code"] == 1, diag
    assert diag["source_location"]["source_id"] == "07_app.mncs", diag
    assert diag["source_location"]["snippet"] == "OptionKind", diag
    assert diag["requires_successor_rebuild"] is True, diag
    assert diag["resource_exhaustion"] is None, diag

    exh = conf.build_refusal_diagnosis(
        compiler_info={"compiler_role": "corrected_successor", "artifact_sha256": "abc"},
        target_callable="mncs:0.2:function:mncs.vm.request_policy.v1::resolve_request_policy_for_workload",
        vm_outcome="completed",
        usage={"steps": 1000},
        emit_detail={"phase": 1},
        proj_diag={
            "vm_outcome": "budget_exhausted",
            "resource_exhaustion": {"dimension": "steps", "step_budget": 500_000_000},
            "diagnostics": [],
        },
    )
    assert exh["resource_exhaustion"] is not None, exh
    assert exh["resource_exhaustion"]["dimension"] == "steps", exh


def main() -> int:
    test_exact_negative_refusal_passes()
    test_wrong_span_cannot_pass_negative()
    test_wrong_category_or_source_cannot_pass_negative()
    test_budget_exhausted_vm_cannot_pass_negative()
    test_crashed_vm_cannot_pass_negative()
    test_admission_failure_recorded_separately()
    test_missing_admission_cannot_pass_positive()
    test_missing_execution_cannot_pass_positive()
    test_empty_corpus_cannot_pass_positive()
    test_incomplete_corpus_cannot_pass_positive()
    test_execution_mismatch_cannot_pass_positive()
    test_affirmative_positive_pass_requires_all_evidence()
    test_missing_expected_negative_diagnostic_cannot_pass()
    test_build_refusal_diagnosis_surfaces_attribution_and_span()
    print("test_stage2_family_conformance: ALL 14 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
