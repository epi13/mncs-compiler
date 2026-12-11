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


def main() -> int:
    test_exact_negative_refusal_passes()
    test_wrong_span_cannot_pass_negative()
    test_wrong_category_or_source_cannot_pass_negative()
    test_budget_exhausted_vm_cannot_pass_negative()
    test_crashed_vm_cannot_pass_negative()
    test_admission_failure_recorded_separately()
    print("test_stage2_family_conformance: ALL 6 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
