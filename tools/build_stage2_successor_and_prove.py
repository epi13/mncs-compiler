#!/usr/bin/env python3
"""Use the frozen <4096,1024> Stage-2 compiler (224ab854...) to build one successor
compiler from the corrected compiler source, then prove parent-vs-successor conformance
on all four family targets (proving unchanged cli-outcome 6/6 ExitClass parity)."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_source_ascii_loop_vm_emit as source_ascii_emit  # noqa: E402
import test_project as project  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402

BATCH = decl_vm.batch
FROZEN_STAGE2_EXPECTED_SHA256 = "224ab854912874e7435632fe0a2721d75aa62982e1197869f51f33d5b6d73bca"
FROZEN_PARENT_PROJECT_SHA256 = "8432231bd6e1b82ca7617faada363ac54c61e238d80a415fd516a08eca1d41b4"


def run_successor_campaign(
    *,
    parent_conformance_path: Path | None = None,
    output_path: Path | None = None,
    vm_step_budget: int = 100_000_000_000,
    compiler_cells_limit: int = 30_000_000,
) -> dict:
    started = time.monotonic()
    decl_vm.guard_host_memory()

    # 1. Verify frozen Stage-2 parent artifact against fixed-point receipt.
    fp_receipt_path = (ROOT / conf.FIXED_POINT_RECEIPT_REL).resolve()
    assert fp_receipt_path.is_file(), fp_receipt_path
    fp_receipt_bytes = fp_receipt_path.read_bytes()
    fp_receipt_sha256 = hashlib.sha256(fp_receipt_bytes).hexdigest()
    fp_receipt = json.loads(fp_receipt_bytes)

    parent_path = (BATCH.single_emit.MAIN_ROOT / conf.STAGE2_ARTIFACT_REL).resolve()
    assert parent_path.is_file(), parent_path
    parent_sha256 = compiler_diagnosis.file_sha256(parent_path)
    assert parent_sha256 == FROZEN_STAGE2_EXPECTED_SHA256, (parent_sha256, FROZEN_STAGE2_EXPECTED_SHA256)
    assert parent_sha256 == fp_receipt["stage2_compiler_artifact"]["artifact_sha256"]

    admit_parent = BATCH._admit_artifact(parent_path)
    assert admit_parent["ok"], admit_parent
    parent_artifact_id = admit_parent["output"]["artifact_id"]
    assert parent_artifact_id == fp_receipt["stage2_compiler_artifact"]["artifact_id"]

    # 2. Freeze corrected 13-module compiler manifest and verify project.mncs repair is present.
    sources = hosted._build_vm_emit_4096_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    assert total_pages <= 4096, (total_pages, "exceeds <4096,1024>")
    compiler_manifest = decl_vm.source_manifest(sources)
    manifest_sha256 = hashlib.sha256(
        json.dumps(compiler_manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert manifest_sha256 != fp_receipt["frozen_rebuild_input"]["compiler_source_manifest_sha256"], (
        "corrected manifest must differ from frozen Stage-2 parent manifest"
    )

    closure_source_summary = []
    for sid, _, raw in sources:
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": len(project.chunk(raw, 1024)),
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    project_entry = next(row for row in closure_source_summary if row["source_id"] == "08_project.mncs")
    assert project_entry["sha256"] != FROZEN_PARENT_PROJECT_SHA256, (
        "manifest does not contain the repaired src/compiler/project.mncs"
    )
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    wrapper_bytes = hosted.VM_EMIT_4096_CALLER_SOURCE
    selected_source_index = len(sources) - 1
    emitter_source_sha256 = compiler_diagnosis.file_sha256(ROOT / "src/compiler/vm_emit.mncs")
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff_sha256 = hashlib.sha256(
        subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    ).hexdigest()
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    vm_revision = BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    # 3. Manifest-keyed custody directory (never touches frozen Stage-1/Stage-2 files).
    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/hosted-project-emission-20261129"
        / f"successor-{manifest_sha256[:12]}"
    )
    custody_dir.mkdir(parents=True, exist_ok=True)
    batch_out_path = custody_dir / "successor_batch_out.checkpoint.json"
    batch_meta_path = custody_dir / "successor_batch_meta.checkpoint.json"
    successor_artifact_path = custody_dir / "vm_emit_4096_1024_successor_from_stage2.artifact.json"
    successor_provenance_path = successor_artifact_path.with_suffix(".artifact.provenance.json")
    peak_report_path = Path("/tmp/stage2-successor-cell-peak-report.json")

    expected_checkpoint_key = {
        "producer_artifact_sha256": parent_sha256,
        "producer_artifact_id": parent_artifact_id,
        "compiler_source_manifest_sha256": manifest_sha256,
        "target_callable": hosted.VM_EMIT_4096_CALLER_TARGET,
    }

    reused_checkpoint = False
    if batch_out_path.is_file() and batch_meta_path.is_file():
        meta = json.loads(batch_meta_path.read_text(encoding="utf-8"))
        if all(meta.get(k) == v for k, v in expected_checkpoint_key.items()):
            reused_checkpoint = True
            succ_rss = meta["peak_rss_bytes"]
            succ_elapsed = meta["execution_wall_seconds"]

    if not reused_checkpoint:
        if peak_report_path.exists():
            peak_report_path.unlink()
        frozen_compiler_args = hosted._build_project_args(sources, selected_source_index, stride=1024) + [
            hosted._semantic_id_wire_value(hosted.VM_EMIT_4096_CALLER_TARGET),
        ]
        _, succ_rss, succ_elapsed = hosted._run_vm_one_shot_to_file(
            parent_path,
            hosted.VM_EMIT_4096_CALLER_MODULE,
            hosted.VM_EMIT_4096_CALLER_FN,
            frozen_compiler_args,
            batch_out_path,
            step_budget=vm_step_budget,
            max_memory_cells=compiler_cells_limit,
            workload_profile="compiler",
            peak_report_path=peak_report_path,
        )
        batch_meta_path.write_text(json.dumps({
            **expected_checkpoint_key,
            "peak_rss_bytes": succ_rss,
            "execution_wall_seconds": round(succ_elapsed, 4),
        }, indent=2) + "\n", encoding="utf-8")

    # 4. Decode and seal the generated successor immediately.
    succ_res, wire_type_id, wire_sha = hosted._load_vm_batch_decoded_streaming(batch_out_path)
    succ_usage = succ_res.get("record", {}).get("usage", {})
    succ_outcome = succ_res.get("outcome", {}).get("kind")
    generation_info = {
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "reused_verified_checkpoint": reused_checkpoint,
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": succ_res.get("record", {}).get("resource_limits"),
        "outcome": succ_outcome,
        "steps": succ_usage.get("steps"),
        "max_memory_cells": succ_usage.get("max_memory_cells"),
        "peak_rss_bytes": succ_rss,
        "execution_wall_seconds": round(succ_elapsed, 4),
    }
    if succ_outcome != "completed":
        report = {
            "status": "successor_vm_budget_exhausted",
            "successor_generation": generation_info,
            "failure_outcome": succ_res.get("outcome"),
        }
        if peak_report_path.is_file():
            report["cell_peak_report"] = json.loads(peak_report_path.read_text(encoding="utf-8"))
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report

    emitted_succ = succ_res["record"]["returned"][0]
    return_digest = succ_res["record"].get("return_digest")
    del succ_res
    gc.collect()
    assert emitted_succ["ok"] is True, BATCH._emit_detail_summary(emitted_succ)
    generation_info.update({
        "wire_result_sha256": wire_sha,
        "return_digest": return_digest,
        "result_type_identity": wire_type_id,
        "emitted_function_count": emitted_succ["function_count"],
        "emitted_record_type_count": emitted_succ["record_type_count"],
        "emitted_finite_type_count": emitted_succ["finite_type_count"],
        "emitted_block_count": emitted_succ["block_count"],
        "emitted_instruction_count": emitted_succ["instruction_count"],
    })

    succ_artifact = native_vm_artifact.package_native_vm_artifact(
        emitted_succ,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_succ
    gc.collect()
    ssa_mod = source_ascii_emit._extract_dag_module(succ_artifact)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)
    del ssa_mod
    gc.collect()

    succ_artifact_sha256, succ_artifact_len = hosted._stream_write_json_sha256(
        succ_artifact, successor_artifact_path,
    )
    succ_artifact_id = succ_artifact["artifact_id"]
    succ_callable_count = len(succ_artifact["callables"])
    succ_generic_count = len(succ_artifact.get("generic_entrypoints", []))
    del succ_artifact
    gc.collect()

    admit_succ = BATCH._admit_artifact(successor_artifact_path)
    assert admit_succ["ok"], admit_succ
    assert admit_succ["output"]["artifact_id"] == succ_artifact_id

    succ_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "stage": "vm_generated_stage2_successor",
        "artifact_path": str(successor_artifact_path),
        "artifact_id": succ_artifact_id,
        "artifact_sha256": succ_artifact_sha256,
        "artifact_bytes": succ_artifact_len,
        "wire_result_sha256": wire_sha,
        "return_digest": return_digest,
        "compiler_source_manifest_sha256": manifest_sha256,
        "project_source_sha256": project_entry["sha256"],
        "closure_sources": closure_source_summary,
        "producer_artifact_path": str(parent_path),
        "producer_artifact_id": parent_artifact_id,
        "producer_artifact_sha256": parent_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
        "successor_fixed_point_status": "untested",
    }
    successor_provenance_path.write_text(json.dumps(succ_provenance, indent=2) + "\n", encoding="utf-8")

    # Clean up 782 MiB raw batch checkpoint once sealed & admitted.
    for p in (batch_out_path, batch_meta_path):
        if p.exists():
            p.unlink()

    # 5. Run family conformance on parent (reuse verified before-case if supplied) and successor.
    if parent_conformance_path is not None and parent_conformance_path.is_file():
        parent_conf = json.loads(parent_conformance_path.read_text(encoding="utf-8"))
        assert parent_conf["compiler_under_test"]["artifact_sha256"] == parent_sha256
    else:
        parent_conf = conf.run_campaign(compiler_role="frozen_stage2_4096_1024")

    successor_conf = conf.run_campaign(
        compiler_artifact_path=successor_artifact_path,
        compiler_provenance_path=successor_provenance_path,
        expected_artifact_sha256=succ_artifact_sha256,
        compiler_role="vm_generated_stage2_successor_4096_1024",
    )

    assert successor_conf["cases"]["cli-outcome"]["verdict"] == "COMPILER_PASS_MATCHES_STAGE0", successor_conf["cases"]["cli-outcome"]
    assert successor_conf["cases"]["cli-outcome"]["vm_execution"]["all_6_exit_class_variants_matched_locked_stage0"] is True
    assert successor_conf["cases"]["lang-cre1-combine"]["verdict"] == "COMPILER_PASS_MATCHES_STAGE0", successor_conf["cases"]["lang-cre1-combine"]
    assert successor_conf["cases"]["lang-cre1-combine"]["vm_execution"]["all_9_combinations_matched_locked_stage0"] is True
    assert successor_conf["cases"]["lang-cre1-non-exhaustive"]["verdict"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"
    assert successor_conf["cases"]["doctor-healthy-pair-bare-use"]["verdict"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"
    assert parent_conf["cases"]["cli-outcome"]["verdict"] == "COMPILER_DISCREPANCY_REFUSED_VALID_STAGE0"

    def compact_case(row: dict) -> dict:
        out = {
            "verdict": row["verdict"],
            "phases": row["phases"],
            "compiler_steps": row["compiler_run"]["steps"],
            "compiler_max_memory_cells": row["compiler_run"]["max_memory_cells"],
            "compiler_elapsed_seconds": row["compiler_run"]["elapsed_seconds"],
            "emitted_ok": row["compiler_run"]["emitted_ok"],
        }
        if "generated_application" in row:
            out["generated_application"] = row["generated_application"]
        if "vm_execution" in row:
            out["vm_execution"] = {
                k: v for k, v in row["vm_execution"].items() if k not in ("combinations", "variants")
            }
            if "variants" in row["vm_execution"]:
                out["exit_codes"] = {v["variant"]: v["returned"] for v in row["vm_execution"]["variants"]}
        if "compiler_project_diagnostic" in row:
            out["diagnostics"] = row["compiler_project_diagnostic"].get("diagnostics", [])
        return out

    report = {
        "schema_version": "mncs.compiler.stage2-successor-conformance/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "passed",
        "compiler_revision": compiler_revision,
        "parent_frozen_stage2": {
            "fixed_point_receipt_path": conf.FIXED_POINT_RECEIPT_REL,
            "fixed_point_receipt_sha256": fp_receipt_sha256,
            "artifact_path": str(parent_path),
            "artifact_id": parent_artifact_id,
            "artifact_sha256": parent_sha256,
            "project_source_sha256": FROZEN_PARENT_PROJECT_SHA256,
            "manifest_sha256": fp_receipt["frozen_rebuild_input"]["compiler_source_manifest_sha256"],
        },
        "successor_compiler": {
            "artifact_path": str(successor_artifact_path),
            "provenance_path": str(successor_provenance_path),
            "artifact_id": succ_artifact_id,
            "artifact_sha256": succ_artifact_sha256,
            "artifact_bytes": succ_artifact_len,
            "callable_count": succ_callable_count,
            "generic_entrypoint_count": succ_generic_count,
            "project_source_sha256": project_entry["sha256"],
            "manifest_sha256": manifest_sha256,
            "total_pages": total_pages,
            "canonical_vm_admission": "PASS",
            "successor_fixed_point_status": "untested",
        },
        "successor_generation_vm": generation_info,
        "canonical_vm": successor_conf["canonical_vm"],
        "locked_stage0_oracles": successor_conf["locked_stage0_oracles"],
        "family_repository_revisions": successor_conf["family_repository_revisions"],
        "parent_vs_successor": {
            name: {
                "sources": successor_conf["cases"][name]["sources"],
                "locked_stage0_valid": successor_conf["cases"][name]["locked_stage0_oracle"]["valid"],
                "parent": compact_case(parent_conf["cases"][name]),
                "successor": compact_case(successor_conf["cases"][name]),
            }
            for name in (
                "cli-outcome",
                "lang-cre1-combine",
                "lang-cre1-non-exhaustive",
                "doctor-healthy-pair-bare-use",
            )
        },
        "summary": {
            "parent": parent_conf["summary"],
            "successor": successor_conf["summary"],
            "cli_outcome_fixed_by_vm_generated_successor": True,
            "authoritative_fixed_point_unchanged": True,
            "successor_fixed_point_status": "untested",
            "canonical_compiler_promotion_claimed": False,
        },
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--parent-conformance", type=Path, default=None)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    report = run_successor_campaign(
        parent_conformance_path=args.parent_conformance,
        output_path=args.output,
    )
    print(json.dumps(report["summary"], indent=2))
    return 0 if report.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
