#!/usr/bin/env python3
"""Focused regression tests proving that stale, incomplete, cross-generation,
unadmitted, untampered, or substituted evidence cannot inflate production
qualification coverage in tools/family_production_expansion.py.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import family_production_expansion as fpe  # noqa: E402


class FamilyProductionExpansionAccountingTest(unittest.TestCase):
    def _make_workspace_module(self, td: Path, mod_name: str, body: str) -> tuple[Path, dict[str, Path], str]:
        mod_file = td / "mncs-example" / "src" / "sample.mncs"
        mod_file.parent.mkdir(parents=True, exist_ok=True)
        mod_file.write_text(body, encoding="utf-8")
        mod_index = {mod_name: mod_file}
        sources = [(mod_file.name, mod_file, mod_file.read_bytes())]
        closure_sha = fpe.compute_source_closure_sha256(sources, workspace_root=td)
        return mod_file, mod_index, closure_sha

    def _valid_entry(self, mod_name: str, closure_sha: str) -> dict:
        return {
            "id": "sample-target",
            "module": mod_name,
            "repository": "mncs-example",
            "function": "run",
            "target_callable": f"mncs:0.2:function:{mod_name}::run",
            "qualification_tier": "operational",
            "compiler_generation": "gen4_test",
            "compiler_artifact_sha256": "a" * 64,
            "provenance_verified": True,
            "canonical_vm_sha256": "b" * 64,
            "stage0_revision": "6a3f6907",
            "admitted": True,
            "tampered_refused": True,
            "cases_passed": 4,
            "total_cases": 4,
            "corpus_digest": fpe.compute_corpus_digest(["c1", "c2", "c3", "c4"], f"mncs:0.2:function:{mod_name}::run"),
            "source_closure_sha256": closure_sha,
            "artifact_sha256": "c" * 64,
        }

    def test_no_hardcoded_prior_verified_modules_in_driver(self) -> None:
        src = (ROOT / "tools" / "family_production_expansion.py").read_text(encoding="utf-8")
        self.assertNotIn("prior_verified_modules", src)

    def test_valid_same_generation_entry_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            _, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            entry = self._valid_entry("mncs.example.v1", closure_sha)
            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[entry],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
            )
            self.assertEqual(rej, [])
            self.assertIn("mncs.example.v1", acc)

    def test_cross_generation_and_substituted_artifact_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            _, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            e_gen = self._valid_entry("mncs.example.v1", closure_sha)
            e_gen["compiler_generation"] = "gen3_17e820c"
            e_art = self._valid_entry("mncs.example.v1", closure_sha)
            e_art["compiler_artifact_sha256"] = "9" * 64
            e_prov = self._valid_entry("mncs.example.v1", closure_sha)
            e_prov["provenance_verified"] = False

            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[e_gen, e_art, e_prov],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
            )
            self.assertEqual(acc, {})
            self.assertEqual(len(rej), 3)
            self.assertIn("cross_generation_mismatch", rej[0]["reasons"])
            self.assertIn("cross_generation_artifact_mismatch", rej[1]["reasons"])
            self.assertIn("unverified_provenance", rej[2]["reasons"])

    def test_stale_source_closure_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            mod_file, mod_index, old_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            entry = self._valid_entry("mncs.example.v1", old_sha)
            # Mutate the source file on disk -> old closure SHA becomes stale!
            mod_file.write_text("mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 2; }\n", encoding="utf-8")
            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[entry],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
            )
            self.assertEqual(acc, {})
            self.assertEqual(len(rej), 1)
            self.assertIn("stale_source_closure", rej[0]["reasons"])

    def test_incomplete_unadmitted_untampered_vm_and_oracle_mismatch_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            _, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            bad_cases = []
            for mutate, expected_reason in [
                (lambda e: e.update({"admitted": False}), "missing_admission"),
                (lambda e: e.update({"tampered_refused": False}), "missing_tamper_refusal"),
                (lambda e: e.update({"cases_passed": 3, "total_cases": 4}), "incomplete_or_empty_behavioral_cases"),
                (lambda e: e.update({"cases_passed": 0, "total_cases": 0}), "incomplete_or_empty_behavioral_cases"),
                (lambda e: e.update({"canonical_vm_sha256": "f" * 64}), "vm_identity_mismatch"),
                (lambda e: e.update({"stage0_revision": "deadbeef"}), "oracle_identity_mismatch"),
                (lambda e: e.update({"corpus_digest": ""}), "missing_corpus_digest"),
            ]:
                e = self._valid_entry("mncs.example.v1", closure_sha)
                mutate(e)
                bad_cases.append((e, expected_reason))

            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[e for e, _ in bad_cases],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
            )
            self.assertEqual(acc, {})
            self.assertEqual(len(rej), len(bad_cases))
            for idx, (_, expected_reason) in enumerate(bad_cases):
                self.assertIn(expected_reason, rej[idx]["reasons"])

    def test_extract_conformance_receipt_filters_verdicts_and_detects_stale_files(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            mod_file, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            rel = str(mod_file.relative_to(td))
            fsha = hashlib.sha256(mod_file.read_bytes()).hexdigest()
            receipt = {
                "compiler_under_test": {
                    "generation": "gen4_test",
                    "artifact_sha256": "a" * 64,
                    "provenance_verified": True,
                },
                "canonical_vm": {"sha256": "b" * 64},
                "locked_stage0_oracles": {"project_oracle": {"revision": "6a3f6907"}},
                "cases": {
                    "pos-pass": {
                        "repository": "mncs-example",
                        "target_callable": "mncs:0.2:function:mncs.example.v1::run",
                        "verdict": "COMPILER_PASS_MATCHES_STAGE0",
                        "phases": {"vm_admission": "passed"},
                        "generated_application": {"tampered_refused": True, "artifact_sha256": "c" * 64},
                        "vm_execution": {"cases_passed": 3, "total_cases": 3, "expected_cases": 3},
                        "sources": [{"source_id": "sample.mncs", "workspace_relative_path": rel, "sha256": fsha}],
                        "source_closure_sha256": closure_sha,
                    },
                    "neg-match": {
                        "repository": "mncs-example",
                        "target_callable": "mncs:0.2:function:mncs.example.neg::bad",
                        "verdict": "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE",
                        "verdict_detail": {"matched_diagnostic": {"kind": "ProofFailed"}},
                    },
                    "crashed": {
                        "repository": "mncs-example",
                        "target_callable": "mncs:0.2:function:mncs.example.crash::boom",
                        "verdict": "COMPILER_VM_CRASH",
                    },
                },
            }
            rp = td / "receipt.json"
            rp.write_text(json.dumps(receipt), encoding="utf-8")
            beh, neg = fpe.extract_conformance_receipt_evidence(rp, workspace_root=td)
            self.assertEqual(len(beh), 1)
            self.assertEqual(len(neg), 1)
            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=beh,
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
            )
            self.assertEqual(rej, [])
            self.assertIn("mncs.example.v1", acc)

    def test_altered_case_arguments_under_unchanged_case_names_invalidates_corpus_digest(self) -> None:
        tc = "mncs:0.2:function:mncs.example.v1::run"
        cases_v1 = [
            ("case_a", [fpe._i64(1), fpe._i64(2)]),
            ("case_b", [fpe._bseq(b"alpha")]),
        ]
        cases_v2 = [
            ("case_a", [fpe._i64(1), fpe._i64(999)]),  # Same name, different wire arg!
            ("case_b", [fpe._bseq(b"alpha")]),
        ]
        d1 = fpe.compute_corpus_digest(cases_v1, tc)
        d2 = fpe.compute_corpus_digest(cases_v2, tc)
        self.assertNotEqual(d1, d2)

        # Also changing comparison semantics or generator_id must change digest
        d3 = fpe.compute_corpus_digest(cases_v1, tc, comparison_semantics="structural_only")
        self.assertNotEqual(d1, d3)

        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            _, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            entry = self._valid_entry("mncs.example.v1", closure_sha)
            entry["corpus_digest"] = d1
            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[entry],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
                expected_corpus_digests={tc: d2},
            )
            self.assertEqual(acc, {})
            self.assertEqual(len(rej), 1)
            self.assertIn("corpus_digest_mismatch", rej[0]["reasons"])

    def test_ephemeral_tmp_evidence_path_rejected_when_durable_required(self) -> None:
        with tempfile.TemporaryDirectory() as td_s:
            td = Path(td_s)
            _, mod_index, closure_sha = self._make_workspace_module(
                td, "mncs.example.v1", "mncs 0.14;\nmodule mncs.example.v1;\nfn run() -> (r: i64) { return 1; }\n"
            )
            entry = self._valid_entry("mncs.example.v1", closure_sha)
            entry["evidence_source"] = "/tmp/gen4-core-conformance-15.json"
            acc, rej = fpe.validate_and_merge_external_evidence(
                external_entries=[entry],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
                require_durable_evidence_path=True,
            )
            self.assertEqual(acc, {})
            self.assertEqual(len(rej), 1)
            self.assertIn("ephemeral_evidence_path", rej[0]["reasons"])

            # Durable repo-relative evidence path is accepted
            entry["evidence_source"] = "evidence/gen4-core-conformance-15-20261216.json"
            acc2, rej2 = fpe.validate_and_merge_external_evidence(
                external_entries=[entry],
                expected_compiler_generation="gen4_test",
                expected_compiler_artifact_sha256="a" * 64,
                expected_canonical_vm_sha256="b" * 64,
                expected_stage0_revision="6a3f6907",
                module_index=mod_index,
                workspace_root=td,
                require_durable_evidence_path=True,
            )
            self.assertEqual(rej2, [])
            self.assertIn("mncs.example.v1", acc2)

    def test_no_hardcoded_covered_modules_in_family_production_parity(self) -> None:
        src = (ROOT / "tools" / "family_production_parity.py").read_text(encoding="utf-8")
        self.assertNotIn("covered_modules =", src)
        self.assertNotIn("attempted_discrepancy_modules =", src)


if __name__ == "__main__":
    unittest.main()
