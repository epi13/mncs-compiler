#!/usr/bin/env python3
"""Comprehensive regression and end-to-end tests for trustworthy opt-in
Generation 3 self-hosted comparison and native MNCS test bridge.

Part A — Fast Pillar 1 false-positive regression checks:
1. Structural-only vs behavioral_matched (no behavioral cases -> STRUCTURAL_ONLY)
2. Missing authoritative executable VM artifact -> unavailable_evidence
3. Two unsuccessful VM outcomes (both budget_exhausted / both failed) -> never parity
4. Multi-return value & canonical type_identity mismatch on returned[1] -> mismatch
5. Negative refusal with missing diagnostic, wrong span, wrong category, or
   exhausted diagnostic budget -> never matched_negative
6. Cache isolation across execution budgets (exhausted step_budget=50 never reused)
7. Superseded, legacy, stale, and wrong-generation cache entries excluded from
   current ambient verification coverage

Part B — Live Pillar 1 & Pillar 2 end-to-end scenarios via application_build_provider.py
and native_test_comparison_bridge.py:
8. Real production callable mncs.cli.outcome.v1::exit_code (structural_matched without
   calls; behavioral_matched 6/6 with calls; exact cache reuse)
9. Automatic native test discovery on production application (mncs.test.assertions
   discovering mncs-test/tests/self_suite.mncs via --self-hosted-native-tests)
10. Caller-supplied multi-module project + native test suite: PASS, controlled named
    failure, restoration to PASS, relevant dependency invalidation, unrelated edit
    preservation, and unchanged re-entry with 0 VM invocations
11. Strict negative parity (type mismatch + missing import with exact span match),
    unsupported capability, unavailable generation preserving authoritative output,
    and compile budget exhaustion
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
import native_test_comparison_bridge as nt_bridge  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import self_hosted_build_comparison as shc  # noqa: E402


def _ensure_local_probe() -> Path:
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
    native_tests: bool = False,
    verification_calls_file: Path | None = None,
    generation: str = "latest",
) -> tuple[dict, dict, dict | None]:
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
        if native_tests:
            argv.append("--self-hosted-native-tests")
        if verification_calls_file is not None:
            argv.extend(["--self-hosted-verification-calls", str(verification_calls_file)])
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


def run_unit_false_positive_regressions() -> dict:
    """Fast deterministic unit regressions for behavioral/cache/negative false positives."""
    import test_vm_hosted_vm_emit as hosted

    unit_results: dict[str, dict] = {}

    # U1. Empty verification_calls never earns all_cases_passed
    empty_res = shc._compare_behavioral_calls(
        module_name="demo.m",
        function_name="f",
        auth_artifact_doc={},
        self_artifact_path=Path("/dev/null"),
        verification_calls=[],
    )
    assert empty_res["executed"] is False and empty_res["all_cases_passed"] is False
    unit_results["empty_behavioral_calls_rejected"] = {"all_cases_passed": empty_res["all_cases_passed"]}

    # Helper to test _compare_behavioral_calls with mocked VM outcomes
    class _FakeVm:
        queue: list[dict] = []

        def __init__(self, path: Path) -> None:
            self.path = path
            self.idx = 0

        def call_with_budget(self, mod: str, fn: str, args: list, step_budget: int = 0) -> dict:
            val = self._replies[self.idx]
            self.idx += 1
            return val

        def close(self) -> None:
            pass

    orig_vm_cls = hosted.VmSessionWithBudget
    try:
        # U2. Two budget_exhausted outcomes -> NEVER parity
        def make_vm_pair(auth_replies: list[dict], self_replies: list[dict]):
            created = []

            class _PairVm(_FakeVm):
                def __init__(self, path: Path) -> None:
                    super().__init__(path)
                    self._replies = auth_replies if len(created) == 0 else self_replies
                    created.append(self)

            return _PairVm

        hosted.VmSessionWithBudget = make_vm_pair(
            [{"outcome": {"kind": "budget_exhausted", "dimension": "steps"}}],
            [{"outcome": {"kind": "budget_exhausted", "dimension": "steps"}}],
        )
        res_exh = shc._compare_behavioral_calls(
            module_name="m", function_name="f", auth_artifact_doc={},
            self_artifact_path=Path("/dev/null"), verification_calls=[[]],
        )
        assert res_exh["all_cases_passed"] is False and res_exh["any_budget_exhausted"] is True, res_exh
        unit_results["two_budget_exhausted_rejected"] = {
            "all_cases_passed": res_exh["all_cases_passed"],
            "any_budget_exhausted": res_exh["any_budget_exhausted"],
        }

        # U3. Two crashed/trapped non-completed outcomes -> NEVER parity
        hosted.VmSessionWithBudget = make_vm_pair(
            [{"outcome": {"kind": "trapped", "reason": "div_by_zero"}}],
            [{"outcome": {"kind": "trapped", "reason": "div_by_zero"}}],
        )
        res_fail = shc._compare_behavioral_calls(
            module_name="m", function_name="f", auth_artifact_doc={},
            self_artifact_path=Path("/dev/null"), verification_calls=[[]],
        )
        assert res_fail["all_cases_passed"] is False and res_fail["any_both_failed"] is True, res_fail
        unit_results["two_failed_vm_outcomes_rejected"] = {
            "all_cases_passed": res_fail["all_cases_passed"],
            "any_both_failed": res_fail["any_both_failed"],
        }

        # U4. Multi-return value mismatch on returned[1] (when returned[0] matches!) -> caught!
        b_true = {"boolean": {"value": True, "type_identity": "mncs:0.2:primitive-type:bool"}}
        b_false = {"boolean": {"value": False, "type_identity": "mncs:0.2:primitive-type:bool"}}
        i_ten = {"integer": {"type": "i64", "value": "10", "type_identity": "mncs:0.2:primitive-type:i64"}}
        hosted.VmSessionWithBudget = make_vm_pair(
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [i_ten, b_true]}}],
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [i_ten, b_false]}}],
        )
        res_multi = shc._compare_behavioral_calls(
            module_name="m", function_name="pair", auth_artifact_doc={},
            self_artifact_path=Path("/dev/null"), verification_calls=[[]],
        )
        assert res_multi["all_cases_passed"] is False and res_multi["any_semantic_mismatch"] is True, res_multi
        unit_results["multi_return_second_value_mismatch_caught"] = {
            "all_cases_passed": res_multi["all_cases_passed"],
            "case_status": res_multi["cases"][0]["case_status"],
        }

        # U5. Return count mismatch (2 vs 1) -> caught!
        hosted.VmSessionWithBudget = make_vm_pair(
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [i_ten, b_true]}}],
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [i_ten]}}],
        )
        res_rcnt = shc._compare_behavioral_calls(
            module_name="m", function_name="pair", auth_artifact_doc={},
            self_artifact_path=Path("/dev/null"), verification_calls=[[]],
        )
        assert res_rcnt["all_cases_passed"] is False and res_rcnt["any_semantic_mismatch"] is True, res_rcnt
        unit_results["multi_return_count_mismatch_caught"] = {"all_cases_passed": res_rcnt["all_cases_passed"]}

        # U6. Canonical type_identity mismatch on returned record -> caught!
        hosted.VmSessionWithBudget = make_vm_pair(
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [{"record": {"type_identity": "mncs:0.2:record-type:a::R", "fields": []}}]}}],
            [{"outcome": {"kind": "completed"}, "execution": {"returned": [{"record": {"type_identity": "mncs:0.2:record-type:b::R", "fields": []}}]}}],
        )
        res_tid = shc._compare_behavioral_calls(
            module_name="m", function_name="r", auth_artifact_doc={},
            self_artifact_path=Path("/dev/null"), verification_calls=[[]],
        )
        assert res_tid["all_cases_passed"] is False and res_tid["any_semantic_mismatch"] is True, res_tid
        unit_results["return_type_identity_mismatch_caught"] = {"all_cases_passed": res_tid["all_cases_passed"]}
    finally:
        hosted.VmSessionWithBudget = orig_vm_cls

    # U7. Superseded, stale, and wrong-generation cache entries excluded from summarize_comparison_cache
    with tempfile.TemporaryDirectory(prefix="mncs_sh_cache_unit_") as td:
        td_path = Path(td)
        tracked_file = td_path / "dep.mncs"
        tracked_file.write_text("v1", encoding="utf-8")
        sha_v1 = hashlib.sha256(b"v1").hexdigest()
        cache_p = td_path / "cache.json"
        doc = {"schema_version": shc.COMPARISON_CACHE_SCHEMA, "entries": {}, "current_by_target": {}}
        # Target A: old behavioral_matched superseded by current structural_matched
        shc._record_cache_entry(doc, {
            "schema_version": shc.COMPARISON_SCHEMA,
            "cache_key": "k_a_old",
            "target_callable": "mncs:0.2:function:t::a",
            "status": "behavioral_matched",
            "observed_at": "2026-12-14T00:00:01Z",
            "compiler_generation_info": {"generation": "gen3_17e820c"},
        })
        shc._record_cache_entry(doc, {
            "schema_version": shc.COMPARISON_SCHEMA,
            "cache_key": "k_a_new",
            "target_callable": "mncs:0.2:function:t::a",
            "status": "structural_matched",
            "observed_at": "2026-12-14T00:00:02Z",
            "compiler_generation_info": {"generation": "gen3_17e820c"},
        })
        # Target B: current behavioral_matched with fresh tracked file
        shc._record_cache_entry(doc, {
            "schema_version": shc.COMPARISON_SCHEMA,
            "cache_key": "k_b_cur",
            "target_callable": "mncs:0.2:function:t::b",
            "status": "behavioral_matched",
            "observed_at": "2026-12-14T00:00:03Z",
            "tracked_source_paths": {str(tracked_file): sha_v1},
            "compiler_generation_info": {"generation": "gen3_17e820c"},
        })
        # Target C: older generation entry -> must be counted as stale, not current coverage!
        shc._record_cache_entry(doc, {
            "schema_version": shc.COMPARISON_SCHEMA,
            "cache_key": "k_c_oldgen",
            "target_callable": "mncs:0.2:function:t::c",
            "status": "behavioral_matched",
            "observed_at": "2026-12-14T00:00:04Z",
            "compiler_generation_info": {"generation": "corrected_successor_a08ad74"},
        })
        shc._save_cache(cache_p, doc)
        s1 = shc.summarize_comparison_cache(ROOT, cache_p, active_generation="gen3_17e820c")
        assert s1["behavioral_matched"] == 1, s1
        assert s1["structural_matched"] == 1, s1
        assert s1["superseded_entries"] == 1, s1
        assert s1["stale_entries"] == 1, s1
        assert s1["behaviorally_verified_callables"] == ["mncs:0.2:function:t::b"], s1
        assert s1["structurally_only_callables"] == ["mncs:0.2:function:t::a"], s1

        # Modify tracked_file -> Target B becomes stale immediately!
        tracked_file.write_text("v2", encoding="utf-8")
        s2 = shc.summarize_comparison_cache(ROOT, cache_p, active_generation="gen3_17e820c")
        assert s2["behavioral_matched"] == 0 and s2["stale_entries"] == 2, s2
        unit_results["cache_hygiene_superseded_and_stale_excluded"] = {
            "before_edit": {"behavioral": s1["behavioral_matched"], "structural": s1["structural_matched"], "superseded": s1["superseded_entries"], "stale": s1["stale_entries"]},
            "after_edit": {"behavioral": s2["behavioral_matched"], "stale": s2["stale_entries"]},
        }

    return unit_results


def run_all_scenarios(*, persistent_cache: Path | None = None, report_path: Path | None = None) -> dict:
    unit_results = run_unit_false_positive_regressions()

    probe = _ensure_local_probe()
    ws = cg.resolve_main_checkout(ROOT).parent
    cli_repo = ws / "mncs-cli"
    std_repo = ws / "mncs-stdlib"
    test_repo = ws / "mncs-test"

    app_src = (std_repo / "library/std/application.mncs").read_text(encoding="utf-8")
    outcome_src = (cli_repo / "src/cli/outcome.mncs").read_text(encoding="utf-8")

    results: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="mncs_sh_e2e_") as td:
        td_path = Path(td)
        art_dir = td_path / "env-artifacts"
        art_dir.mkdir()
        comp_cache = persistent_cache or (td_path / "comparison-cache.json")

        # 1. Parameterized mncs.cli.outcome.v1::exit_code WITHOUT calls -> MUST be structural_matched, NOT behavioral_matched!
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
        assert comp1 is not None and comp1["status"] == "structural_matched", comp1
        assert comp1["verdict"] == "STRUCTURAL_ONLY", comp1
        assert comp1["verification_depth"] == "structural_only", comp1
        assert comp1["evidence_levels"]["structural"] == "matched"
        assert comp1["evidence_levels"]["behavioral"] == "not_run"
        assert comp1["reused"] is False
        assert sum1["self_hosted_comparison"]["status"] == "structural_matched"
        assert sum1["self_hosted_comparison"]["verification_depth"] == "structural_only"

        # 1b. Missing authoritative executable artifact -> MUST be unavailable_evidence, NEVER matched!
        auth_missing_art = {"status": "verified", "artifact": {"identity": "sha256:fake"}, "diagnostics": []}
        comp_no_art = shc.compare_application_build(
            request=req_cli_outcome,
            authoritative_response=auth_missing_art,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "no-art-cache.json",
        )
        assert comp_no_art["status"] == "unavailable_evidence", comp_no_art
        assert comp_no_art["verdict"] == "UNAVAILABLE", comp_no_art
        results["missing_authoritative_artifact_rejected"] = {
            "status": comp_no_art["status"],
            "verdict": comp_no_art["verdict"],
            "reason": comp_no_art["reason"],
        }

        # 1c. Supply all 6 ExitClass variants -> behavioral_matched PASS!
        auth_art_meta = shc._extract_artifact_metadata(shc._extract_authoritative_vm_artifact(auth1))
        ec_info = auth_art_meta["finite_types"]["ExitClass"]
        ec_calls = [
            [conf._finite_arg(ec_info["identity"], ec_info["variants"][disc], disc)]
            for disc, _, _ in conf.EXIT_CLASS_VARIANTS
        ]
        calls_file = td_path / "exit_code_calls.json"
        calls_file.write_text(json.dumps(ec_calls), encoding="utf-8")
        sum1b, auth1b, comp1_beh = _invoke_provider(
            req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache,
            verification_calls_file=calls_file,
        )
        assert comp1_beh is not None and comp1_beh["status"] == "behavioral_matched", comp1_beh
        assert comp1_beh["verdict"] == "PASS", comp1_beh
        assert comp1_beh["verification_depth"] == "behavioral_verified"
        assert comp1_beh["evidence_levels"]["behavioral"] == "matched"
        assert comp1_beh["behavioral_comparison"]["cases_passed"] == 6
        results["cli_outcome_structural_vs_behavioral"] = {
            "without_calls_status": comp1["status"],
            "without_calls_depth": comp1["verification_depth"],
            "with_calls_status": comp1_beh["status"],
            "with_calls_depth": comp1_beh["verification_depth"],
            "behavioral_cases_passed": comp1_beh["behavioral_comparison"]["cases_passed"],
        }

        # 2. Identical behavioral request reuses verified evidence (0 VM invocations)
        _, _, comp2 = _invoke_provider(
            req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache,
            verification_calls_file=calls_file,
        )
        assert comp2 is not None and comp2["status"] == "behavioral_matched"
        assert comp2["reused"] is True and comp2["vm_invocations"] == 0, comp2
        results["cli_outcome_behavioral_reused"] = {
            "status": comp2["status"],
            "reused": comp2["reused"],
            "vm_invocations": comp2["vm_invocations"],
        }

        # 3. Pillar 2: Automatic native test discovery on production application (mncs.test.assertions -> self_suite.mncs)
        assertions_src = (test_repo / "native/mncs/test/assertions.mncs").read_text(encoding="utf-8")
        req_assertions = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "assertions.mncs",
            "root_source": assertions_src,
            "entry": {"module": "mncs.test.assertions", "function": "equals_i64"},
            "modules": {},
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        _, auth_nt1, comp_nt1 = _invoke_provider(
            req_assertions, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache,
            native_tests=True,
        )
        assert auth_nt1["status"] == "verified"
        assert comp_nt1 is not None and comp_nt1["status"] == "structural_matched", comp_nt1
        nt_block = comp_nt1.get("native_test_comparison")
        assert isinstance(nt_block, dict) and nt_block["matched_suite_count"] >= 1, nt_block
        closure_suites = [s for s in nt_block["suites"] if s.get("suite_module") == "tests.closure_suite"]
        assert closure_suites and closure_suites[0]["status"] == "behavioral_matched", nt_block
        assert closure_suites[0]["behavioral_matched"] >= 2, nt_block
        # Second invocation reuses all discovered native tests with 0 VM invocations!
        _, _, comp_nt2 = _invoke_provider(
            req_assertions, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache,
            native_tests=True,
        )
        nt_block2 = comp_nt2.get("native_test_comparison")
        assert nt_block2["total_tests_reused"] == nt_block2["total_tests_executed"], nt_block2
        assert nt_block2["total_vm_invocations"] == 0, nt_block2
        results["production_native_test_bridge"] = {
            "target_module": "mncs.test.assertions",
            "matched_suites": nt_block["matched_suite_count"],
            "closure_suite_behavioral_matched": closure_suites[0]["behavioral_matched"],
            "total_tests_behavioral_matched": nt_block["total_tests_behavioral_matched"],
            "total_tests_executed": nt_block["total_tests_executed"],
            "second_run_reused": nt_block2["total_tests_reused"],
            "second_run_vm_invocations": nt_block2["total_vm_invocations"],
        }

        # 4. Pillar 2: Caller-supplied multi-module project + native test suite lifecycle
        dep_v1 = "mncs 0.18;\nmodule demo.math.v1;\nfn add_scaled(x: i64) -> (result: i64) { return x * 3 + 1; }\n"
        dep_v2 = "mncs 0.18;\nmodule demo.math.v1;\nfn add_scaled(x: i64) -> (result: i64) { return x * 3 + 2; }\n"
        caller_suite = (
            "mncs 0.18;\nmodule tests.demo_math_suite;\n"
            "use demo.math.v1 as math;\nuse mncs.test.assertions;\nuse mncs.test.suite;\n"
            "test scaled_ten() -> (result: TestResult) {\n"
            "    return from_assertion(equals_i64(31, math.add_scaled(10), 7001));\n"
            "}\n"
            "test scaled_zero() -> (result: TestResult) {\n"
            "    return from_assertion(equals_i64(1, math.add_scaled(0), 7002));\n"
            "}\n"
        )
        nt_cache = td_path / "caller-nt-cache.json"
        cm_pass1 = nt_bridge.run_native_test_suite_comparison(
            suite_source=caller_suite,
            suite_source_id="demo_math_suite.mncs",
            extra_modules={"demo.math.v1": dep_v1},
            generation="latest",
            checkout=ROOT,
            cache_path=nt_cache,
        )
        assert cm_pass1["status"] == "behavioral_matched" and cm_pass1["behavioral_matched"] == 2, cm_pass1
        assert cm_pass1["reused_count"] == 0

        # Unchanged re-entry -> 100% reused, 0 VM invocations
        cm_reuse = nt_bridge.run_native_test_suite_comparison(
            suite_source=caller_suite,
            suite_source_id="demo_math_suite.mncs",
            extra_modules={"demo.math.v1": dep_v1},
            generation="latest",
            checkout=ROOT,
            cache_path=nt_cache,
        )
        assert cm_reuse["status"] == "behavioral_matched"
        assert cm_reuse["reused_count"] == 2 and cm_reuse["total_vm_invocations"] == 0, cm_reuse

        # Controlled named failure: feed Stage-0 artifact from dep_v2 against Gen 3 compiling dep_v1
        proj_src, _ = nt_bridge.project_test_suite_for_vm_callable(caller_suite)
        ws_roots = nt_bridge.default_workspace_library_roots(ws)
        mods_v2, _, _ = nt_bridge.resolve_transitive_closure(
            proj_src, module_index=nt_bridge.build_module_index(ws_roots), extra_modules={"demo.math.v1": dep_v2},
        )
        auth_v2_scaled = nt_bridge._stage0_compile_application({
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "demo_math_suite.mncs",
            "root_source": proj_src,
            "entry": {"module": "tests.demo_math_suite", "function": "scaled_ten"},
            "modules": mods_v2,
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }, checkout=ROOT)
        cm_fail = nt_bridge.run_native_test_suite_comparison(
            suite_source=caller_suite,
            suite_source_id="demo_math_suite.mncs",
            extra_modules={"demo.math.v1": dep_v1},
            selected_tests=["scaled_ten"],
            generation="latest",
            checkout=ROOT,
            cache_path=nt_cache,
            authoritative_override_by_test={"scaled_ten": auth_v2_scaled},
        )
        assert cm_fail["status"] == "semantic_disagreement" and cm_fail["discrepancies"] == 1, cm_fail
        assert cm_fail["per_test"][0]["discrepancy_details"][0]["kind"] == "behavioral_return_mismatch"

        # Restoration to PASS
        cm_restored = nt_bridge.run_native_test_suite_comparison(
            suite_source=caller_suite,
            suite_source_id="demo_math_suite.mncs",
            extra_modules={"demo.math.v1": dep_v1},
            generation="latest",
            checkout=ROOT,
            cache_path=nt_cache,
        )
        assert cm_restored["status"] == "behavioral_matched" and cm_restored["behavioral_matched"] == 2

        # Relevant dependency edit -> invalidates & recomputes (reused_count == 0)
        cm_edited = nt_bridge.run_native_test_suite_comparison(
            suite_source=caller_suite,
            suite_source_id="demo_math_suite.mncs",
            extra_modules={"demo.math.v1": dep_v2},
            generation="latest",
            checkout=ROOT,
            cache_path=nt_cache,
        )
        assert cm_edited["status"] == "behavioral_matched" and cm_edited["reused_count"] == 0, cm_edited

        # Unrelated edit preserved: cli_outcome behavioral cache entry still hits!
        _, _, comp_unrel = _invoke_provider(
            req_cli_outcome, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache,
            verification_calls_file=calls_file,
        )
        assert comp_unrel["reused"] is True and comp_unrel["vm_invocations"] == 0
        results["caller_multimodule_native_test_lifecycle"] = {
            "initial_pass": cm_pass1["behavioral_matched"],
            "unchanged_reused": cm_reuse["reused_count"],
            "controlled_failure_status": cm_fail["status"],
            "restored_status": cm_restored["status"],
            "relevant_edit_reused": cm_edited["reused_count"],
            "unrelated_preserved_reused": comp_unrel["reused"],
        }

        # 5. Strict negative diagnostic parity (exact category + source + span!)
        req_invalid = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "app.mncs",
            "root_source": "mncs 0.18;\nmodule demo.app.v1;\nfn run() -> (result: i64) { return true; }\n",
            "entry": {"module": "demo.app.v1", "function": "run"},
            "modules": {},
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        _, auth_inv, comp_inv = _invoke_provider(req_invalid, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_inv["status"] != "verified"
        assert comp_inv is not None and comp_inv["status"] == "matched_negative", comp_inv
        assert comp_inv["evidence_levels"]["diagnostic"] == "matched"
        assert comp_inv["diagnostic_comparison"]["classification"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"

        # 5b. Wrong span -> semantic_disagreement (NEVER matched_negative!)
        comp_wrong_span = shc.compare_application_build(
            request=req_invalid,
            authoritative_response=auth_inv,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "neg-tests.json",
            expected_negative={"kind": "ProofFailed", "source_id": "00_app.mncs", "start": 0, "end": 4},
        )
        assert comp_wrong_span["status"] == "semantic_disagreement", comp_wrong_span
        assert comp_wrong_span["evidence_levels"]["diagnostic"] == "mismatched"

        # 5c. Wrong category -> semantic_disagreement
        comp_wrong_cat = shc.compare_application_build(
            request=req_invalid,
            authoritative_response=auth_inv,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "neg-tests.json",
            expected_negative={"kind": "ParseFailed", "source_id": "00_app.mncs", "start": 66, "end": 70},
        )
        assert comp_wrong_cat["status"] == "semantic_disagreement", comp_wrong_cat

        # 5d. Missing authoritative diagnostics -> unavailable_evidence (NEVER matched_negative!)
        auth_inv_empty = {"status": "rejected", "diagnostics": []}
        comp_missing_diag = shc.compare_application_build(
            request=req_invalid,
            authoritative_response=auth_inv_empty,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "neg-tests.json",
        )
        assert comp_missing_diag["status"] == "unavailable_evidence", comp_missing_diag
        assert comp_missing_diag["evidence_levels"]["diagnostic"] == "unavailable"

        # 5e. Exhausted diagnostic budget -> resource_exhaustion (NEVER matched_negative!)
        comp_diag_exh = shc.compare_application_build(
            request=req_invalid,
            authoritative_response=auth_inv,
            generation="latest",
            checkout=ROOT,
            cache_path=td_path / "neg-tests.json",
            diagnostic_step_budget=50,
        )
        assert comp_diag_exh["status"] == "resource_exhaustion", comp_diag_exh
        assert comp_diag_exh["evidence_levels"]["diagnostic"] == "resource_exhausted"

        # 5f. Missing import -> matched_negative with MissingImport + exact span
        req_missing = copy.deepcopy(req_invalid)
        req_missing["root_source"] = (
            "mncs 0.18;\nmodule demo.app.v1;\nuse demo.math.v1 as math;\n"
            "fn run() -> (result: i64) { return math.add_scaled(10); }\n"
        )
        _, auth_miss, comp_miss = _invoke_provider(req_missing, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache)
        assert auth_miss["status"] != "verified"
        assert comp_miss is not None and comp_miss["status"] == "matched_negative", comp_miss
        assert comp_miss["diagnostic_comparison"]["expected_negative"]["kind"] == "MissingImport"
        results["strict_negative_diagnostic_parity"] = {
            "type_mismatch": comp_inv["status"],
            "missing_import": comp_miss["status"],
            "wrong_span_rejected": comp_wrong_span["status"],
            "wrong_category_rejected": comp_wrong_cat["status"],
            "missing_diag_rejected": comp_missing_diag["status"],
            "exhausted_diag_budget_rejected": comp_diag_exh["status"],
        }

        # 6. Budget isolation in cache: exhausted step_budget=50 MUST NOT pollute normal step_budget run!
        req_simple = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": "simple.mncs",
            "root_source": "mncs 0.18;\nmodule demo.simple.v1;\nfn run() -> (result: i64) { return 42; }\n",
            "entry": {"module": "demo.simple.v1", "function": "run"},
            "modules": {},
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        _, auth_s, _ = _invoke_provider(req_simple, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache, self_hosted=False)
        budget_cache = td_path / "budget-cache.json"
        comp_exh = shc.compare_application_build(
            request=req_simple,
            authoritative_response=auth_s,
            generation="latest",
            checkout=ROOT,
            cache_path=budget_cache,
            step_budget=50,
        )
        assert comp_exh["status"] == "resource_exhaustion", comp_exh
        comp_normal = shc.compare_application_build(
            request=req_simple,
            authoritative_response=auth_s,
            generation="latest",
            checkout=ROOT,
            cache_path=budget_cache,
        )
        assert comp_normal["status"] == "behavioral_matched" and comp_normal["reused"] is False, comp_normal
        assert comp_normal["cache_key"] != comp_exh["cache_key"]
        # Behavioral call budget exhaustion -> resource_exhaustion (NOT reused from normal run!)
        comp_call_exh = shc.compare_application_build(
            request=req_simple,
            authoritative_response=auth_s,
            generation="latest",
            checkout=ROOT,
            cache_path=budget_cache,
            call_step_budget=1,
        )
        assert comp_call_exh["status"] == "resource_exhaustion" and comp_call_exh["reused"] is False, comp_call_exh
        results["budget_cache_isolation"] = {
            "compile_exhausted": comp_exh["status"],
            "normal_after_exhausted": comp_normal["status"],
            "call_budget_exhausted": comp_call_exh["status"],
        }

        # 7. Unsupported capability + unavailable generation preserve authoritative output
        req_unsup = copy.deepcopy(req_simple)
        req_unsup["capabilities"] = ["mncs.cap.clock"]
        comp_unsup = shc.compare_application_build(
            request=req_unsup, authoritative_response=auth_s, generation="latest", checkout=ROOT, cache_path=comp_cache,
        )
        assert comp_unsup["status"] == "unsupported_capability"
        sum_unavail, auth_unavail, comp_unavail = _invoke_provider(
            req_simple, probe=probe, session_art_dir=art_dir, comp_cache=comp_cache, generation="nonexistent_gen99",
        )
        assert auth_unavail["status"] == "verified"
        assert comp_unavail is not None and comp_unavail["status"] == "unavailable_evidence"
        assert sum_unavail["build_status"] == "verified"
        results["unsupported_and_unavailable_isolation"] = {
            "unsupported": comp_unsup["status"],
            "unavailable_gen_authoritative": auth_unavail["status"],
            "unavailable_gen_comparison": comp_unavail["status"],
        }

    summary = {
        "all_scenarios_passed": True,
        "unit_regression_count": len(unit_results),
        "e2e_scenario_count": len(results),
        "unit_regressions": unit_results,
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
    print(
        f"test_self_hosted_build_comparison: ALL {res['unit_regression_count']} UNIT + "
        f"{res['e2e_scenario_count']} E2E SCENARIOS PASSED"
    )
