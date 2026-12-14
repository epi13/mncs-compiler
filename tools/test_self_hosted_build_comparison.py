#!/usr/bin/env python3
"""End-to-end tests for opt-in Generation 3 self-hosted comparison in
Environment application builds and incremental comparison caching.

Covers:
1. Real production callable mncs.cli.outcome.v1::exit_code via application_build_provider.py
2. Identical request reuses verified comparison evidence (reused=True, vm_invocations=0)
3. Multi-module caller-supplied application request with automatic behavioral parity
4. Relevant source edit invalidates comparison evidence and recomputes
5. Unrelated request/edit preserves eligible cached evidence
6. Invalid input and missing import produce matched_negative without error
7. Unsupported capability / multi-root request produces unsupported_capability
8. Controlled discrepancy produces semantic_disagreement without corrupting authoritative output,
   and restoration returns to matched PASS
9. Unavailable generation produces unavailable_evidence without corrupting authoritative output
10. Resource exhaustion produces resource_exhaustion
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_generations as cg  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import self_hosted_build_comparison as shc  # noqa: E402


def _ensure_local_probe() -> Path:
    """Ensure Stage-0 probe is available inside ROOT for application_build_provider.py."""
    local = ROOT / ".build/native-app-readiness/mncs-compiler-stage0-probe"
    if local.is_file():
        return local
    main_root = cg.resolve_main_checkout(ROOT)
    for rel in (
        ".build/native-app-readiness/mncs-compiler-stage0-probe",
        ".bootstrap/target/release/mncs-compiler-stage0-probe",
    ):
        cand = main_root / rel
        if cand.is_file():
            local.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cand, local)
            return local
    raise FileNotFoundError("Stage-0 probe binary not found in checkout or main checkout")


def _invoke_provider(
    req: dict,
    *,
    probe: Path,
    session_art_dir: Path,
    comp_cache: Path,
    self_hosted: bool = True,
    generation: str = "latest",
) -> tuple[dict, dict, dict | None]:
    """Invoke application_build_provider.py as Environment does."""
    req_dir = ROOT / ".build/native-app-readiness/tmp-sh-requests"
    req_dir.mkdir(parents=True, exist_ok=True)
    req_file = req_dir / f"req_{os.getpid()}_{hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()[:12]}.json"
    req_file.write_text(json.dumps(req), encoding="utf-8")
    env = os.environ.copy()
    env["MNCS_COMPILER_PROBE"] = str(probe)
    env["MNCS_ENV_SESSION_ARTIFACT_DIR"] = str(session_art_dir)
    argv = [
        sys.executable,
        str(ROOT / "tools/application_build_provider.py"),
        "build",
        "--request-file",
        str(req_file),
        "--timeout-seconds",
        "120",
    ]
    if self_hosted:
        argv.extend([
            "--self-hosted-comparison",
            "--self-hosted-generation",
            generation,
            "--self-hosted-cache",
            str(comp_cache),
        ])
    try:
        proc = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"provider failed ({proc.returncode}): stderr={proc.stderr} stdout={proc.stdout}"
        summary_doc = json.loads(proc.stdout)
        auth_doc = json.loads((session_art_dir / "native-application-build.json").read_text(encoding="utf-8"))
        comp_path = session_art_dir / "self-hosted-comparison.json"
        comp_doc = json.loads(comp_path.read_text(encoding="utf-8")) if comp_path.is_file() else None
        return summary_doc, auth_doc, comp_doc
    finally:
        req_file.unlink(missing_ok=True)


def run_all_scenarios(*, persistent_cache: Path | None = None, report_path: Path | None = None) -> dict:
    probe = _ensure_local_probe()
    ws = cg.resolve_main_checkout(ROOT).parent
    cli_repo = ws / "mncs-cli"
    std_repo = ws / "mncs-stdlib"

    app_src = (std_repo / "library/std/application.mncs").read_text(encoding="utf-8")
    outcome_src = (cli_repo / "src/cli/outcome.mncs").read_text(encoding="utf-8")

    results: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="mncs_sh_e2e_") as td:
        td_path = Path(td)
        art_dir = td_path / "env-artifacts"
        art_dir.mkdir()
        comp_cache = persistent_cache or (td_path / "comparison-cache.json")

        # 1. Production callable mncs.cli.outcome.v1::exit_code via application_build_provider.py
        req_cli_outcome = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "outcome.mncs",
            "root_source": outcome_src,
            "entry": {"module": "mncs.cli.outcome.v1", "function": "exit_code"},
            "modules": {"mncs.std.application.v1": app_src},
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        sum1, auth1, comp1 = _invoke_provider(req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth1["status"] == "verified", auth1
        assert comp1 is not None and comp1["status"] == "matched", comp1
        assert comp1["reused"] is False
        assert comp1["compiler_generation_info"]["generation"] == "gen3_17e820c"
        assert comp1["compiler_generation_info"]["provenance_verified"] is True
        assert sum1["self_hosted_comparison"]["status"] == "matched"
        assert sum1["self_hosted_comparison"]["comparison_file"] == "self-hosted-comparison.json"

        # Also run explicit 6-variant behavioral comparison on mncs.cli.outcome.v1::exit_code
        auth_art_meta = shc._extract_artifact_metadata(shc._extract_authoritative_vm_artifact(auth1))
        ec_info = auth_art_meta["finite_types"]["ExitClass"]
        ec_calls = [
            [conf._finite_arg(ec_info["identity"], ec_info["variants"][disc], disc)]
            for disc, _, _ in conf.EXIT_CLASS_VARIANTS
        ]
        comp1_beh = shc.compare_application_build(
            request=req_cli_outcome,
            authoritative_response=auth1,
            generation="latest",
            checkout=ROOT,
            cache_path=comp_cache,
            verification_calls=ec_calls,
        )
        assert comp1_beh["status"] == "matched", comp1_beh
        assert comp1_beh["behavioral_comparison"]["cases_passed"] == 6, comp1_beh
        results["cli_outcome_initial"] = {
            "status": comp1["status"],
            "reused": comp1["reused"],
            "generation": comp1["compiler_generation_info"]["generation"],
            "behavioral_cases_passed": comp1_beh["behavioral_comparison"]["cases_passed"],
            "steps": comp1["self_hosted_compile"]["steps"],
            "max_memory_cells": comp1["self_hosted_compile"]["max_memory_cells"],
        }

        # 2. Identical request reuses verified comparison evidence
        sum2, auth2, comp2 = _invoke_provider(req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth2["status"] == "verified"
        assert comp2 is not None and comp2["status"] == "matched"
        assert comp2["reused"] is True and comp2["vm_invocations"] == 0, comp2
        results["cli_outcome_reused"] = {
            "status": comp2["status"],
            "reused": comp2["reused"],
            "vm_invocations": comp2["vm_invocations"],
        }

        # 3. Multi-module caller-supplied application request (automatic 0-arg behavioral check)
        dep_v1 = "mncs 0.18;\nmodule demo.math.v1;\nfn add_scaled(x: i64) -> (result: i64) { return x * 3 + 1; }\n"
        root_v1 = (
            "mncs 0.18;\nmodule demo.app.v1;\nuse demo.math.v1 as math;\n"
            "fn run() -> (result: i64) { return math.add_scaled(10); }\n"
        )
        req_multi = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "app.mncs",
            "root_source": root_v1,
            "entry": {"module": "demo.app.v1", "function": "run"},
            "modules": {"demo.math.v1": dep_v1},
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        _, auth_m1, comp_m1 = _invoke_provider(req_multi, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_m1["status"] == "verified"
        assert comp_m1 is not None and comp_m1["status"] == "matched", comp_m1
        assert comp_m1["reused"] is False
        assert comp_m1["behavioral_comparison"]["cases_passed"] == 1
        assert set(comp_m1["self_hosted_artifact"]["declaring_modules"]) == {"demo.app.v1", "demo.math.v1"}
        results["multi_module_initial"] = {
            "status": comp_m1["status"],
            "reused": comp_m1["reused"],
            "declaring_modules": comp_m1["self_hosted_artifact"]["declaring_modules"],
            "behavioral_cases_passed": comp_m1["behavioral_comparison"]["cases_passed"],
        }

        # 4. Relevant source edit invalidates comparison evidence
        req_multi_edited = copy.deepcopy(req_multi)
        req_multi_edited["modules"]["demo.math.v1"] = (
            "mncs 0.18;\nmodule demo.math.v1;\nfn add_scaled(x: i64) -> (result: i64) { return x * 3 + 2; }\n"
        )
        _, auth_m2, comp_m2 = _invoke_provider(req_multi_edited, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_m2["status"] == "verified"
        assert comp_m2 is not None and comp_m2["status"] == "matched"
        assert comp_m2["reused"] is False and comp_m2["cache_key"] != comp_m1["cache_key"]
        assert comp_m2["behavioral_comparison"]["cases_passed"] == 1
        results["relevant_edit_invalidated"] = {
            "status": comp_m2["status"],
            "reused": comp_m2["reused"],
            "cache_key_changed": comp_m2["cache_key"] != comp_m1["cache_key"],
        }

        # 5. Unrelated edit/request preserves eligible cli_outcome evidence
        _, _, comp_recheck = _invoke_provider(req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert comp_recheck is not None and comp_recheck["reused"] is True and comp_recheck["vm_invocations"] == 0
        results["unrelated_edit_preserved"] = {
            "status": comp_recheck["status"],
            "reused": comp_recheck["reused"],
            "vm_invocations": comp_recheck["vm_invocations"],
        }

        # 6a. Invalid input -> matched_negative
        req_invalid = copy.deepcopy(req_multi)
        req_invalid["root_source"] = (
            "mncs 0.18;\nmodule demo.app.v1;\nuse demo.math.v1 as math;\n"
            "fn run() -> (result: i64) { return true; }\n"
        )
        _, auth_inv, comp_inv = _invoke_provider(req_invalid, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_inv["status"] != "verified", auth_inv["status"]
        assert comp_inv is not None and comp_inv["status"] == "matched_negative", comp_inv
        results["invalid_input"] = {"authoritative_status": auth_inv["status"], "comparison_status": comp_inv["status"]}

        # 6b. Missing import -> matched_negative
        req_missing = copy.deepcopy(req_multi)
        req_missing["modules"] = {}
        _, auth_miss, comp_miss = _invoke_provider(req_missing, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_miss["status"] != "verified", auth_miss["status"]
        assert comp_miss is not None and comp_miss["status"] == "matched_negative", comp_miss
        results["missing_import"] = {"authoritative_status": auth_miss["status"], "comparison_status": comp_miss["status"]}

        # 7. Unsupported request (capabilities non-empty) -> unsupported_capability
        req_unsup = copy.deepcopy(req_multi)
        req_unsup["capabilities"] = ["mncs.cap.clock"]
        comp_unsup = shc.compare_application_build(
            request=req_unsup,
            authoritative_response=auth_m1,
            generation="latest",
            checkout=ROOT,
            cache_path=comp_cache,
        )
        assert comp_unsup["status"] == "unsupported_capability", comp_unsup
        results["unsupported_request"] = {"status": comp_unsup["status"], "reason": comp_unsup["reason"]}

        # 8. Controlled regression -> semantic_disagreement + restoration returns PASS
        # Compare demo.app.v1 (returns 31) against authoritative artifact of edited demo.app.v1 (returns 32)
        comp_reg = shc.compare_application_build(
            request=req_multi,
            authoritative_response=auth_m2,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "reg-cache.json",
        )
        assert comp_reg["status"] == "semantic_disagreement", comp_reg
        assert comp_reg["verdict"] == "DISCREPANCY"
        assert comp_reg["discrepancy_details"][0]["kind"] == "behavioral_return_mismatch", comp_reg
        # Restore matching authoritative response -> returns to PASS
        comp_restored = shc.compare_application_build(
            request=req_multi,
            authoritative_response=auth_m1,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "reg-cache.json",
        )
        assert comp_restored["status"] == "matched" and comp_restored["verdict"] == "PASS", comp_restored
        results["controlled_regression_and_restore"] = {
            "regression_status": comp_reg["status"],
            "regression_kind": comp_reg["discrepancy_details"][0]["kind"],
            "restored_status": comp_restored["status"],
        }

        # 9. Unavailable generation -> unavailable_evidence without corrupting authoritative output
        sum_unavail, auth_unavail, comp_unavail = _invoke_provider(
            req_multi, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache, generation="nonexistent_gen99",
        )
        assert auth_unavail["status"] == "verified"
        assert comp_unavail is not None and comp_unavail["status"] == "unavailable_evidence", comp_unavail
        assert sum_unavail["build_status"] == "verified"
        assert sum_unavail["self_hosted_comparison"]["status"] == "unavailable_evidence"
        results["unavailable_generation_preserves_authoritative"] = {
            "authoritative_status": auth_unavail["status"],
            "comparison_status": comp_unavail["status"],
        }

        # 10. Resource exhaustion classification
        comp_exh = shc.compare_application_build(
            request=req_multi,
            authoritative_response=auth_m1,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "exh-cache.json",
            step_budget=50,
        )
        assert comp_exh["status"] == "resource_exhaustion", comp_exh
        results["resource_exhaustion"] = {"status": comp_exh["status"], "reason": comp_exh["reason"]}

    summary = {
        "all_scenarios_passed": True,
        "scenario_count": len(results),
        "scenarios": results,
    }
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    out_cache = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    out_rep = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    res = run_all_scenarios(persistent_cache=out_cache, report_path=out_rep)
    print(f"test_self_hosted_build_comparison: ALL {res['scenario_count']} SCENARIOS PASSED")
