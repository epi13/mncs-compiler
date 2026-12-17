#!/usr/bin/env python3
"""Post-fixed-point family conformance campaign for a verified VM-hosted compiler artifact.

Accepts any verified compiler artifact (frozen Stage-2 parent or a generated successor),
runs the four family targets from tools/run_family_campaign.py against independent locked
Stage-0 (6a3f6907) executables, executes all positive generated applications in fresh
canonical mncs-vm, and enforces strict diagnostic category/source/span parity on negative
cases (never allowing budget exhaustion, crashes, or wrong spans to pass).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_family_campaign as fam  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_vm_emit as single_emit  # noqa: E402
import test_project as project  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import vm_production_parity as prod  # noqa: E402
import cli_production_parity as cli_prod  # noqa: E402

SEM = decl_vm.sem
BATCH = decl_vm.batch

FIXED_POINT_RECEIPT_REL = "evidence/self-host-stage1-stage2-vm-emit-4096-fixed-point-20261210.json"
STAGE2_ARTIFACT_REL = (
    ".build/artifact-custody/hosted-project-emission-20261129/"
    "vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json"
)
SUCCESSOR_FIXED_POINT_RECEIPT_REL = "evidence/stage2-successor-fixed-point-20261212.json"
SUCCESSOR_ARTIFACT_REL = (
    ".build/artifact-custody/hosted-project-emission-20261129/"
    "successor-fixed-point-707a6f582027/"
    "vm_emit_4096_1024_successor_rebuilt_fixed_point.artifact.json"
)
LOCKED_STAGE0_MNCS_BIN = BATCH.single_emit.MAIN_ROOT / ".bootstrap/target/release/mncs"

EVIDENCE_VARIANTS = [(0, "PASS"), (1, "FAIL"), (2, "UNKNOWN")]
EXIT_CLASS_VARIANTS = [
    (0, "Success", 0),
    (1, "SemanticFail", 1),
    (2, "Incomplete", 2),
    (3, "Usage", 64),
    (4, "Unavailable", 69),
    (5, "Internal", 70),
]

EXPECTED_NEGATIVE_DIAGNOSTICS: dict[str, dict] = {
    "doctor-healthy-pair-bare-use": {
        "kind": "ProofFailed",
        "source_id": "01_main.mncs",
        "start": 90,
        "end": 100,
        "stage0_code": "MNE131",
    },
    "lang-cre1-non-exhaustive": {
        "kind": "ProofFailed",
        "source_id": "00_cre1_non_exhaustive.mncs",
        "start": 208,
        "end": 290,
        "stage0_code": "MNE140",
    },
}


def classify_case_outcome(
    *,
    stage0_valid: bool,
    vm_crashed: bool,
    vm_outcome: str | None,
    emitted_ok: bool,
    app_admitted: bool | None = None,
    app_exec_passed: bool | None = None,
    expected_exec_cases: int | None = None,
    executed_exec_cases: int | None = None,
    project_diagnostics: list[dict] | None = None,
    expected_negative: dict | None = None,
) -> tuple[str, dict]:
    """Strictly classify a compiler conformance case.

    Positive conformance requires affirmative evidence of compiler emission,
    generated-artifact admission, non-empty complete differential execution,
    and behavioral parity. Negative conformance requires explicit expected
    diagnostic evidence (kind, source_id, start, end) and an exact match.
    Missing admission, missing execution, empty or incomplete differential
    corpora, crashes, and exhausted resource budgets are always distinct
    non-passing verdicts.
    """
    if vm_crashed:
        return "COMPILER_VM_CRASH", {"reason": "compiler_vm_process_failed"}
    if vm_outcome != "completed":
        if vm_outcome == "budget_exhausted":
            return "COMPILER_VM_BUDGET_EXHAUSTED", {"vm_outcome": vm_outcome}
        return "COMPILER_VM_NON_COMPLETED", {"vm_outcome": vm_outcome}

    if emitted_ok:
        if not stage0_valid:
            return "COMPILER_DISCREPANCY_ACCEPTED_INVALID_STAGE0", {"stage0_valid": False}
        if app_admitted is None:
            return "GENERATED_APP_ADMISSION_MISSING", {"app_admitted": None}
        if app_admitted is not True:
            return "GENERATED_APP_ADMISSION_REFUSED", {"app_admitted": False}
        if app_exec_passed is None:
            return "GENERATED_APP_EXECUTION_MISSING", {"app_exec_passed": None}
        if expected_exec_cases is None or expected_exec_cases <= 0:
            return "GENERATED_APP_EMPTY_CORPUS", {
                "expected_exec_cases": expected_exec_cases,
                "executed_exec_cases": executed_exec_cases,
            }
        if executed_exec_cases is None or executed_exec_cases <= 0:
            return "GENERATED_APP_EMPTY_CORPUS", {
                "expected_exec_cases": expected_exec_cases,
                "executed_exec_cases": executed_exec_cases,
            }
        if executed_exec_cases < expected_exec_cases:
            return "GENERATED_APP_INCOMPLETE_CORPUS", {
                "expected_exec_cases": expected_exec_cases,
                "executed_exec_cases": executed_exec_cases,
            }
        if app_exec_passed is not True:
            return "GENERATED_APP_EXECUTION_MISMATCH", {
                "app_exec_passed": False,
                "expected_exec_cases": expected_exec_cases,
                "executed_exec_cases": executed_exec_cases,
            }
        return "COMPILER_PASS_MATCHES_STAGE0", {
            "stage0_valid": True,
            "app_admitted": True,
            "expected_exec_cases": expected_exec_cases,
            "executed_exec_cases": executed_exec_cases,
        }

    # Compiler completed and refused emission (emitted_ok is False).
    if stage0_valid:
        return "COMPILER_DISCREPANCY_REFUSED_VALID_STAGE0", {"stage0_valid": True}

    required_neg_keys = ("kind", "source_id", "start", "end")
    if (
        not isinstance(expected_negative, dict)
        or any(expected_negative.get(k) is None for k in required_neg_keys)
    ):
        return "COMPILER_NEGATIVE_EXPECTED_DIAGNOSTIC_MISSING", {
            "expected": expected_negative,
            "observed": project_diagnostics or [],
        }

    diags = project_diagnostics or []
    matched = any(
        d.get("kind") == expected_negative["kind"]
        and d.get("source_id") == expected_negative["source_id"]
        and d.get("start") == expected_negative["start"]
        and d.get("end") == expected_negative["end"]
        for d in diags
    )
    if not matched:
        return "COMPILER_NEGATIVE_DIAGNOSTIC_MISMATCH", {
            "expected": expected_negative,
            "observed": diags,
        }
    return "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE", {
        "expected": expected_negative,
        "observed": diags,
    }


def _finite_arg(type_identity: str, variant_identity: str, discriminant: int) -> dict:
    return {
        "finite": {
            "type_identity": type_identity,
            "variant_identity": variant_identity,
            "discriminant": discriminant,
            "payload": [],
        }
    }


def _stage0_project_oracle(root_src: str, modules: dict[str, str]) -> dict:
    prev_bin = os.environ.get("MNCS_PROBE_BIN")
    prev_backend = os.environ.get("MNCS_PROBE_BACKEND")
    prev_mods = os.environ.get("MNCS_PROBE_MODULES")
    os.environ["MNCS_PROBE_BIN"] = str(decl_vm.LOCKED_ORACLE_PROBE)
    os.environ["MNCS_PROBE_BACKEND"] = "none"
    os.environ["MNCS_PROBE_MODULES"] = "source"
    probe = project.Probe()
    try:
        return probe.send({"project_oracle": {"root": root_src, "modules": modules}})
    finally:
        probe.close()
        for k, v in (
            ("MNCS_PROBE_BIN", prev_bin),
            ("MNCS_PROBE_BACKEND", prev_backend),
            ("MNCS_PROBE_MODULES", prev_mods),
        ):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _stage0_exec_cre1(lang_repo: Path, ev_tid: str) -> tuple[dict, dict[tuple[int, int], tuple[str, int]]]:
    """Execute CRE-1 against the verified locked Stage-0 `mncs` binary (6a3f6907)."""
    mncs_bin = LOCKED_STAGE0_MNCS_BIN.resolve()
    assert mncs_bin.is_file(), f"missing locked Stage-0 mncs binary: {mncs_bin}"
    mncs_sha = compiler_diagnosis.file_sha256(mncs_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    mncs_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""
    src_path = lang_repo / "examples/source/cre1-evidence-combine.mncs"
    results: dict[tuple[int, int], tuple[str, int]] = {}
    with tempfile.TemporaryDirectory(prefix="mncs_s0_cre1_") as td:
        args_file = Path(td) / "args.json"
        for ld, lname in EVIDENCE_VARIANTS:
            for rd, rname in EVIDENCE_VARIANTS:
                args_file.write_text(json.dumps([
                    {"finite": {"type_identity": ev_tid, "variant": lname, "payload": {}}},
                    {"finite": {"type_identity": ev_tid, "variant": rname, "payload": {}}},
                ]))
                proc = subprocess.run(
                    [
                        str(mncs_bin), "call", str(src_path),
                        "--module", "examples.cre1", "--function", "candidate",
                        "--args", str(args_file),
                    ],
                    capture_output=True, text=True, check=True,
                )
                doc = json.loads(proc.stdout)
                assert doc.get("status") == "returned", (lname, rname, doc)
                w = doc["call"]["returned"][0]
                tid = w["finite"]["type_identity"]
                disc = w["finite"]["discriminant"]
                results[(ld, rd)] = (tid, disc)
    oracle_meta = {
        "executable": str(mncs_bin),
        "sha256": mncs_sha,
        "revision": mncs_rev,
        "mode": "mncs call",
    }
    return oracle_meta, results


def _stage0_exec_cli_outcome(
    cli_repo: Path, std_repo: Path, ec_tid: str, ec_vids: dict[int, str],
) -> tuple[dict, dict[int, tuple[object, int]]]:
    probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    probe_sha = compiler_diagnosis.file_sha256(probe_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    probe_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""
    oracle = single_emit.Stage0ModuleOracle(
        "mncs.cli.outcome.v1",
        [cli_repo / "src", std_repo / "library"],
        probe_bin=probe_bin,
        toolchain_identity_root=cli_repo,
    )
    try:
        results: dict[int, tuple[object, int]] = {}
        for disc, _, expected in EXIT_CLASS_VARIANTS:
            reply = oracle.call("exit_code", [_finite_arg(ec_tid, ec_vids[disc], disc)])
            assert reply.get("status") == "returned", (disc, reply)
            w = reply["returned"][0]
            val = SEM.decode(w)
            tid = hosted.scalar_type_identity(w)
            assert val == expected, (disc, val, expected)
            results[disc] = (tid, val)
        oracle_meta = {
            "executable": str(probe_bin),
            "sha256": probe_sha,
            "revision": probe_rev,
            "mode": "Stage0ModuleOracle",
        }
        return oracle_meta, results
    finally:
        oracle.close()


def _compiler_project_diagnostic(
    compiler_path: Path,
    srcs: list[tuple[str, Path, bytes]],
    target_idx: int,
    *,
    step_budget: int = 500_000_000,
) -> dict:
    vm = hosted.VmSessionWithBudget(compiler_path)
    try:
        args = hosted._build_project_args(srcs, target_idx, stride=1024)
        res = vm.call_with_budget(
            "mncs.compiler.project.v1",
            "compile_project_target_with_context",
            args,
            type_arguments=[SEM.nat_arg(4096), SEM.nat_arg(1024)],
            step_budget=step_budget,
        )
        outcome_kind = res["outcome"]["kind"]
        usage = res.get("record", {}).get("usage", {})
        if outcome_kind != "completed":
            return {
                "vm_outcome": outcome_kind,
                "step_budget": step_budget,
                "usage": usage,
                "resource_exhaustion": (
                    {"dimension": res["outcome"].get("dimension"), "usage": usage, "step_budget": step_budget}
                    if outcome_kind == "budget_exhausted"
                    else None
                ),
                "valid": False,
                "value_ssa_valid": False,
                "diagnostics": [],
            }
        dec = SEM.decode(res["execution"]["returned"][0])["result"]
        diags = []
        for d in project.flist(dec["diagnostics"]):
            p = d.get("$p", {})
            si, st, en = p.get("source_index"), p.get("start"), p.get("end")
            snippet = None
            if si is not None and si < len(srcs) and st is not None and en is not None:
                snippet = srcs[si][2][st:en].decode("utf-8", errors="replace")
            diags.append({
                "kind": fam.DIAGNOSTICS.get(d.get("$v", -1), f"unknown-{d.get('$v')}"),
                "source_index": si,
                "source_id": srcs[si][0] if si is not None and si < len(srcs) else None,
                "start": st,
                "end": en,
                "snippet": snippet,
            })
        return {
            "vm_outcome": "completed",
            "step_budget": step_budget,
            "usage": usage,
            "resource_exhaustion": None,
            "valid": dec["valid"],
            "value_ssa_valid": dec["value_ssa_valid"],
            "diagnostics": diags,
        }
    finally:
        vm.close()


def build_refusal_diagnosis(
    *,
    compiler_info: dict,
    target_callable: str,
    vm_outcome: str | None,
    usage: dict,
    emit_detail: dict | None,
    proj_diag: dict | None,
    known_correction: dict | None = None,
) -> dict:
    """Structured compiler refusal summary for ambient investigation."""
    failing_callable = (emit_detail or {}).get("callable") or target_callable
    declaring_module = None
    if isinstance(failing_callable, str) and "::" in failing_callable:
        prefix = failing_callable.split("::", 1)[0]
        declaring_module = prefix.split(":")[-1] if ":" in prefix else prefix
    phase_code = (emit_detail or {}).get("phase")
    phase_label = (
        compiler_diagnosis.PHASE_LABELS.get(phase_code, f"phase_{phase_code}")
        if phase_code is not None
        else None
    )
    diags = (proj_diag or {}).get("diagnostics") or []
    first_diag = diags[0] if diags else None
    source_loc = None
    if first_diag is not None:
        source_loc = {
            "source_id": first_diag.get("source_id"),
            "start": first_diag.get("start"),
            "end": first_diag.get("end"),
            "snippet": first_diag.get("snippet"),
            "kind": first_diag.get("kind"),
        }
    elif emit_detail and (emit_detail.get("source_start") or emit_detail.get("source_end")):
        source_loc = {
            "start": emit_detail.get("source_start"),
            "end": emit_detail.get("source_end"),
        }
    return {
        "compiler_generation": compiler_info.get("compiler_role"),
        "compiler_artifact_id": compiler_info.get("artifact_id"),
        "compiler_artifact_sha256": compiler_info.get("artifact_sha256"),
        "failing_callable": failing_callable,
        "declaring_module": declaring_module,
        "earliest_failing_phase_code": phase_code,
        "earliest_failing_phase": phase_label,
        "source_location": source_loc,
        "ssa_kind": (emit_detail or {}).get("ssa_kind"),
        "expected_type_kind": (emit_detail or {}).get("expected_type_kind"),
        "observed_type_kind": (emit_detail or {}).get("observed_type_kind"),
        "resource_exhaustion": (
            {"vm_outcome": vm_outcome, "usage": usage}
            if vm_outcome == "budget_exhausted"
            else (proj_diag or {}).get("resource_exhaustion")
        ),
        "known_development_correction": known_correction,
        "requires_successor_rebuild": bool(known_correction and known_correction.get("requires_successor_rebuild")),
    }


def _source_manifest_entries(srcs: list[tuple[str, Path, bytes]], ws: Path) -> list[dict]:
    out = []
    for sid, path, raw in srcs:
        try:
            rel = str(path.resolve().relative_to(ws))
        except ValueError:
            rel = str(path)
        out.append({
            "source_id": sid,
            "workspace_relative_path": rel,
            "bytes": len(raw),
            "pages_1024": len(project.chunk(raw, 1024)),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    return out


def _declared_module_name(raw: bytes, fallback: str) -> str:
    for line in raw.decode("utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("module ") and s.endswith(";"):
            return s[len("module "):-1].strip()
    return fallback


def _source_closure_sha256(srcs: list[tuple[str, Path, bytes]]) -> str:
    """Canonical SHA-256 binding a source closure by sorted (declared_module, file_sha256)."""
    pairs = [
        (_declared_module_name(raw, sid), hashlib.sha256(raw).hexdigest())
        for sid, _, raw in srcs
    ]
    h = hashlib.sha256()
    for mod, digest in sorted(pairs):
        h.update(mod.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def _verify_compiler_artifact(
    compiler_artifact_path: Path | None,
    compiler_provenance_path: Path | None,
    expected_artifact_sha256: str | None,
    compiler_role: str | None,
    compiler_generation: str = "latest",
    *,
    development_candidate: bool = False,
) -> dict:
    import compiler_generations as cg
    return cg.resolve_compiler_generation(
        generation=compiler_generation,
        checkout=ROOT,
        custody_root=BATCH.single_emit.MAIN_ROOT,
        compiler_artifact_path=compiler_artifact_path,
        compiler_provenance_path=compiler_provenance_path,
        expected_artifact_sha256=expected_artifact_sha256,
        compiler_role=compiler_role,
        development_candidate=development_candidate,
        verify_vm_admission=True,
    )


def run_campaign(
    *,
    compiler_artifact_path: Path | None = None,
    compiler_provenance_path: Path | None = None,
    expected_artifact_sha256: str | None = None,
    compiler_role: str | None = None,
    compiler_generation: str = "latest",
    development_candidate: bool = False,
    selected_targets: list[str] | None = None,
    output_path: Path | None = None,
) -> dict:
    started = time.monotonic()
    ws = fam.resolve_workspace_root(ROOT)
    doc_repo = fam.resolve_workspace_repository(ws, "mncs-doctor")
    cli_repo = fam.resolve_workspace_repository(ws, "mncs-cli")
    lang_repo = fam.resolve_workspace_repository(ws, "mncs-language")
    std_repo = fam.resolve_workspace_repository(ws, "mncs-stdlib")
    vm_repo = fam.resolve_workspace_repository(ws, "mncs-vm")
    env_repo = fam.resolve_workspace_repository(ws, "mncs-environment")
    test_repo = fam.resolve_workspace_repository(ws, "mncs-test")
    debug_repo = fam.resolve_workspace_repository(ws, "mncs-debug")
    ls_repo = fam.resolve_workspace_repository(ws, "mncs-language-service")

    compiler_info = _verify_compiler_artifact(
        compiler_artifact_path,
        compiler_provenance_path,
        expected_artifact_sha256,
        compiler_role,
        compiler_generation=compiler_generation,
        development_candidate=development_candidate,
    )
    active_compiler_path = Path(compiler_info["artifact_path"])

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    locked_probe_sha256 = compiler_diagnosis.file_sha256(locked_probe_bin)
    vm_revision = BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    compiler_revision = BATCH.single_emit._git_head(ROOT)

    doc_srcs = [
        ("00_lib.mncs", doc_repo / "fixtures/repos/healthy/src/lib.mncs", (doc_repo / "fixtures/repos/healthy/src/lib.mncs").read_bytes()),
        ("01_main.mncs", doc_repo / "fixtures/repos/healthy/src/main.mncs", (doc_repo / "fixtures/repos/healthy/src/main.mncs").read_bytes()),
    ]
    cli_srcs = [
        ("00_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
        ("01_outcome.mncs", cli_repo / "src/cli/outcome.mncs", (cli_repo / "src/cli/outcome.mncs").read_bytes()),
    ]
    cre1_pos_srcs = [
        ("00_cre1_combine.mncs", lang_repo / "examples/source/cre1-evidence-combine.mncs", (lang_repo / "examples/source/cre1-evidence-combine.mncs").read_bytes()),
    ]
    cre1_neg_srcs = [
        ("00_cre1_non_exhaustive.mncs", lang_repo / "examples/source/cre1-non-exhaustive.mncs", (lang_repo / "examples/source/cre1-non-exhaustive.mncs").read_bytes()),
    ]
    vm_batch_srcs = [
        ("00_batch_summary.mncs", vm_repo / "native/mncs/vm/batch_summary.mncs", (vm_repo / "native/mncs/vm/batch_summary.mncs").read_bytes()),
    ]
    vm_policy_srcs = [
        ("00_bytes.mncs", std_repo / "library/core/bytes.mncs", (std_repo / "library/core/bytes.mncs").read_bytes()),
        ("01_text_scan.mncs", std_repo / "library/std/text_scan.mncs", (std_repo / "library/std/text_scan.mncs").read_bytes()),
        ("02_request_policy.mncs", vm_repo / "native/mncs/vm/request_policy.mncs", (vm_repo / "native/mncs/vm/request_policy.mncs").read_bytes()),
    ]
    cli_full_srcs = cli_prod.build_cli_closure_sources(ws)

    all_known_targets = [
        "doctor-healthy-pair-bare-use",
        "cli-outcome",
        "lang-cre1-combine",
        "lang-cre1-non-exhaustive",
        "vm-batch-summary",
        "vm-request-policy",
        "cli-token",
        "cli-schema",
        "cli-parse",
        "cli-render",
        "cli-dispatch",
        "env-doctor-unavailable",
        "test-compile-verdict",
        "ls-status-query",
        "debug-diagnostic-coherence",
    ]
    if selected_targets:
        wanted = set(selected_targets)
        unknown = sorted(wanted - set(all_known_targets))
        assert not unknown, f"unknown conformance targets: {unknown}; known={all_known_targets}"
    else:
        wanted = {
            "doctor-healthy-pair-bare-use",
            "cli-outcome",
            "lang-cre1-combine",
            "lang-cre1-non-exhaustive",
        }

    # Preflight locked Stage-0 project_oracle and execution oracles only for selected targets.
    project_oracle_meta = {
        "executable": str(locked_probe_bin),
        "sha256": locked_probe_sha256,
        "revision": stage0_revision,
        "mode": "project_oracle",
    }
    cre1_oracle_meta = None
    cli_oracle_meta = None
    s0_cre1_exec: dict = {}
    s0_cli_exec: dict = {}
    ev_tid = ""
    ev_vids: dict[int, str] = {}
    ec_tid = ""
    ec_vids: dict[int, str] = {}

    target_specs: list[tuple] = []
    if "doctor-healthy-pair-bare-use" in wanted:
        s0_doc = _stage0_project_oracle(doc_srcs[1][2].decode(), {"healthy.lib": doc_srcs[0][2].decode()})
        target_specs.append(("doctor-healthy-pair-bare-use", "mncs-doctor", doc_srcs, 1, "mncs:0.2:function:healthy.main::run", s0_doc, None))
    if "cli-outcome" in wanted:
        s0_cli = _stage0_project_oracle(cli_srcs[1][2].decode(), {"mncs.std.application.v1": cli_srcs[0][2].decode()})
        ec_ft = next(ft for ft in s0_cli["program"]["finite_types"] if ft["name"] == "ExitClass")
        ec_tid = ec_ft["identity"]
        ec_vids = {v["discriminant"]: v["identity"] for v in ec_ft["variants"]}
        cli_oracle_meta, s0_cli_exec = _stage0_exec_cli_outcome(cli_repo, std_repo, ec_tid, ec_vids)
        target_specs.append(("cli-outcome", "mncs-cli", cli_srcs, 1, "mncs:0.2:function:mncs.cli.outcome.v1::exit_code", s0_cli, cli_oracle_meta))
    if "lang-cre1-combine" in wanted:
        s0_cre1_pos = _stage0_project_oracle(cre1_pos_srcs[0][2].decode(), {})
        ev_ft = next(ft for ft in s0_cre1_pos["program"]["finite_types"] if ft["name"] == "Evidence")
        ev_tid = ev_ft["identity"]
        ev_vids = {v["discriminant"]: v["identity"] for v in ev_ft["variants"]}
        cre1_oracle_meta, s0_cre1_exec = _stage0_exec_cre1(lang_repo, ev_tid)
        target_specs.append(("lang-cre1-combine", "mncs-language", cre1_pos_srcs, 0, "mncs:0.2:function:examples.cre1::candidate", s0_cre1_pos, cre1_oracle_meta))
    if "lang-cre1-non-exhaustive" in wanted:
        s0_cre1_neg = _stage0_project_oracle(cre1_neg_srcs[0][2].decode(), {})
        target_specs.append(("lang-cre1-non-exhaustive", "mncs-language", cre1_neg_srcs, 0, "mncs:0.2:function:examples.cre1_non_exhaustive::candidate", s0_cre1_neg, None))
    if "vm-batch-summary" in wanted:
        s0_vm_batch = _stage0_project_oracle(vm_batch_srcs[0][2].decode(), {})
        target_specs.append(("vm-batch-summary", "mncs-vm", vm_batch_srcs, 0, "mncs:0.2:function:mncs.vm.batch_summary.v1::summarize_chunk", s0_vm_batch, project_oracle_meta))
    if "vm-request-policy" in wanted:
        s0_vm_pol = _stage0_project_oracle(
            vm_policy_srcs[2][2].decode(),
            {
                "mncs.core.bytes.v1": vm_policy_srcs[0][2].decode(),
                "mncs.std.text_scan.v1": vm_policy_srcs[1][2].decode(),
            },
        )
        target_specs.append(("vm-request-policy", "mncs-vm", vm_policy_srcs, 2, "mncs:0.2:function:mncs.vm.request_policy.v1::resolve_request_policy_for_workload", s0_vm_pol, project_oracle_meta))
    cli_token_tid = ""
    if any(t in wanted for t in ("cli-token", "cli-schema", "cli-parse", "cli-render", "cli-dispatch")):
        cli_mods = {
            "mncs.std.text_view.v1": cli_full_srcs[0][2].decode(),
            "mncs.std.application.v1": cli_full_srcs[1][2].decode(),
            "mncs.cli.token.v1": cli_full_srcs[2][2].decode(),
            "mncs.cli.schema.v1": cli_full_srcs[3][2].decode(),
            "mncs.cli.parse.v1": cli_full_srcs[4][2].decode(),
            "mncs.cli.render.v1": cli_full_srcs[5][2].decode(),
            "mncs.cli.outcome.v1": cli_full_srcs[6][2].decode(),
        }
        s0_cli_app = _stage0_project_oracle(cli_full_srcs[7][2].decode(), cli_mods)
        cli_token_tid = next(r["identity"] for r in s0_cli_app["program"]["record_types"] if r["name"] == "Token")
        if "cli-token" in wanted:
            target_specs.append(("cli-token", "mncs-cli", cli_full_srcs[:3], 2, "mncs:0.2:function:mncs.cli.token.v1::from_entry", s0_cli_app, project_oracle_meta))
        if "cli-schema" in wanted:
            target_specs.append(("cli-schema", "mncs-cli", cli_full_srcs[:4], 3, "mncs:0.2:function:mncs.cli.schema.v1::find_option", s0_cli_app, project_oracle_meta))
        if "cli-parse" in wanted:
            target_specs.append(("cli-parse", "mncs-cli", cli_full_srcs[:5], 4, "mncs:0.2:function:mncs.cli.parse.v1::parse_args", s0_cli_app, project_oracle_meta))
        if "cli-render" in wanted:
            target_specs.append(("cli-render", "mncs-cli", [cli_full_srcs[5]], 0, "mncs:0.2:function:mncs.cli.render.v1::finish", s0_cli_app, project_oracle_meta))
        if "cli-dispatch" in wanted:
            target_specs.append(("cli-dispatch", "mncs-cli", cli_full_srcs, 7, "mncs:0.2:function:mncs.cli.app.v1::dispatch", s0_cli_app, project_oracle_meta))
    if "env-doctor-unavailable" in wanted:
        env_srcs = [
            ("00_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
            ("01_doctor_unavailable_classification_v1.mncs", env_repo / "native/mncs/environment/doctor_unavailable_classification_v1.mncs", (env_repo / "native/mncs/environment/doctor_unavailable_classification_v1.mncs").read_bytes()),
        ]
        s0_env = _stage0_project_oracle(env_srcs[1][2].decode(), {"mncs.std.application.v1": env_srcs[0][2].decode()})
        target_specs.append(("env-doctor-unavailable", "mncs-environment", env_srcs, 1, "mncs:0.2:function:mncs.environment.doctor_unavailable_classification_v1::classify_binding", s0_env, project_oracle_meta))
    if "test-compile-verdict" in wanted:
        test_srcs = [
            ("00_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
            ("01_compile_verdict_v1.mncs", test_repo / "native/mncs/test/compile_verdict_v1.mncs", (test_repo / "native/mncs/test/compile_verdict_v1.mncs").read_bytes()),
        ]
        s0_test = _stage0_project_oracle(test_srcs[1][2].decode(), {"mncs.std.application.v1": test_srcs[0][2].decode()})
        target_specs.append(("test-compile-verdict", "mncs-test", test_srcs, 1, "mncs:0.2:function:mncs.test.compile_verdict_v1::evaluate", s0_test, project_oracle_meta))
    if "ls-status-query" in wanted:
        ls_srcs = [
            ("00_status.mncs", std_repo / "library/core/status.mncs", (std_repo / "library/core/status.mncs").read_bytes()),
            ("01_status_query.mncs", ls_repo / "mncs/status_query.mncs", (ls_repo / "mncs/status_query.mncs").read_bytes()),
        ]
        s0_ls = _stage0_project_oracle(ls_srcs[1][2].decode(), {"mncs.core.status.v1": ls_srcs[0][2].decode()})
        target_specs.append(("ls-status-query", "mncs-language-service", ls_srcs, 1, "mncs:0.2:function:mncs.language_service.status_query.v1::summarize_obligations", s0_ls, project_oracle_meta))
    if "debug-diagnostic-coherence" in wanted:
        dbg_srcs = [
            ("00_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
            ("01_diagnostic_coherence.mncs", debug_repo / "native/mncs/debug/diagnostic_coherence.mncs", (debug_repo / "native/mncs/debug/diagnostic_coherence.mncs").read_bytes()),
        ]
        s0_dbg = _stage0_project_oracle(dbg_srcs[1][2].decode(), {"mncs.std.application.v1": dbg_srcs[0][2].decode()})
        target_specs.append(("debug-diagnostic-coherence", "mncs-debug", dbg_srcs, 1, "mncs:0.2:function:mncs.debug.diagnostic_coherence::evaluate_failure", s0_dbg, project_oracle_meta))

    case_reports: dict[str, dict] = {}
    for name, repo_name, srcs, target_idx, target_callable, s0_oracle, exec_oracle_meta in target_specs:
        args = hosted._build_project_args(srcs, target_idx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        vm_crashed = False
        crash_error = None
        outcome = None
        usage: dict = {}
        rss = 0
        elapsed = 0.0
        emitted = None
        try:
            res, rss, elapsed = hosted._run_vm_one_shot(
                active_compiler_path,
                hosted.VM_EMIT_4096_CALLER_MODULE,
                hosted.VM_EMIT_4096_CALLER_FN,
                args,
                step_budget=500_000_000,
                max_memory_cells=30_000_000,
                workload_profile="compiler",
            )
            outcome = res.get("outcome", {}).get("kind")
            usage = res.get("record", {}).get("usage", {})
            if outcome == "completed":
                emitted = hosted._decode_vm_batch_value(res["record"]["returned"][0])
        except Exception as exc:  # noqa: BLE001
            vm_crashed = True
            crash_error = repr(exc)

        src_entries = _source_manifest_entries(srcs, ws)
        row: dict = {
            "slice_name": name,
            "repository": repo_name,
            "classification": "unmodified-real-source",
            "target_callable": target_callable,
            "compiler_role": compiler_info["compiler_role"],
            "compiler_artifact_id": compiler_info["artifact_id"],
            "compiler_artifact_sha256": compiler_info["artifact_sha256"],
            "sources": src_entries,
            "source_closure_sha256": _source_closure_sha256(srcs),
            "locked_stage0_oracle": {
                "project_oracle": project_oracle_meta,
                "execution_oracle": exec_oracle_meta,
                "valid": s0_oracle.get("valid"),
                "diagnostics": s0_oracle.get("diagnostics", []),
            },
            "phases": {
                "source_resolution": "passed",
                "compiler_proof_or_lowering": None,
                "vm_admission": None,
                "vm_execution": None,
            },
            "compiler_run": {
                "vm_crashed": vm_crashed,
                "crash_error": crash_error,
                "vm_outcome": outcome,
                "steps": usage.get("steps"),
                "max_memory_cells": usage.get("max_memory_cells"),
                "peak_rss_bytes": rss,
                "elapsed_seconds": round(elapsed, 4),
                "emitted_ok": bool(emitted and emitted["ok"]),
            },
        }

        app_admitted = None
        app_exec_passed = None
        expected_exec_cases = None
        executed_exec_cases = None
        proj_diag_doc = None

        if vm_crashed or outcome != "completed":
            row["phases"]["compiler_proof_or_lowering"] = "vm_crash" if vm_crashed else str(outcome)
            row["phases"]["vm_admission"] = "not_run"
            row["phases"]["vm_execution"] = "not_run"
        elif emitted and emitted["ok"]:
            row["phases"]["compiler_proof_or_lowering"] = "passed"
            row["compiler_run"].update({
                "function_count": emitted["function_count"],
                "record_type_count": emitted["record_type_count"],
                "finite_type_count": emitted["finite_type_count"],
                "block_count": emitted["block_count"],
                "instruction_count": emitted["instruction_count"],
            })
            digests = [(sid, hashlib.sha256(raw).hexdigest()) for sid, _, raw in srcs]
            app_art = native_vm_artifact.package_native_vm_artifact(
                emitted,
                srcs[target_idx][2],
                allow_multi_module=len(srcs) > 1,
                closure_source_digests=digests,
                producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
                ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                emitter_source_sha256=compiler_info["emitter_source_sha256"],
                compiler_revision=compiler_info["origin_compiler_revision"],
                stage0_revision=stage0_revision,
            )
            with tempfile.TemporaryDirectory(prefix=f"mncs_fam_{name}_") as td:
                app_path = Path(td) / f"{name}.artifact.json"
                app_bytes = json.dumps(app_art, sort_keys=True, separators=(",", ":")).encode()
                app_path.write_bytes(app_bytes)
                admit_app = BATCH._admit_artifact(app_path)
                app_admitted = bool(admit_app["ok"])
                row["phases"]["vm_admission"] = "passed" if app_admitted else "refused"
                row["generated_application"] = {
                    "artifact_id": app_art["artifact_id"],
                    "artifact_sha256": hashlib.sha256(app_bytes).hexdigest(),
                    "artifact_bytes": len(app_bytes),
                    "declaring_modules": sorted({c["module"] for c in app_art["callables"]}),
                }
                if app_admitted and name == "lang-cre1-combine":
                    vm_app = single_emit.FreshVmSession(app_path)
                    combos = []
                    app_exec_passed = True
                    try:
                        for ld, lname in EVIDENCE_VARIANTS:
                            for rd, rname in EVIDENCE_VARIANTS:
                                r = vm_app.call(
                                    "examples.cre1",
                                    "candidate",
                                    [_finite_arg(ev_tid, ev_vids[ld], ld), _finite_arg(ev_tid, ev_vids[rd], rd)],
                                )
                                if r["outcome"]["kind"] != "completed":
                                    app_exec_passed = False
                                    combos.append({"left": lname, "right": rname, "outcome": r["outcome"], "matches_locked_stage0": False})
                                    continue
                                w = r["execution"]["returned"][0]
                                tid = w["finite"]["type_identity"]
                                disc = w["finite"]["discriminant"]
                                s0_tid, s0_disc = s0_cre1_exec[(ld, rd)]
                                ok_case = (disc == s0_disc) and (tid == s0_tid)
                                if not ok_case:
                                    app_exec_passed = False
                                combos.append({
                                    "left": lname,
                                    "right": rname,
                                    "returned_discriminant": disc,
                                    "returned_variant": EVIDENCE_VARIANTS[disc][1],
                                    "type_identity": tid,
                                    "matches_locked_stage0": ok_case,
                                    "steps": r["record"]["usage"]["steps"],
                                    "max_memory_cells": r["record"]["usage"]["max_memory_cells"],
                                })
                    finally:
                        vm_app.close()
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    expected_exec_cases = len(EVIDENCE_VARIANTS) * len(EVIDENCE_VARIANTS)
                    executed_exec_cases = len(combos)
                    row["vm_execution"] = {
                        "cases_passed": sum(1 for c in combos if c.get("matches_locked_stage0")),
                        "total_cases": len(combos),
                        "expected_cases": expected_exec_cases,
                        "all_9_combinations_matched_locked_stage0": app_exec_passed,
                        "vm_peak_rss_bytes": vm_app.peak_rss_bytes,
                        "vm_elapsed_seconds": round(vm_app.elapsed_s, 4),
                        "combinations": combos,
                    }
                elif app_admitted and name == "cli-outcome":
                    vm_app = single_emit.FreshVmSession(app_path)
                    variants = []
                    app_exec_passed = True
                    try:
                        for disc, vname, expected in EXIT_CLASS_VARIANTS:
                            r = vm_app.call(
                                "mncs.cli.outcome.v1",
                                "exit_code",
                                [_finite_arg(ec_tid, ec_vids[disc], disc)],
                            )
                            if r["outcome"]["kind"] != "completed":
                                app_exec_passed = False
                                variants.append({"variant": vname, "outcome": r["outcome"], "matches_locked_stage0": False})
                                continue
                            w = r["execution"]["returned"][0]
                            val = SEM.decode(w)
                            tid = hosted.scalar_type_identity(w)
                            s0_tid, s0_val = s0_cli_exec[disc]
                            ok_case = (val == s0_val == expected) and (tid == s0_tid)
                            if not ok_case:
                                app_exec_passed = False
                            variants.append({
                                "variant": vname,
                                "discriminant": disc,
                                "returned": val,
                                "expected": expected,
                                "type_identity": tid,
                                "matches_locked_stage0": ok_case,
                                "steps": r["record"]["usage"]["steps"],
                                "max_memory_cells": r["record"]["usage"]["max_memory_cells"],
                            })
                    finally:
                        vm_app.close()
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    expected_exec_cases = len(EXIT_CLASS_VARIANTS)
                    executed_exec_cases = len(variants)
                    row["vm_execution"] = {
                        "cases_passed": sum(1 for v in variants if v.get("matches_locked_stage0")),
                        "total_cases": len(variants),
                        "expected_cases": expected_exec_cases,
                        "all_6_exit_class_variants_matched_locked_stage0": app_exec_passed,
                        "vm_peak_rss_bytes": vm_app.peak_rss_bytes,
                        "vm_elapsed_seconds": round(vm_app.elapsed_s, 4),
                        "variants": variants,
                    }
                elif app_admitted and name == "vm-batch-summary":
                    cases = prod.build_batch_summary_cases()
                    diff = prod.run_differential_corpus(
                        module_name="mncs.vm.batch_summary.v1",
                        function_name="summarize_chunk",
                        cases=cases,
                        generated_artifact_path=app_path,
                        embedded_artifact_path=vm_repo / "native/mncs/vm/batch_summary.artifact.json",
                        stage0_library_paths=[vm_repo / "native/mncs"],
                        toolchain_identity_root=vm_repo,
                    )
                    app_exec_passed = bool(diff["all_cases_passed"])
                    expected_exec_cases = diff["expected_cases"]
                    executed_exec_cases = diff["total_cases"]
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    row["vm_execution"] = diff
                elif app_admitted and name == "vm-request-policy":
                    cases = prod.build_request_policy_cases()
                    primary_diff = prod.run_differential_corpus(
                        module_name="mncs.vm.request_policy.v1",
                        function_name="resolve_request_policy_for_workload",
                        cases=cases,
                        generated_artifact_path=app_path,
                        embedded_artifact_path=vm_repo / "native/mncs/vm/request_policy.artifact.json",
                        stage0_library_paths=[vm_repo / "native/mncs", std_repo / "library"],
                        toolchain_identity_root=vm_repo,
                    )
                    primary_tamper = prod._check_tampered_refusal(app_path)
                    extra_entrypoints = prod.build_extra_policy_entrypoint_cases()
                    ep_results: dict[str, dict] = {
                        "resolve_request_policy_for_workload": {
                            "artifact_id": app_art["artifact_id"],
                            "artifact_sha256": hashlib.sha256(app_bytes).hexdigest(),
                            "admitted": True,
                            "tampered_refused": primary_tamper,
                            "differential": primary_diff,
                        }
                    }
                    total_ep_passed = primary_diff["cases_passed"]
                    total_ep_cases = primary_diff["total_cases"]
                    total_ep_expected = primary_diff["expected_cases"]
                    all_ep_ok = bool(primary_diff["all_cases_passed"]) and bool(primary_tamper)
                    for extra_fn, extra_cases in extra_entrypoints.items():
                        extra_target = f"mncs:0.2:function:mncs.vm.request_policy.v1::{extra_fn}"
                        ex_args = hosted._build_project_args(srcs, target_idx, stride=1024) + [
                            hosted._semantic_id_wire_value(extra_target),
                        ]
                        ex_vm = hosted.VmSessionWithBudget(active_compiler_path)
                        try:
                            ex_res = ex_vm.call_with_budget(
                                hosted.VM_EMIT_4096_CALLER_MODULE,
                                hosted.VM_EMIT_4096_CALLER_FN,
                                ex_args,
                                step_budget=2_000_000_000,
                            )
                        finally:
                            ex_vm.close()
                        if ex_res["outcome"]["kind"] != "completed":
                            all_ep_ok = False
                            ep_results[extra_fn] = {"outcome": ex_res["outcome"], "admitted": False}
                            total_ep_expected += len(extra_cases)
                            continue
                        ex_emitted = SEM.decode(ex_res["execution"]["returned"][0])
                        if not ex_emitted.get("ok"):
                            all_ep_ok = False
                            ep_results[extra_fn] = {
                                "outcome": "refused",
                                "emitted_detail": BATCH._emit_detail_summary(ex_emitted),
                                "admitted": False,
                            }
                            total_ep_expected += len(extra_cases)
                            continue
                        ex_art = native_vm_artifact.package_native_vm_artifact(
                            ex_emitted,
                            srcs[target_idx][2],
                            allow_multi_module=True,
                            closure_source_digests=digests,
                            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
                            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                            emitter_source_sha256=compiler_info["emitter_source_sha256"],
                            compiler_revision=compiler_info["origin_compiler_revision"],
                            stage0_revision=stage0_revision,
                        )
                        ex_path = Path(td) / f"rp_{extra_fn}.artifact.json"
                        ex_bytes = json.dumps(ex_art, sort_keys=True, separators=(",", ":")).encode()
                        ex_path.write_bytes(ex_bytes)
                        ex_admit = BATCH._admit_artifact(ex_path)
                        ex_tamper = prod._check_tampered_refusal(ex_path) if ex_admit["ok"] else False
                        if not ex_admit["ok"]:
                            all_ep_ok = False
                            ep_results[extra_fn] = {"admitted": False, "artifact_id": ex_art["artifact_id"]}
                            total_ep_expected += len(extra_cases)
                            continue
                        ex_diff = prod.run_differential_corpus(
                            module_name="mncs.vm.request_policy.v1",
                            function_name=extra_fn,
                            cases=extra_cases,
                            generated_artifact_path=ex_path,
                            embedded_artifact_path=vm_repo / "native/mncs/vm/request_policy.artifact.json",
                            stage0_library_paths=[vm_repo / "native/mncs", std_repo / "library"],
                            toolchain_identity_root=vm_repo,
                        )
                        all_ep_ok = all_ep_ok and bool(ex_diff["all_cases_passed"]) and bool(ex_tamper)
                        total_ep_passed += ex_diff["cases_passed"]
                        total_ep_cases += ex_diff["total_cases"]
                        total_ep_expected += ex_diff["expected_cases"]
                        ep_results[extra_fn] = {
                            "artifact_id": ex_art["artifact_id"],
                            "artifact_sha256": hashlib.sha256(ex_bytes).hexdigest(),
                            "admitted": True,
                            "tampered_refused": ex_tamper,
                            "differential": ex_diff,
                        }
                    app_exec_passed = all_ep_ok
                    expected_exec_cases = total_ep_expected
                    executed_exec_cases = total_ep_cases
                    row["generated_application"]["tampered_refused"] = primary_tamper
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    row["vm_execution"] = {
                        "all_cases_passed": all_ep_ok,
                        "entrypoints_passed": sum(
                            1 for ep in ep_results.values()
                            if ep.get("admitted") and (ep.get("differential") or {}).get("all_cases_passed")
                        ),
                        "total_entrypoints": len(ep_results),
                        "cases_passed": total_ep_passed,
                        "total_cases": total_ep_cases,
                        "expected_cases": total_ep_expected,
                        "entrypoints": ep_results,
                    }
                elif app_admitted and name == "cli-dispatch":
                    diff = cli_prod.run_cli_dispatch_differential(
                        generated_artifact_path=app_path,
                        cli_repo=cli_repo,
                        std_repo=std_repo,
                        token_tid=cli_token_tid,
                    )
                    app_exec_passed = bool(diff["all_cases_passed"])
                    expected_exec_cases = diff["expected_cases"]
                    executed_exec_cases = diff["total_cases"]
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    row["vm_execution"] = diff
                elif app_admitted and name in ("cli-token", "cli-schema", "cli-parse", "cli-render"):
                    fn_map = {
                        "cli-token": cli_prod.run_cli_token_differential,
                        "cli-schema": cli_prod.run_cli_schema_differential,
                        "cli-parse": cli_prod.run_cli_parse_differential,
                        "cli-render": cli_prod.run_cli_render_differential,
                    }
                    diff = fn_map[name](
                        generated_artifact_path=app_path,
                        cli_repo=cli_repo,
                        std_repo=std_repo,
                    )
                    app_exec_passed = bool(diff["all_cases_passed"])
                    expected_exec_cases = diff["expected_cases"]
                    executed_exec_cases = diff["total_cases"]
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    row["vm_execution"] = diff
                elif app_admitted and name in ("env-doctor-unavailable", "test-compile-verdict", "ls-status-query", "debug-diagnostic-coherence"):
                    import family_production_parity as fam_prod
                    if name == "env-doctor-unavailable":
                        diff = fam_prod.run_env_doctor_unavailable_differential(
                            generated_artifact_path=app_path, env_repo=env_repo, std_repo=std_repo,
                        )
                    elif name == "test-compile-verdict":
                        diff = fam_prod.run_test_compile_verdict_differential(
                            generated_artifact_path=app_path, test_repo=test_repo, std_repo=std_repo,
                        )
                    elif name == "ls-status-query":
                        diff = fam_prod.run_ls_status_query_differential(
                            generated_artifact_path=app_path, ls_repo=ls_repo, std_repo=std_repo,
                        )
                    else:
                        diff = fam_prod.run_debug_diagnostic_coherence_differential(
                            generated_artifact_path=app_path, debug_repo=debug_repo, std_repo=std_repo,
                        )
                    app_exec_passed = bool(diff["all_cases_passed"])
                    expected_exec_cases = diff["expected_cases"]
                    executed_exec_cases = diff["total_cases"]
                    row["generated_application"]["tampered_refused"] = prod._check_tampered_refusal(app_path)
                    row["phases"]["vm_execution"] = "passed" if app_exec_passed else "failed"
                    row["vm_execution"] = diff
        else:
            row["phases"]["compiler_proof_or_lowering"] = "refused"
            row["phases"]["vm_admission"] = "not_run"
            row["phases"]["vm_execution"] = "not_run"
            emit_detail = BATCH._emit_detail_summary(emitted) if emitted else None
            row["compiler_run"]["emitted_detail"] = emit_detail
            proj_diag_doc = _compiler_project_diagnostic(active_compiler_path, srcs, target_idx)
            row["compiler_project_diagnostic"] = proj_diag_doc
            row["refusal_diagnosis"] = build_refusal_diagnosis(
                compiler_info=compiler_info,
                target_callable=target_callable,
                vm_outcome=outcome,
                usage=usage,
                emit_detail=emit_detail,
                proj_diag=proj_diag_doc,
            )

        verdict, verdict_detail = classify_case_outcome(
            stage0_valid=bool(s0_oracle.get("valid")),
            vm_crashed=vm_crashed,
            vm_outcome=outcome,
            emitted_ok=bool(emitted and emitted["ok"]),
            app_admitted=app_admitted,
            app_exec_passed=app_exec_passed,
            expected_exec_cases=expected_exec_cases,
            executed_exec_cases=executed_exec_cases,
            project_diagnostics=(proj_diag_doc or {}).get("diagnostics") if proj_diag_doc else None,
            expected_negative=EXPECTED_NEGATIVE_DIAGNOSTICS.get(name),
        )
        row["verdict"] = verdict
        row["verdict_detail"] = verdict_detail
        if verdict == "COMPILER_PASS_MATCHES_STAGE0" and isinstance(row.get("vm_execution"), dict):
            vm_ex = row["vm_execution"]
            if vm_ex.get("corpus_digest"):
                row["corpus_digest"] = vm_ex["corpus_digest"]
                row["corpus_binding"] = {
                    "schema_version": vm_ex.get("corpus_digest_version") or "mncs.compiler.corpus-digest/2",
                    "content_bound": True,
                    "case_count": executed_exec_cases,
                    "comparison_semantics": "complete_wire_value_and_canonical_type_identity_vs_locked_stage0",
                    "generator_id": f"stage2_family_conformance:{name}",
                }
            else:
                case_items = vm_ex.get("cases") or vm_ex.get("results") or []
                if not case_items and isinstance(vm_ex.get("entrypoints"), dict):
                    case_items = [
                        {"entrypoint": ep_fn, "cases": (ep_d.get("differential") or {}).get("cases") or []}
                        for ep_fn, ep_d in sorted(vm_ex["entrypoints"].items())
                    ]
                cb_payload = json.dumps(
                    {
                        "schema_version": "mncs.compiler.corpus-digest/2",
                        "content_bound": True,
                        "target_callable": target_callable,
                        "comparison_semantics": "complete_wire_value_and_canonical_type_identity_vs_locked_stage0",
                        "generator_id": f"stage2_family_conformance:{name}",
                        "case_count": executed_exec_cases,
                        "cases": case_items,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
                row["corpus_digest"] = hashlib.sha256(cb_payload.encode("utf-8")).hexdigest()
                row["corpus_binding"] = {
                    "schema_version": "mncs.compiler.corpus-digest/2",
                    "content_bound": True,
                    "case_count": executed_exec_cases,
                    "comparison_semantics": "complete_wire_value_and_canonical_type_identity_vs_locked_stage0",
                    "generator_id": f"stage2_family_conformance:{name}",
                }
        case_reports[name] = row

    report = {
        "schema_version": "mncs.compiler.stage2-family-conformance/2",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_revision": compiler_revision,
        "compiler_under_test": compiler_info,
        "canonical_vm": {
            "revision": vm_revision,
            "bin": str(BATCH.single_emit.VM_BIN),
            "sha256": vm_sha256,
        },
        "locked_stage0_oracles": {
            "project_oracle": project_oracle_meta,
            "cre1_execution_oracle": cre1_oracle_meta,
            "cli_outcome_execution_oracle": cli_oracle_meta,
        },
        "family_repository_revisions": {
            "mncs-doctor": fam.git_head(doc_repo)[0],
            "mncs-cli": fam.git_head(cli_repo)[0],
            "mncs-language": fam.git_head(lang_repo)[0],
            "mncs-stdlib": fam.git_head(std_repo)[0],
            "mncs-vm": fam.git_head(vm_repo)[0],
        },
        "cases": case_reports,
        "summary": {
            "total_cases": len(case_reports),
            "positive_pass_matches_stage0": [
                k for k, v in case_reports.items() if v["verdict"] == "COMPILER_PASS_MATCHES_STAGE0"
            ],
            "negative_refusal_matches_stage0": [
                k for k, v in case_reports.items() if v["verdict"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"
            ],
            "discrepancies": [
                k for k, v in case_reports.items()
                if v["verdict"] not in ("COMPILER_PASS_MATCHES_STAGE0", "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE")
            ],
        },
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--compiler-artifact", type=Path, default=None)
    ap.add_argument("--compiler-provenance", type=Path, default=None)
    ap.add_argument("--expected-artifact-sha256", type=str, default=None)
    ap.add_argument("--compiler-role", type=str, default=None)
    ap.add_argument(
        "--compiler-generation",
        type=str,
        default="latest",
        help="Verified generation name (e.g. latest, gen3_17e820c, corrected_successor_a08ad74, frozen_stage1_stage2_821d913).",
    )
    ap.add_argument(
        "--development-candidate",
        action="store_true",
        help="Explicitly mark --compiler-artifact as an unverified development candidate.",
    )
    ap.add_argument(
        "--target",
        action="append",
        dest="targets",
        default=None,
        help="Optional target name filter (repeatable).",
    )
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    report = run_campaign(
        compiler_artifact_path=args.compiler_artifact,
        compiler_provenance_path=args.compiler_provenance,
        expected_artifact_sha256=args.expected_artifact_sha256,
        compiler_role=args.compiler_role,
        compiler_generation=args.compiler_generation,
        development_candidate=args.development_candidate,
        selected_targets=args.targets,
        output_path=args.output,
    )
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
