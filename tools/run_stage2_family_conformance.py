#!/usr/bin/env python3
"""Post-fixed-point family conformance campaign using the custodied Stage-2 compiler.

Runs four existing family targets from tools/run_family_campaign.py through:
  1. Independent locked Stage-0 oracle (6a3f6907),
  2. Custodied frozen Stage-2 compiler (vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json),
  3. Fresh canonical mncs-vm execution of each Stage-2-generated positive application,
  4. Optional post-fix verification of cli-outcome through the corrected project.mncs source
     (explicitly attributed separately from the frozen Stage-2 artifact).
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

SEM = decl_vm.sem
BATCH = decl_vm.batch

FIXED_POINT_RECEIPT_REL = "evidence/self-host-stage1-stage2-vm-emit-4096-fixed-point-20261210.json"
STAGE2_ARTIFACT_REL = (
    ".build/artifact-custody/hosted-project-emission-20261129/"
    "vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json"
)

EVIDENCE_VARIANTS = [(0, "PASS"), (1, "FAIL"), (2, "UNKNOWN")]
EXIT_CLASS_VARIANTS = [
    (0, "Success", 0),
    (1, "SemanticFail", 1),
    (2, "Incomplete", 2),
    (3, "Usage", 64),
    (4, "Unavailable", 69),
    (5, "Internal", 70),
]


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


def _stage0_exec_cre1(lang_repo: Path, ev_tid: str, ev_vids: dict[int, str]) -> dict[tuple[int, int], tuple[str, int]]:
    mncs_bin = lang_repo / "target/release/mncs"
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
    return results


def _stage0_exec_cli_outcome(cli_repo: Path, std_repo: Path, ec_tid: str, ec_vids: dict[int, str]) -> dict[int, tuple[object, int]]:
    oracle = single_emit.Stage0ModuleOracle(
        "mncs.cli.outcome.v1",
        [cli_repo / "src", std_repo / "library"],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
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
        return results
    finally:
        oracle.close()


def _stage2_project_diagnostic(
    stage2_path: Path, srcs: list[tuple[str, Path, bytes]], target_idx: int,
) -> dict:
    vm = hosted.VmSessionWithBudget(stage2_path)
    try:
        args = hosted._build_project_args(srcs, target_idx, stride=1024)
        res = vm.call_with_budget(
            "mncs.compiler.project.v1",
            "compile_project_target_with_context",
            args,
            type_arguments=[SEM.nat_arg(4096), SEM.nat_arg(1024)],
            step_budget=50_000_000,
        )
        assert res["outcome"]["kind"] == "completed", res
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
            "valid": dec["valid"],
            "value_ssa_valid": dec["value_ssa_valid"],
            "diagnostics": diags,
        }
    finally:
        vm.close()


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


def _verify_corrected_cli_outcome(
    cli_srcs: list[tuple[str, Path, bytes]],
    ec_tid: str,
    ec_vids: dict[int, str],
    s0_exit_results: dict[int, tuple[object, int]],
    compiler_revision: str,
    stage0_revision: str,
    emitter_source_sha256: str,
) -> dict:
    """Compile unchanged cli-outcome using the corrected src/compiler/project.mncs via
    the independent candidate emitter, seal it, admit in fresh VM, and verify all 6 ExitClass variants."""
    custody_probe = (
        BATCH.single_emit.MAIN_ROOT / ".build/artifact-custody/hosted-project-emission-20261129"
        / "mncs-compiler-stage0-probe-iterative-compact-response"
    )
    assert custody_probe.is_file(), custody_probe
    probe_sha = compiler_diagnosis.file_sha256(custody_probe)
    assert probe_sha != compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)

    previous_probe = BATCH.single_emit.PROBE_BIN
    BATCH.single_emit.PROBE_BIN = custody_probe
    try:
        response, metrics = decl_vm.run_request(
            "mncs:0.2:function:mncs.cli.outcome.v1::exit_code",
            cli_srcs,
            1024,
            50_000_000,
        )
    finally:
        BATCH.single_emit.PROBE_BIN = previous_probe
    assert response is not None and response.get("status") == "returned", response
    emitted = response["returned"][0]
    assert emitted["ok"] is True, BATCH._emit_detail_summary(emitted)

    digests = [(sid, hashlib.sha256(raw).hexdigest()) for sid, _, raw in cli_srcs]
    artifact = native_vm_artifact.package_native_vm_artifact(
        emitted,
        cli_srcs[-1][2],
        allow_multi_module=True,
        closure_source_digests=digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<1024,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    with tempfile.TemporaryDirectory(prefix="mncs_cli_outcome_fixed_") as td:
        art_path = Path(td) / "cli_outcome_exit_code.artifact.json"
        art_bytes = json.dumps(artifact, sort_keys=True, separators=(",", ":")).encode()
        art_path.write_bytes(art_bytes)
        admit = BATCH._admit_artifact(art_path)
        assert admit["ok"], admit
        vm = single_emit.FreshVmSession(art_path)
        variant_rows = []
        try:
            for disc, name, expected in EXIT_CLASS_VARIANTS:
                r = vm.call("mncs.cli.outcome.v1", "exit_code", [_finite_arg(ec_tid, ec_vids[disc], disc)])
                assert r["outcome"]["kind"] == "completed", (name, r)
                w = r["execution"]["returned"][0]
                val = SEM.decode(w)
                tid = hosted.scalar_type_identity(w)
                s0_tid, s0_val = s0_exit_results[disc]
                assert val == s0_val == expected, (name, val, s0_val, expected)
                assert tid == s0_tid, (name, tid, s0_tid)
                variant_rows.append({
                    "variant": name,
                    "discriminant": disc,
                    "returned": val,
                    "type_identity": tid,
                    "matches_locked_stage0": True,
                    "steps": r["record"]["usage"]["steps"],
                    "max_memory_cells": r["record"]["usage"]["max_memory_cells"],
                })
        finally:
            vm.close()
    return {
        "compiler_role": "corrected_source_candidate_emitter_not_frozen_stage2",
        "compiler_source_project_sha256": compiler_diagnosis.file_sha256(ROOT / "src/compiler/project.mncs"),
        "candidate_probe_sha256": probe_sha,
        "emitted_ok": True,
        "emitted_function_count": emitted["function_count"],
        "emitted_record_type_count": emitted["record_type_count"],
        "emitted_finite_type_count": emitted["finite_type_count"],
        "generated_artifact_id": artifact["artifact_id"],
        "generated_artifact_sha256": hashlib.sha256(art_bytes).hexdigest(),
        "vm_admission": "PASS",
        "all_6_exit_class_variants_passed": True,
        "vm_peak_rss_bytes": vm.peak_rss_bytes,
        "vm_elapsed_seconds": round(vm.elapsed_s, 4),
        "variants": variant_rows,
    }


def run_campaign(*, output_path: Path | None = None, verify_cli_fix: bool = True) -> dict:
    started = time.monotonic()
    ws = fam.resolve_workspace_root(ROOT)
    doc_repo = fam.resolve_workspace_repository(ws, "mncs-doctor")
    cli_repo = fam.resolve_workspace_repository(ws, "mncs-cli")
    lang_repo = fam.resolve_workspace_repository(ws, "mncs-language")
    std_repo = fam.resolve_workspace_repository(ws, "mncs-stdlib")

    # 1. Verify frozen Stage-2 artifact against fixed-point receipt and admit in canonical VM.
    fp_receipt_path = (ROOT / FIXED_POINT_RECEIPT_REL).resolve()
    assert fp_receipt_path.is_file(), fp_receipt_path
    fp_receipt_bytes = fp_receipt_path.read_bytes()
    fp_receipt_sha256 = hashlib.sha256(fp_receipt_bytes).hexdigest()
    fp_receipt = json.loads(fp_receipt_bytes)

    stage2_path = (BATCH.single_emit.MAIN_ROOT / STAGE2_ARTIFACT_REL).resolve()
    assert stage2_path.is_file(), stage2_path
    stage2_sha256 = compiler_diagnosis.file_sha256(stage2_path)
    expected_s2 = fp_receipt["stage2_compiler_artifact"]
    assert stage2_sha256 == expected_s2["artifact_sha256"], (stage2_sha256, expected_s2["artifact_sha256"])

    admit_s2 = BATCH._admit_artifact(stage2_path)
    assert admit_s2["ok"], admit_s2
    stage2_artifact_id = admit_s2["output"]["artifact_id"]
    assert stage2_artifact_id == expected_s2["artifact_id"], (stage2_artifact_id, expected_s2["artifact_id"])

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    vm_revision = BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    emitter_source_sha256 = compiler_diagnosis.file_sha256(ROOT / "src/compiler/vm_emit.mncs")

    # Build unchanged source manifests from run_family_campaign inventory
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

    # 2. Preflight locked Stage-0 oracle on all 4 targets
    s0_doc = _stage0_project_oracle(doc_srcs[1][2].decode(), {"healthy.lib": doc_srcs[0][2].decode()})
    s0_cli = _stage0_project_oracle(cli_srcs[1][2].decode(), {"mncs.std.application.v1": cli_srcs[0][2].decode()})
    s0_cre1_pos = _stage0_project_oracle(cre1_pos_srcs[0][2].decode(), {})
    s0_cre1_neg = _stage0_project_oracle(cre1_neg_srcs[0][2].decode(), {})

    ev_ft = next(
        ft for ft in s0_cre1_pos["program"]["finite_types"] if ft["name"] == "Evidence"
    )
    ev_tid = ev_ft["identity"]
    ev_vids = {v["discriminant"]: v["identity"] for v in ev_ft["variants"]}
    ec_ft = next(
        ft for ft in s0_cli["program"]["finite_types"] if ft["name"] == "ExitClass"
    )
    ec_tid = ec_ft["identity"]
    ec_vids = {v["discriminant"]: v["identity"] for v in ec_ft["variants"]}
    s0_cre1_exec = _stage0_exec_cre1(lang_repo, ev_tid, ev_vids)
    s0_cli_exec = _stage0_exec_cli_outcome(cli_repo, std_repo, ec_tid, ec_vids)

    # 3. Run all 4 targets through frozen custodied Stage-2 compiler
    target_specs = [
        ("doctor-healthy-pair-bare-use", "mncs-doctor", doc_srcs, 1, "mncs:0.2:function:healthy.main::run", s0_doc),
        ("cli-outcome", "mncs-cli", cli_srcs, 1, "mncs:0.2:function:mncs.cli.outcome.v1::exit_code", s0_cli),
        ("lang-cre1-combine", "mncs-language", cre1_pos_srcs, 0, "mncs:0.2:function:examples.cre1::candidate", s0_cre1_pos),
        ("lang-cre1-non-exhaustive", "mncs-language", cre1_neg_srcs, 0, "mncs:0.2:function:examples.cre1_non_exhaustive::candidate", s0_cre1_neg),
    ]

    case_reports: dict[str, dict] = {}
    for name, repo_name, srcs, target_idx, target_callable, s0_oracle in target_specs:
        args = hosted._build_project_args(srcs, target_idx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        res, rss, elapsed = hosted._run_vm_one_shot(
            stage2_path,
            hosted.VM_EMIT_4096_CALLER_MODULE,
            hosted.VM_EMIT_4096_CALLER_FN,
            args,
            step_budget=500_000_000,
            max_memory_cells=30_000_000,
            workload_profile="compiler",
        )
        outcome = res.get("outcome", {}).get("kind")
        usage = res.get("record", {}).get("usage", {})
        emitted = hosted._decode_vm_batch_value(res["record"]["returned"][0]) if outcome == "completed" else None

        row: dict = {
            "slice_name": name,
            "repository": repo_name,
            "classification": "unmodified-real-source",
            "target_callable": target_callable,
            "compiler_role": "frozen_stage2_4096_1024",
            "compiler_artifact_id": stage2_artifact_id,
            "compiler_artifact_sha256": stage2_sha256,
            "sources": _source_manifest_entries(srcs, ws),
            "locked_stage0_oracle": {
                "valid": s0_oracle.get("valid"),
                "diagnostics": s0_oracle.get("diagnostics", []),
            },
            "phases": {
                "source_resolution": "passed",
                "compiler_proof_or_lowering": None,
                "vm_admission": None,
                "vm_execution": None,
            },
            "stage2_compile": {
                "vm_outcome": outcome,
                "steps": usage.get("steps"),
                "max_memory_cells": usage.get("max_memory_cells"),
                "peak_rss_bytes": rss,
                "elapsed_seconds": round(elapsed, 4),
                "emitted_ok": emitted["ok"] if emitted else False,
            },
        }

        if emitted and emitted["ok"]:
            row["phases"]["compiler_proof_or_lowering"] = "passed"
            row["stage2_compile"].update({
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
                emitter_source_sha256=fp_receipt["emitter_source_sha256"],
                compiler_revision=fp_receipt["compiler_revision"],
                stage0_revision=stage0_revision,
            )
            with tempfile.TemporaryDirectory(prefix=f"mncs_s2_{name}_") as td:
                app_path = Path(td) / f"{name}.artifact.json"
                app_bytes = json.dumps(app_art, sort_keys=True, separators=(",", ":")).encode()
                app_path.write_bytes(app_bytes)
                admit_app = BATCH._admit_artifact(app_path)
                row["phases"]["vm_admission"] = "passed" if admit_app["ok"] else "refused"
                assert admit_app["ok"], admit_app
                row["generated_application"] = {
                    "artifact_id": app_art["artifact_id"],
                    "artifact_sha256": hashlib.sha256(app_bytes).hexdigest(),
                    "artifact_bytes": len(app_bytes),
                    "declaring_modules": sorted({c["module"] for c in app_art["callables"]}),
                }
                if name == "lang-cre1-combine":
                    vm_app = single_emit.FreshVmSession(app_path)
                    combos = []
                    try:
                        for ld, lname in EVIDENCE_VARIANTS:
                            for rd, rname in EVIDENCE_VARIANTS:
                                r = vm_app.call(
                                    "examples.cre1",
                                    "candidate",
                                    [_finite_arg(ev_tid, ev_vids[ld], ld), _finite_arg(ev_tid, ev_vids[rd], rd)],
                                )
                                assert r["outcome"]["kind"] == "completed", (lname, rname, r)
                                w = r["execution"]["returned"][0]
                                tid = w["finite"]["type_identity"]
                                disc = w["finite"]["discriminant"]
                                s0_tid, s0_disc = s0_cre1_exec[(ld, rd)]
                                assert disc == s0_disc, (lname, rname, disc, s0_disc)
                                assert tid == s0_tid, (lname, rname, tid, s0_tid)
                                combos.append({
                                    "left": lname,
                                    "right": rname,
                                    "returned_discriminant": disc,
                                    "returned_variant": EVIDENCE_VARIANTS[disc][1],
                                    "type_identity": tid,
                                    "matches_locked_stage0": True,
                                    "steps": r["record"]["usage"]["steps"],
                                    "max_memory_cells": r["record"]["usage"]["max_memory_cells"],
                                })
                    finally:
                        vm_app.close()
                    row["phases"]["vm_execution"] = "passed"
                    row["vm_execution"] = {
                        "cases_passed": len(combos),
                        "all_9_combinations_matched_locked_stage0": True,
                        "vm_peak_rss_bytes": vm_app.peak_rss_bytes,
                        "vm_elapsed_seconds": round(vm_app.elapsed_s, 4),
                        "combinations": combos,
                    }
                    row["verdict"] = "STAGE2_PASS_MATCHES_STAGE0"
        else:
            row["phases"]["compiler_proof_or_lowering"] = "refused"
            row["phases"]["vm_admission"] = "not_run"
            row["phases"]["vm_execution"] = "not_run"
            row["stage2_compile"]["emitted_detail"] = BATCH._emit_detail_summary(emitted) if emitted else None
            row["stage2_project_diagnostic"] = _stage2_project_diagnostic(stage2_path, srcs, target_idx)
            if not s0_oracle.get("valid"):
                row["verdict"] = "STAGE2_REFUSED_MATCHES_STAGE0_NEGATIVE"
            else:
                row["verdict"] = "STAGE2_DISCREPANCY_REFUSED_VALID_STAGE0"

        case_reports[name] = row

    post_fix_cli = None
    if verify_cli_fix:
        post_fix_cli = _verify_corrected_cli_outcome(
            cli_srcs, ec_tid, ec_vids, s0_cli_exec, compiler_revision, stage0_revision, emitter_source_sha256,
        )

    report = {
        "schema_version": "mncs.compiler.stage2-family-conformance/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_revision": compiler_revision,
        "frozen_stage2_compiler": {
            "fixed_point_receipt_path": FIXED_POINT_RECEIPT_REL,
            "fixed_point_receipt_sha256": fp_receipt_sha256,
            "artifact_path": str(stage2_path),
            "artifact_id": stage2_artifact_id,
            "artifact_sha256": stage2_sha256,
            "origin_compiler_revision": fp_receipt["compiler_revision"],
            "origin_manifest_sha256": fp_receipt["frozen_rebuild_input"]["compiler_source_manifest_sha256"],
            "canonical_vm_admission": "PASS",
        },
        "canonical_vm": {
            "revision": vm_revision,
            "bin": str(BATCH.single_emit.VM_BIN),
            "sha256": vm_sha256,
        },
        "locked_stage0_oracle": {
            "revision": stage0_revision,
            "bin": str(decl_vm.LOCKED_ORACLE_PROBE),
            "sha256": locked_oracle_sha256,
        },
        "family_repository_revisions": {
            "mncs-doctor": fam.git_head(doc_repo)[0],
            "mncs-cli": fam.git_head(cli_repo)[0],
            "mncs-language": fam.git_head(lang_repo)[0],
            "mncs-stdlib": fam.git_head(std_repo)[0],
        },
        "cases": case_reports,
        "summary": {
            "total_cases": len(case_reports),
            "stage2_positive_pass_matches_stage0": [
                k for k, v in case_reports.items() if v["verdict"] == "STAGE2_PASS_MATCHES_STAGE0"
            ],
            "stage2_negative_refusal_matches_stage0": [
                k for k, v in case_reports.items() if v["verdict"] == "STAGE2_REFUSED_MATCHES_STAGE0_NEGATIVE"
            ],
            "stage2_discrepancies": [
                k for k, v in case_reports.items() if v["verdict"] == "STAGE2_DISCREPANCY_REFUSED_VALID_STAGE0"
            ],
        },
        "discrepancy_resolution": {
            "case": "cli-outcome",
            "root_cause": (
                "src/compiler/project.mncs skipped aliased use declarations (use mncs.std.application.v1 as app) "
                "when resolving unqualified nominal type spans (span.kind == 5), causing ProofFailed at "
                "ApplicationExit { ... } (bytes 2932..2947) even though locked Stage-0 resolves unqualified "
                "nominal types from aliased imports unless ambiguous."
            ),
            "owning_file": "src/compiler/project.mncs",
            "native_regression_suite": "tests/project_aliased_unqualified_nominal_suite.mncs",
            "corrected_compiler_cli_outcome_verification": post_fix_cli,
        },
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=None)
    ap.add_argument("--no-cli-fix-check", action="store_true")
    args = ap.parse_args()
    report = run_campaign(output_path=args.output, verify_cli_fix=not args.no_cli_fix_check)
    print(json.dumps(report["summary"], indent=2))
    if report["discrepancy_resolution"]["corrected_compiler_cli_outcome_verification"]:
        c = report["discrepancy_resolution"]["corrected_compiler_cli_outcome_verification"]
        print("corrected cli-outcome:", c["all_6_exit_class_variants_passed"], "artifact_id=", c["generated_artifact_id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
