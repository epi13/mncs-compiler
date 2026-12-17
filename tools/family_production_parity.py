#!/usr/bin/env python3
"""Workspace-wide MNCS production module inventory and differential parity
runners for previously uncovered production repositories:
- mncs-environment: mncs.environment.doctor_unavailable_classification_v1::classify_binding
- mncs-test: mncs.test.compile_verdict_v1::evaluate
- mncs-language-service: mncs.language_service.status_query.v1::summarize_obligations
- mncs-debug: mncs.debug.diagnostic_coherence::evaluate_failure
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import cli_production_parity as cli_prod  # noqa: E402
import compiler_diagnosis  # noqa: E402
import ecosystem_inventory  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import vm_production_parity as vm_prod  # noqa: E402

BATCH = decl_vm.batch
single_emit = BATCH.single_emit

# Preserved historical 8-repository / 120-module cohort globs for direct Generation 4
# comparison ONLY. The authoritative ecosystem denominator comes from
# `ecosystem_inventory.discover_ecosystem_inventory(ws)`.
PRODUCTION_REPO_GLOBS: dict[str, list[str]] = dict(ecosystem_inventory.HISTORICAL_120_REPO_GLOBS)

_MOD_RE = re.compile(r"^module\s+([^;]+);", re.MULTILINE)
_USE_RE = re.compile(r"^use\s+([^;]+);", re.MULTILINE)
_FN_RE = re.compile(r"^(?:pub\s+)?fn\s+([A-Za-z0-9_]+)\s*\(", re.MULTILINE)


def inventory_family_production_modules(ws: Path) -> dict[str, Any]:
    """Evidence-backed production module inventory across the MNCS ecosystem.

    Returns BOTH the corrected authoritative whole-ecosystem inventory (reconciling
    MNCS Environment workspace discovery, MNCS-Commons/repositories.json, per-repo
    `.mncs` manifests, and `git ls-files '*.mncs'`) AND the preserved historical
    8-repo / 120-module cohort for apples-to-apples historical comparison.

    Contains ZERO hardcoded coverage or discrepancy assumptions — qualification
    coverage must always be derived from generation-bound verification receipts.
    """
    eco = ecosystem_inventory.discover_ecosystem_inventory(ws)
    hist = eco["historical_120_cohort"]
    corr = eco["corrected_production_inventory"]

    per_repo_corrected: dict[str, dict[str, Any]] = {}
    for repo, count in sorted(corr["per_repository_counts"].items()):
        per_repo_corrected[repo] = {
            "total_modules": count,
            "modules": list(corr["modules_by_repository"].get(repo, [])),
        }

    per_repo_historical: dict[str, dict[str, Any]] = {}
    for repo, count in sorted(hist["per_repository_counts"].items()):
        per_repo_historical[repo] = {
            "total_modules": count,
            "modules": list(hist["modules_by_repository"].get(repo, [])),
        }

    return {
        "schema_version": eco["schema_version"],
        "inventory_sha256": eco["inventory_sha256"],
        "authorities_reconciled": eco["authorities_reconciled"],
        "total_production_modules": corr["distinct_production_modules"],
        "historical_120_cohort_total_modules": hist["total_modules"],
        "newly_discovered_beyond_historical_120": eco["summary"]["newly_discovered_production_modules_beyond_120"],
        "per_repository": per_repo_corrected,
        "historical_120_cohort": {
            "total_modules": hist["total_modules"],
            "per_repository": per_repo_historical,
            "modules_by_repository": hist["modules_by_repository"],
        },
        "corrected_ecosystem_inventory": {
            "total_distinct_production_modules": corr["distinct_production_modules"],
            "repositories_with_production_modules": eco["summary"]["repositories_with_production_modules"],
            "total_ecosystem_repositories_scanned": eco["summary"]["total_ecosystem_repositories_scanned"],
            "total_tracked_mncs_files": eco["summary"]["total_tracked_mncs_files"],
            "counts_by_category": eco["summary"]["counts_by_category"],
            "duplicate_module_identities_count": eco["summary"]["duplicate_module_identities_count"],
            "unresolved_files_count": eco["summary"]["unresolved_files_count"],
            "discovery_errors_count": eco["summary"]["discovery_errors_count"],
            "per_repository": per_repo_corrected,
        },
        "reconciliation_findings": eco["reconciliation_findings"],
        "modules_by_repository": corr["modules_by_repository"],
    }


def _bytes_seq(raw: bytes) -> dict[str, Any]:
    return vm_prod._seq_wire([vm_prod._byte_wire(b) for b in raw])


def _run_module_differential(
    *,
    module_name: str,
    function_name: str,
    source_file: Path,
    dep_modules: dict[str, Path],
    cases: list[tuple[str, list[dict[str, Any]]]],
    generated_artifact_path: Path,
    toolchain_identity_root: Path,
) -> dict[str, Any]:
    import os
    import subprocess
    import tempfile
    probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    probe_sha = compiler_diagnosis.file_sha256(probe_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    probe_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""

    # Build independent authoritative Stage-0 VM artifact via locked Stage-0 compile_application
    req = {
        "schema_version": "mncs.compiler.application-build-request/1",
        "target": "mncs-vm-0.1",
        "root_source_id": source_file.name,
        "root_source": source_file.read_text(encoding="utf-8"),
        "entry": {"module": module_name, "function": function_name},
        "modules": {k: v.read_text(encoding="utf-8") for k, v in dep_modules.items()},
        "capabilities": [],
        "effect_assumptions": [],
        "optimization_policy": "default",
        "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
    }
    env = dict(os.environ)
    env.pop("MNCS_PROBE_BACKEND", None)
    env.pop("MNCS_PROBE_COMPACT_RESPONSE", None)
    env["MNCS_PROBE_MODULES"] = ""
    env["MNCS_PROBE_EXECUTION_MODULES"] = ""
    env["MNCS_PROBE_GENERIC_SEEDS"] = "[]"
    env["MNCS_PROBE_CACHE_DIR"] = str(single_emit.CACHE_DIR)
    env["MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES"] = str(single_emit.MAX_AS_BYTES)
    env["MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT"] = str(toolchain_identity_root)
    wire = (
        json.dumps({"execution_status": True}) + "\n"
        + json.dumps({"compile_application": req}) + "\n"
    ).encode("utf-8")
    comp = subprocess.run([str(probe_bin)], cwd=ROOT, env=env, input=wire, capture_output=True, timeout=120, check=False)
    assert comp.returncode == 0, comp.stderr.decode("utf-8", errors="replace")[-800:]
    s0_resp = json.loads(comp.stdout.splitlines()[-1])
    assert s0_resp.get("status") == "verified", (module_name, function_name, s0_resp.get("status"), s0_resp.get("diagnostics"))
    s0_art_doc = s0_resp["artifact"]["value"]

    t0 = time.monotonic()
    case_results: list[dict[str, Any]] = []
    passed = 0
    with tempfile.TemporaryDirectory(prefix="mncs_s0_diff_") as td:
        s0_art_path = Path(td) / "stage0.artifact.json"
        s0_art_path.write_bytes(json.dumps(s0_art_doc, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        vm_s0 = hosted.VmSessionWithBudget(s0_art_path)
        vm_gen = hosted.VmSessionWithBudget(generated_artifact_path)
        try:
            for name, args in cases:
                r_s0 = vm_s0.call_with_budget(module_name, function_name, args, step_budget=2_000_000)
                assert r_s0["outcome"]["kind"] == "completed", (module_name, function_name, name, r_s0["outcome"])
                s0_sig = cli_prod._deep_wire_signature(r_s0["execution"]["returned"][0])

                r_gen = vm_gen.call_with_budget(module_name, function_name, args, step_budget=2_000_000)
                assert r_gen["outcome"]["kind"] == "completed", (module_name, function_name, name, r_gen["outcome"])
                vm_sig = cli_prod._deep_wire_signature(r_gen["execution"]["returned"][0])
                ok = vm_sig == s0_sig
                if ok:
                    passed += 1
                usage = r_gen.get("record", {}).get("usage", {})
                case_results.append({
                    "case": name,
                    "matches_locked_stage0": ok,
                    "steps": usage.get("steps"),
                    "max_memory_cells": usage.get("max_memory_cells"),
                    "mismatch": None if ok else {"vm": vm_sig, "stage0": s0_sig},
                })
        finally:
            vm_s0.close()
            vm_gen.close()

    corpus_payload = json.dumps(
        {
            "schema_version": "mncs.compiler.corpus-digest/2",
            "content_bound": True,
            "target_callable": f"mncs:0.2:function:{module_name}::{function_name}",
            "comparison_semantics": "complete_wire_value_and_canonical_type_identity_vs_locked_stage0",
            "generator_id": f"family_production_parity:{module_name}::{function_name}",
            "cases": [{"case": name, "args": args} for name, args in cases],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    corpus_digest = hashlib.sha256(corpus_payload.encode("utf-8")).hexdigest()

    return {
        "module": module_name,
        "function": function_name,
        "all_cases_passed": passed == len(cases) and len(cases) > 0,
        "cases_passed": passed,
        "total_cases": len(cases),
        "expected_cases": len(cases),
        "corpus_digest": corpus_digest,
        "corpus_digest_version": "mncs.compiler.corpus-digest/2",
        "locked_stage0_oracle": {
            "executable": str(probe_bin),
            "sha256": probe_sha,
            "revision": probe_rev,
            "mode": "Stage0CompileApplicationVmOracle",
        },
        "vm_elapsed_seconds": round(time.monotonic() - t0, 4),
        "cases": case_results,
    }


def run_env_doctor_unavailable_differential(
    *, generated_artifact_path: Path, env_repo: Path, std_repo: Path,
) -> dict[str, Any]:
    rec_ids, _ = cli_prod._artifact_type_identities(generated_artifact_path)
    in_tid = rec_ids["DoctorBindingClassificationInputV1"]

    def mk(status: bytes, code: bytes) -> list[dict[str, Any]]:
        return [{
            "record": {
                "type_identity": in_tid,
                "name": "DoctorBindingClassificationInputV1",
                "fields": [
                    ["status", _bytes_seq(status)],
                    ["code", _bytes_seq(code)],
                ],
            }
        }]

    cases = [
        ("available_binding", mk(b"available", b"")),
        ("available_ignores_code", mk(b"available", b"toolchain-missing")),
        ("executable_unavailable", mk(b"unavailable", b"executable-unavailable")),
        ("toolchain_missing", mk(b"unavailable", b"toolchain-missing")),
        ("other_unavailable_code", mk(b"unavailable", b"permission-denied")),
        ("empty_status_and_code", mk(b"", b"")),
    ]
    return _run_module_differential(
        module_name="mncs.environment.doctor_unavailable_classification_v1",
        function_name="classify_binding",
        source_file=env_repo / "native/mncs/environment/doctor_unavailable_classification_v1.mncs",
        dep_modules={"mncs.std.application.v1": std_repo / "library/std/application.mncs"},
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        toolchain_identity_root=env_repo,
    )


def run_test_compile_verdict_differential(
    *, generated_artifact_path: Path, test_repo: Path, std_repo: Path,
) -> dict[str, Any]:
    rec_ids, _ = cli_prod._artifact_type_identities(generated_artifact_path)
    req_tid = rec_ids["CompileVerdictRequestV1"]
    diag_tid = rec_ids["DiagnosticCodeV1"]
    schema = b"mncs.test-compile-verdict-request/1"

    def dcode(raw: bytes) -> dict[str, Any]:
        return {
            "record": {
                "type_identity": diag_tid,
                "name": "DiagnosticCodeV1",
                "fields": [["value", _bytes_seq(raw)]],
            }
        }

    def mk(
        *,
        exit_code: int = 0,
        is_obj: bool = True,
        valid_present: bool = True,
        valid_true: bool = True,
        expects_failure: bool = False,
        expected: list[bytes] | None = None,
        actual: list[bytes] | None = None,
        matched_before: list[bool] | None = None,
        all_before: bool = False,
        seen_before: bool = False,
    ) -> list[dict[str, Any]]:
        exp_list = expected or []
        act_list = actual or []
        mb = matched_before or ([False] * 16)
        return [{
            "record": {
                "type_identity": req_tid,
                "name": "CompileVerdictRequestV1",
                "fields": [
                    ["schema_version", _bytes_seq(schema)],
                    ["compiler_exit_code", {"integer": {"type": {"signed": True, "bits": 64}, "value": exit_code}}],
                    ["compiler_result_is_object", vm_prod._bool_wire(is_obj)],
                    ["valid_field_present", vm_prod._bool_wire(valid_present)],
                    ["valid_field_is_true", vm_prod._bool_wire(valid_true)],
                    ["expects_failure", vm_prod._bool_wire(expects_failure)],
                    ["expected_count", vm_prod._u64_wire(len(exp_list))],
                    ["expected", vm_prod._seq_wire([dcode(x) for x in exp_list])],
                    ["actual_count", vm_prod._u64_wire(len(act_list))],
                    ["actual", vm_prod._seq_wire([dcode(x) for x in act_list])],
                    ["matched_before", vm_prod._seq_wire([vm_prod._bool_wire(b) for b in mb])],
                    ["all_expected_before", vm_prod._bool_wire(all_before)],
                    ["diagnostics_seen_before", vm_prod._bool_wire(seen_before)],
                ],
            }
        }]

    cases = [
        ("compile_pass", mk(exit_code=0, valid_true=True, expects_failure=False)),
        (
            "expected_failure_prefix_match",
            mk(exit_code=1, valid_true=False, expects_failure=True, expected=[b"MNB010"], actual=[b"MNB010: type mismatch"]),
        ),
        (
            "compile_expectation_mismatch_succeeded_when_failure_expected",
            mk(exit_code=0, valid_true=True, expects_failure=True, expected=[b"MNB010"]),
        ),
        (
            "diagnostic_mismatch_wrong_code",
            mk(exit_code=1, valid_true=False, expects_failure=True, expected=[b"MNB010"], actual=[b"MNB999: other"]),
        ),
        (
            "unexpected_compile_failure",
            mk(exit_code=1, valid_true=False, expects_failure=False, actual=[b"MNB010: boom"]),
        ),
        (
            "incremental_batch_carry_matches",
            mk(
                exit_code=1,
                valid_true=False,
                expects_failure=True,
                expected=[b"MNB010", b"MNB020"],
                actual=[b"MNB020: second"],
                matched_before=[True] + [False] * 15,
                seen_before=True,
            ),
        ),
    ]
    return _run_module_differential(
        module_name="mncs.test.compile_verdict_v1",
        function_name="evaluate",
        source_file=test_repo / "native/mncs/test/compile_verdict_v1.mncs",
        dep_modules={"mncs.std.application.v1": std_repo / "library/std/application.mncs"},
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        toolchain_identity_root=test_repo,
    )


def run_ls_status_query_differential(
    *, generated_artifact_path: Path, ls_repo: Path, std_repo: Path,
) -> dict[str, Any]:
    _, fin_ids = cli_prod._artifact_type_identities(generated_artifact_path)
    st_tid, st_vids = fin_ids["Status"]
    # Discriminants in mncs.core.status.v1::Status (0=Pass, 1=Fail, 2=Unknown)
    def st_wire(disc: int) -> dict[str, Any]:
        return {"finite": {"type_identity": st_tid, "variant_identity": st_vids[disc], "discriminant": disc}}

    def mk(discs: list[int], count: int) -> list[dict[str, Any]]:
        padded = (discs + [0] * 8)[:8]
        return [
            vm_prod._seq_wire([st_wire(d) for d in padded]),
            vm_prod._byte_wire(count),
        ]

    cases = [
        ("empty_prefix", mk([0, 0, 0, 0, 0, 0, 0, 0], 0)),
        ("all_pass", mk([0, 0, 0, 0, 0, 0, 0, 0], 4)),
        ("unknown_dominates_pass", mk([0, 2, 0, 0, 0, 0, 0, 0], 3)),
        ("fail_dominates_unknown", mk([0, 2, 1, 0, 0, 0, 0, 0], 4)),
        ("tail_beyond_count_ignored", mk([0, 0, 1, 2, 1, 2, 1, 2], 2)),
        ("full_capacity_8", mk([0, 0, 2, 0, 1, 2, 0, 0], 8)),
    ]
    return _run_module_differential(
        module_name="mncs.language_service.status_query.v1",
        function_name="summarize_obligations",
        source_file=ls_repo / "mncs/status_query.mncs",
        dep_modules={"mncs.core.status.v1": std_repo / "library/core/status.mncs"},
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        toolchain_identity_root=ls_repo,
    )


def run_debug_diagnostic_coherence_differential(
    *, generated_artifact_path: Path, debug_repo: Path, std_repo: Path,
) -> dict[str, Any]:
    rec_ids, fin_ids = cli_prod._artifact_type_identities(generated_artifact_path)
    ev_tid = rec_ids["DiagnosticEvidence"]
    fail_tid = rec_ids["DiagnosticFailure"]
    fc_tid, fc_vids = fin_ids["DiagnosticFailureClass"]
    depth_tid, depth_vids = fin_ids["DiagnosticDepth"]

    def fenum(tid: str, vids: dict[int, str], disc: int) -> dict[str, Any]:
        return {"finite": {"type_identity": tid, "variant_identity": vids[disc], "discriminant": disc}}

    def make_ev(
        fk: str = "k1", sha: str = "s1", req: str = "r1", tc: str = "t1",
        depth: int = 0, witness: str = "w1", complete: bool = True,
    ) -> dict[str, Any]:
        return {
            "record": {
                "type_identity": ev_tid,
                "name": "DiagnosticEvidence",
                "fields": [
                    ["failure_key", _bytes_seq(fk.encode("utf-8"))],
                    ["subject_sha", _bytes_seq(sha.encode("utf-8"))],
                    ["request_digest", _bytes_seq(req.encode("utf-8"))],
                    ["toolchain_identity", _bytes_seq(tc.encode("utf-8"))],
                    ["depth", fenum(depth_tid, depth_vids, depth)],
                    ["witness_ref", _bytes_seq(witness.encode("utf-8"))],
                    ["capture_complete", vm_prod._bool_wire(complete)],
                ],
            }
        }

    def make_fail(
        fk: str = "k1", fc: int = 0, sha: str = "s1", req: str = "r1", tc: str = "t1",
        has_src: bool = True, has_req: bool = True, has_bind: bool = True, prov: bool = True,
        depth: int = 0, ev_present: bool = False, ev: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "record": {
                "type_identity": fail_tid,
                "name": "DiagnosticFailure",
                "fields": [
                    ["failure_key", _bytes_seq(fk.encode("utf-8"))],
                    ["failure_class", fenum(fc_tid, fc_vids, fc)],
                    ["subject_sha", _bytes_seq(sha.encode("utf-8"))],
                    ["request_digest", _bytes_seq(req.encode("utf-8"))],
                    ["toolchain_identity", _bytes_seq(tc.encode("utf-8"))],
                    ["has_source", vm_prod._bool_wire(has_src)],
                    ["has_request", vm_prod._bool_wire(has_req)],
                    ["has_source_binding", vm_prod._bool_wire(has_bind)],
                    ["provider_available", vm_prod._bool_wire(prov)],
                    ["requested_depth", fenum(depth_tid, depth_vids, depth)],
                    ["evidence_present", vm_prod._bool_wire(ev_present)],
                    ["evidence", ev if ev is not None else make_ev()],
                ],
            }
        }

    cases = [
        ("evidence_current", [make_fail(ev_present=True, ev=make_ev())]),
        ("no_evidence_capture_required", [make_fail(ev_present=False)]),
        ("input_changed_re_capture", [make_fail(sha="s2", ev_present=True, ev=make_ev(sha="s1"))]),
        ("depth_exceeded_extend", [make_fail(depth=2, ev_present=True, ev=make_ev(depth=0))]),
        ("not_debuggable_infra", [make_fail(fc=3)]),
        ("provider_unavailable", [make_fail(prov=False)]),
    ]
    return _run_module_differential(
        module_name="mncs.debug.diagnostic_coherence",
        function_name="evaluate_failure",
        source_file=debug_repo / "native/mncs/debug/diagnostic_coherence.mncs",
        dep_modules={"mncs.std.application.v1": std_repo / "library/std/application.mncs"},
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        toolchain_identity_root=debug_repo,
    )
