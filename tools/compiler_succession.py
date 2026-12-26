#!/usr/bin/env python3
"""Generalized self-hosted MNCS compiler succession workflow.

Supports selecting any digest-verified parent compiler generation (by matrix
generation name or explicit artifact/provenance paths), preflighting the
current compiler source closure and per-module capacity headroom, building the
next <4096,1024> compiler generation with cryptographically bound resumable
checkpoints, and verifying its byte-identical self-rebuild fixed point.
"""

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
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import native_vm_artifact  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_source_ascii_loop_vm_emit as source_ascii_emit  # noqa: E402
import test_project as project  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402

BATCH = decl_vm.batch

DEFAULT_VM_STEP_BUDGET = 100_000_000_000
DEFAULT_COMPILER_CELLS_LIMIT = 30_000_000
DEFAULT_SPECIALIZATION = "<4096,1024>"
PER_MODULE_PAGE_CEILING = 1024
TOTAL_PAGE_CEILING = 4096
MODULE_PRESSURE_WARN_PCT = 85.0
MODULE_PRESSURE_CRITICAL_PCT = 95.0

KNOWN_PARENT_ARTIFACTS: dict[str, dict[str, str]] = {
    "frozen_stage2": {
        "generation": "frozen_stage2_20261206",
        "artifact_rel": ".build/artifact-custody/hosted-project-emission-20261129/vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json",
        "receipt_rel": "evidence/self-host-stage1-vm-emit-4096-1024-20261206.json",
        "expected_sha256": "224ab854912874e7435632fe0a2721d75aa62982e1197869f51f33d5b6d73bca",
    },
    "corrected_successor_a08ad74": {
        "generation": "corrected_successor_a08ad74",
        "artifact_rel": ".build/artifact-custody/hosted-project-emission-20261129/successor-24e9dd7de563/vm_emit_4096_1024_successor_from_stage2.artifact.json",
        "receipt_rel": "evidence/stage2-successor-fixed-point-20261212.json",
        "expected_sha256": "707a6f58202719d8246727551623217a468128cd25153053598d79b5d4fdfbae",
    },
    "gen3_17e820c": {
        "generation": "gen3_17e820c",
        "artifact_rel": ".build/artifact-custody/compiler-succession/gen-1f63ce432553-from-707a6f582027/vm_emit_4096_1024_gen_1f63ce432553.artifact.json",
        "receipt_rel": "evidence/stage2-gen3-17e820c-fixed-point-and-parity-20261214.json",
        "expected_sha256": "7d7492686966b12d6a5e0b27a7e11bf816effd43e1cd29618de1d2caf911a73b",
    },
    "gen4_b5b93b4": {
        "generation": "gen4_b5b93b4",
        "artifact_rel": ".build/artifact-custody/compiler-succession/gen-f9bcac7876f2-from-7d7492686966/vm_emit_4096_1024_gen_f9bcac7876f2.artifact.json",
        "receipt_rel": "evidence/stage2-gen4-b5b93b4-fixed-point-20261216.json",
        "expected_sha256": "356c921302118eed87c085745e2ce5fc0170c37bdb2e61af0ac52ef704727601",
    },
    "gen5_c0a09e7": {
        "generation": "gen5_c0a09e7",
        "artifact_rel": ".build/artifact-custody/compiler-succession/gen-2c8b6671ef3d-from-356c92130211/vm_emit_4096_1024_gen_2c8b6671ef3d.artifact.json",
        "receipt_rel": "evidence/stage2-gen5-c0a09e7-fixed-point-20261218.json",
        "expected_sha256": "634906126fa96e6ee1a98783b69abe86bd218948230df2b9c43b1654e7b583dc",
    },
    "gen6_35b9065": {
        "generation": "gen6_35b9065",
        "artifact_rel": ".build/artifact-custody/compiler-succession/gen-d28e10316bda-from-634906126fa9/vm_emit_4096_1024_gen_d28e10316bda.artifact.json",
        "receipt_rel": "evidence/stage2-gen6-35b9065-fixed-point-20261220.json",
        "expected_sha256": "f21568284291d2cda892f7a9911b3317f85d29e3ede15bb6c87dbaef67073bfa",
    },
    "gen7_e16b2a4": {
        "generation": "gen7_e16b2a4",
        "artifact_rel": ".build/artifact-custody/compiler-succession/gen-34c4c06c4487-from-f21568284291/vm_emit_4096_1024_gen_34c4c06c4487.artifact.json",
        "receipt_rel": "evidence/stage2-gen7-e16b2a4-fixed-point-20261221.json",
        "expected_sha256": "93a3e0c68825f0e6869a24589fb1d55c87eeaae80fe5c61ffc5031dc7ffa99e4",
    },
}


def compute_module_capacity_pressure(
    closure_source_summary: list[dict[str, Any]],
    *,
    per_module_ceiling: int = PER_MODULE_PAGE_CEILING,
    total_ceiling: int = TOTAL_PAGE_CEILING,
) -> dict[str, Any]:
    """Compute per-module and total page headroom and pressure warnings."""
    total_pages = sum(int(row["pages"]) for row in closure_source_summary)
    modules: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    highest: dict[str, Any] | None = None

    for row in closure_source_summary:
        pages = int(row["pages"])
        headroom = per_module_ceiling - pages
        pct = round((pages / per_module_ceiling) * 100.0, 2)
        level = "ok"
        if pages > per_module_ceiling:
            level = "exceeded"
        elif pct >= MODULE_PRESSURE_CRITICAL_PCT:
            level = "critical"
        elif pct >= MODULE_PRESSURE_WARN_PCT:
            level = "warning"
        entry = {
            "source_id": row["source_id"],
            "bytes": int(row["bytes"]),
            "pages": pages,
            "per_module_ceiling": per_module_ceiling,
            "headroom_pages": headroom,
            "utilization_pct": pct,
            "pressure_level": level,
        }
        modules.append(entry)
        if highest is None or pages > highest["pages"]:
            highest = entry
        if level != "ok":
            warnings.append({
                "scope": "per_module_page_ceiling",
                "source_id": row["source_id"],
                "pages": pages,
                "ceiling": per_module_ceiling,
                "headroom_pages": headroom,
                "utilization_pct": pct,
                "pressure_level": level,
            })

    total_pct = round((total_pages / total_ceiling) * 100.0, 2)
    total_headroom = total_ceiling - total_pages
    total_level = (
        "exceeded"
        if total_pages > total_ceiling
        else ("critical" if total_pct >= MODULE_PRESSURE_CRITICAL_PCT else ("warning" if total_pct >= MODULE_PRESSURE_WARN_PCT else "ok"))
    )
    if total_level != "ok":
        warnings.append({
            "scope": "total_project_page_ceiling",
            "pages": total_pages,
            "ceiling": total_ceiling,
            "headroom_pages": total_headroom,
            "utilization_pct": total_pct,
            "pressure_level": total_level,
        })

    return {
        "per_module_page_ceiling": per_module_ceiling,
        "total_page_ceiling": total_ceiling,
        "total_pages": total_pages,
        "total_headroom_pages": total_headroom,
        "total_utilization_pct": total_pct,
        "total_pressure_level": total_level,
        "highest_pressure_module": highest,
        "warnings": warnings,
        "modules": modules,
    }


def resolve_parent_generation(
    *,
    parent_generation: str = "latest",
    parent_artifact: Path | None = None,
    parent_receipt: Path | None = None,
    expected_parent_sha256: str | None = None,
) -> dict[str, Any]:
    """Resolve and cryptographically verify the executing parent compiler."""
    info = compiler_generations.resolve_compiler_generation(
        generation=parent_generation,
        checkout=ROOT,
        custody_root=BATCH.single_emit.MAIN_ROOT,
        compiler_artifact_path=parent_artifact,
        expected_artifact_sha256=expected_parent_sha256,
        verify_vm_admission=True,
    )
    receipt_info = info.get("fixed_point_receipt") or {}
    if parent_receipt is not None:
        resolved_req = parent_receipt.resolve()
        actual_rec = (ROOT / receipt_info["path"]).resolve() if receipt_info.get("path") else None
        if actual_rec is not None and resolved_req != actual_rec:
            raise compiler_generations.GenerationVerificationError(
                f"parent_receipt {resolved_req} disagrees with verified receipt {actual_rec}"
            )
    return {
        "generation": info["generation"],
        "generation_kind": info["generation_kind"],
        "artifact_path": info["artifact_path"],
        "provenance_path": info["provenance_path"],
        "provenance_verified": info["provenance_verified"],
        "artifact_sha256": info["artifact_sha256"],
        "artifact_id": info["artifact_id"],
        "origin_manifest_sha256": info["origin_manifest_sha256"],
        "receipt_path": str((ROOT / receipt_info["path"]).resolve()) if receipt_info.get("path") else None,
        "receipt_sha256": receipt_info.get("sha256"),
        "admitted": info["canonical_vm_admission"] == "PASS",
    }


def freeze_compiler_closure(
    *,
    reference_free: bool = False,
    sealing_compiler_revision: str | None = None,
) -> dict[str, Any]:
    """Freeze the current 13-module <4096,1024> compiler source manifest & identities."""
    sources = hosted._build_vm_emit_4096_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    assert total_pages <= TOTAL_PAGE_CEILING, (total_pages, f"exceeds {DEFAULT_SPECIALIZATION}")
    compiler_manifest = decl_vm.source_manifest(sources)
    manifest_sha256 = hashlib.sha256(
        json.dumps(compiler_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    closure_source_summary = [
        {
            "source_id": sid,
            "bytes": len(raw),
            "pages": len(project.chunk(raw, 1024)),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        for sid, _, raw in sources
    ]
    capacity = compute_module_capacity_pressure(closure_source_summary)
    assert capacity["total_pressure_level"] != "exceeded", capacity
    for mod in capacity["modules"]:
        assert mod["pressure_level"] != "exceeded", mod

    driver_compiler_revision = BATCH.single_emit._git_head(ROOT)
    driver_diff_sha256 = hashlib.sha256(
        subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    ).hexdigest()
    effective_sealing_revision = sealing_compiler_revision or driver_compiler_revision
    # A VM parent already identifies the compiler. Only historical seals
    # bind the development probe. Keep their checkpoint namespace separate.
    stage0_revision = locked_oracle_sha256 = ""
    if not reference_free:
        lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
        stage0_revision = lock["revision"]
        locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    vm_revision = BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    emitter_source_sha256 = compiler_diagnosis.file_sha256(ROOT / "src/compiler/vm_emit.mncs")

    return {
        "sources": sources,
        "min_bound": min_bound,
        "total_pages": total_pages,
        "selected_source_index": len(sources) - 1,
        "manifest_sha256": manifest_sha256,
        "closure_source_summary": closure_source_summary,
        "closure_digests": [(row["source_id"], row["sha256"]) for row in closure_source_summary],
        "capacity_pressure": capacity,
        "wrapper_bytes": hosted.VM_EMIT_4096_CALLER_SOURCE,
        "wrapper_sha256": hashlib.sha256(hosted.VM_EMIT_4096_CALLER_SOURCE).hexdigest(),
        "target_callable": hosted.VM_EMIT_4096_CALLER_TARGET,
        "specialization": DEFAULT_SPECIALIZATION,
        "emitter_source_sha256": emitter_source_sha256,
        "sealing_compiler_revision": effective_sealing_revision,
        "driver_compiler_revision": driver_compiler_revision,
        "driver_worktree_diff_sha256": driver_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_revision": vm_revision,
        "canonical_vm_sha256": vm_sha256,
    }


def build_checkpoint_key(
    *,
    producer_artifact_sha256: str,
    producer_artifact_id: str,
    manifest_sha256: str,
    target_callable: str,
    canonical_vm_sha256: str,
    specialization: str,
    sealing_compiler_revision: str,
    stage0_revision: str,
) -> dict[str, str]:
    """Cryptographic key binding a VM batch checkpoint to all build inputs."""
    return {
        "producer_artifact_sha256": producer_artifact_sha256,
        "producer_artifact_id": producer_artifact_id,
        "compiler_source_manifest_sha256": manifest_sha256,
        "target_callable": target_callable,
        "canonical_vm_sha256": canonical_vm_sha256,
        "specialization": specialization,
        "sealing_compiler_revision": sealing_compiler_revision,
        "locked_stage0_revision": stage0_revision,
    }


def _extract_inventory(artifact_path: Path) -> dict[str, Any]:
    """Extract callable and generic-entrypoint inventory from a sealed artifact."""
    with artifact_path.open("rb") as fh:
        art = json.load(fh)
    callables = sorted(
        c.get("callable_identity") or f"{c.get('module')}::{c.get('name')}"
        for c in art.get("callables", [])
    )
    generics = sorted(
        f"{g.get('module')}::{g.get('name')}:{len(g.get('specializations', []))}"
        for g in art.get("generic_entrypoints", [])
    )
    inv_digest = hashlib.sha256(
        json.dumps({"callables": callables, "generics": generics}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    del art
    gc.collect()
    return {
        "callable_count": len(callables),
        "generic_entrypoint_count": len(generics),
        "inventory_sha256": inv_digest,
    }


def _run_or_resume_compiler_build(
    *,
    producer_path: Path,
    producer_sha256: str,
    producer_artifact_id: str,
    frozen: dict[str, Any],
    custody_dir: Path,
    artifact_filename: str,
    stage_label: str,
    vm_step_budget: int = DEFAULT_VM_STEP_BUDGET,
    compiler_cells_limit: int = DEFAULT_COMPILER_CELLS_LIMIT,
    keep_checkpoint_on_success: bool = False,
    checkpoint_producer_vm: Path | None = None,
    checkpoint_batch_sha256: str | None = None,
) -> dict[str, Any]:
    """Execute or resume a single VM-hosted <4096,1024> compiler build."""
    custody_dir.mkdir(parents=True, exist_ok=True)
    batch_out_path = custody_dir / "batch_out.checkpoint.json"
    batch_meta_path = custody_dir / "batch_meta.checkpoint.json"
    out_artifact_path = custody_dir / artifact_filename
    out_provenance_path = compiler_generations.provenance_sidecar_path(out_artifact_path)
    peak_report_path = custody_dir / "cell_peak_report.json"

    execution_vm_sha256 = frozen["canonical_vm_sha256"]
    if checkpoint_producer_vm is not None:
        if not checkpoint_batch_sha256 or not batch_out_path.is_file() or not batch_meta_path.is_file():
            raise ValueError("a producer VM and batch digest require a complete existing checkpoint")
        execution_vm_sha256 = compiler_diagnosis.file_sha256(checkpoint_producer_vm)
        if compiler_diagnosis.file_sha256(batch_out_path) != checkpoint_batch_sha256:
            raise ValueError("checkpoint batch digest does not match")
    elif checkpoint_batch_sha256 is not None:
        raise ValueError("checkpoint batch digest requires the producer VM")

    checkpoint_key = build_checkpoint_key(
        producer_artifact_sha256=producer_sha256,
        producer_artifact_id=producer_artifact_id,
        manifest_sha256=frozen["manifest_sha256"],
        target_callable=frozen["target_callable"],
        canonical_vm_sha256=execution_vm_sha256,
        specialization=frozen["specialization"],
        sealing_compiler_revision=frozen["sealing_compiler_revision"],
        stage0_revision=frozen["locked_stage0_revision"],
    )

    # Check if already sealed & admitted with matching provenance (resume completed phase)
    if out_artifact_path.is_file() and out_provenance_path.is_file():
        prov = json.loads(out_provenance_path.read_text(encoding="utf-8"))
        if all(prov.get(k) == v for k, v in checkpoint_key.items()) and prov.get("stage") == stage_label:
            actual_sha = compiler_diagnosis.file_sha256(out_artifact_path)
            if actual_sha == prov.get("artifact_sha256"):
                admit = BATCH._admit_artifact(out_artifact_path)
                if admit["ok"] and admit["output"]["artifact_id"] == prov.get("artifact_id"):
                    return {
                        "status": "completed",
                        "reused_sealed_artifact": True,
                        "reused_verified_checkpoint": True,
                        "artifact_path": str(out_artifact_path),
                        "provenance_path": str(out_provenance_path),
                        "provenance": prov,
                        "generation_vm": prov.get("generation_vm", {}),
                    }

    reused_checkpoint = False
    vm_rss = 0
    vm_elapsed = 0.0
    if batch_out_path.is_file() and batch_meta_path.is_file():
        meta = json.loads(batch_meta_path.read_text(encoding="utf-8"))
        if all(meta.get(k) == v for k, v in checkpoint_key.items()):
            reused_checkpoint = True
            vm_rss = int(meta["peak_rss_bytes"])
            vm_elapsed = float(meta["execution_wall_seconds"])

    if not reused_checkpoint:
        if checkpoint_producer_vm is not None:
            raise ValueError("checkpoint inputs do not match the selected producer VM and compiler")
        if peak_report_path.exists():
            peak_report_path.unlink()
        frozen_args = hosted._build_project_args(
            frozen["sources"], frozen["selected_source_index"], stride=1024
        ) + [hosted._semantic_id_wire_value(frozen["target_callable"])]
        _, vm_rss, vm_elapsed = hosted._run_vm_one_shot_to_file(
            producer_path,
            hosted.VM_EMIT_4096_CALLER_MODULE,
            hosted.VM_EMIT_4096_CALLER_FN,
            frozen_args,
            batch_out_path,
            step_budget=vm_step_budget,
            max_memory_cells=compiler_cells_limit,
            workload_profile="compiler",
            peak_report_path=peak_report_path,
        )
        batch_meta_path.write_text(
            json.dumps(
                {
                    **checkpoint_key,
                    "peak_rss_bytes": vm_rss,
                    "execution_wall_seconds": round(vm_elapsed, 4),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    t_dec0 = time.monotonic()
    res, wire_type_id, wire_sha = hosted._load_vm_batch_decoded_streaming(batch_out_path)
    host_decode_seconds = round(time.monotonic() - t_dec0, 4)
    batch_output_bytes = batch_out_path.stat().st_size if batch_out_path.is_file() else 0
    usage = res.get("record", {}).get("usage", {})
    outcome = res.get("outcome", {}).get("kind")
    generation_vm = {
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "reused_verified_checkpoint": reused_checkpoint,
        "producer_artifact_sha256": producer_sha256,
        "producer_artifact_id": producer_artifact_id,
        "vm_workload_profile": "compiler",
        "execution_vm_sha256": execution_vm_sha256,
        "admission_vm_sha256": frozen["canonical_vm_sha256"],
        "canonical_memory_cells_limit": compiler_cells_limit,
        "canonical_step_budget": vm_step_budget,
        "effective_resource_limits": res.get("record", {}).get("resource_limits"),
        "outcome": outcome,
        "steps": usage.get("steps"),
        "max_memory_cells": usage.get("max_memory_cells"),
        "peak_rss_bytes": vm_rss,
        "execution_wall_seconds": round(vm_elapsed, 4),
        "batch_output_bytes": batch_output_bytes,
        "host_decode_seconds": host_decode_seconds,
    }
    if outcome != "completed":
        out = {
            "status": "vm_budget_exhausted_or_failed",
            "generation_vm": generation_vm,
            "failure_outcome": res.get("outcome"),
        }
        if peak_report_path.is_file():
            out["cell_peak_report"] = json.loads(peak_report_path.read_text(encoding="utf-8"))
        return out

    emitted = res["record"]["returned"][0]
    return_digest = res["record"].get("return_digest")
    del res
    gc.collect()
    assert emitted["ok"] is True, BATCH._emit_detail_summary(emitted)
    generation_vm.update({
        "wire_result_sha256": wire_sha,
        "return_digest": return_digest,
        "result_type_identity": wire_type_id,
        "emitted_function_count": emitted["function_count"],
        "emitted_record_type_count": emitted["record_type_count"],
        "emitted_finite_type_count": emitted["finite_type_count"],
        "emitted_block_count": emitted["block_count"],
        "emitted_instruction_count": emitted["instruction_count"],
    })

    t_pkg0 = time.monotonic()
    artifact = native_vm_artifact.package_native_vm_artifact(
        emitted,
        frozen["wrapper_bytes"],
        allow_multi_module=True,
        closure_source_digests=frozen["closure_digests"],
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable{frozen['specialization']}",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=frozen["emitter_source_sha256"],
        compiler_revision=frozen["sealing_compiler_revision"],
        stage0_revision=frozen["locked_stage0_revision"],
    )
    del emitted
    gc.collect()
    ssa_mod = source_ascii_emit._extract_dag_module(artifact)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)
    del ssa_mod
    gc.collect()
    packaging_seconds = round(time.monotonic() - t_pkg0, 4)

    t_seal0 = time.monotonic()
    art_sha256, art_len = hosted._stream_write_json_sha256(artifact, out_artifact_path)
    sealing_write_seconds = round(time.monotonic() - t_seal0, 4)
    art_id = artifact["artifact_id"]
    callable_count = len(artifact["callables"])
    generic_count = len(artifact.get("generic_entrypoints", []))
    del artifact
    gc.collect()

    t_adm0 = time.monotonic()
    admit = BATCH._admit_artifact(out_artifact_path)
    vm_admission_seconds = round(time.monotonic() - t_adm0, 4)
    assert admit["ok"], f"Generated compiler failed fresh canonical VM admission: {admit}"
    assert admit["output"]["artifact_id"] == art_id
    generation_vm["phase_timings"] = {
        "vm_execution_and_serialization_seconds": round(vm_elapsed, 4),
        "host_decode_seconds": host_decode_seconds,
        "packaging_seconds": packaging_seconds,
        "sealing_write_seconds": sealing_write_seconds,
        "vm_admission_seconds": vm_admission_seconds,
    }

    provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/2",
        "stage": stage_label,
        "artifact_path": str(out_artifact_path),
        "artifact_id": art_id,
        "artifact_sha256": art_sha256,
        "artifact_bytes": art_len,
        "callable_count": callable_count,
        "generic_entrypoint_count": generic_count,
        "wire_result_sha256": wire_sha,
        "return_digest": return_digest,
        **checkpoint_key,
        "execution_vm_sha256": execution_vm_sha256,
        "admission_vm_sha256": frozen["canonical_vm_sha256"],
        "checkpoint_batch_sha256": checkpoint_batch_sha256,
        "producer_artifact_path": str(producer_path),
        "compiler_revision": frozen["sealing_compiler_revision"],
        "driver_compiler_revision": frozen["driver_compiler_revision"],
        "driver_worktree_diff_sha256": frozen["driver_worktree_diff_sha256"],
        "locked_stage0_sha256": frozen["locked_stage0_sha256"],
        "canonical_vm_revision": frozen["canonical_vm_revision"],
        "vm_workload_profile": "compiler",
        "closure_sources": frozen["closure_source_summary"],
        "capacity_pressure": frozen["capacity_pressure"],
        "generation_vm": generation_vm,
    }
    out_provenance_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")

    if not keep_checkpoint_on_success:
        for p in (batch_out_path, batch_meta_path):
            if p.exists():
                p.unlink()

    return {
        "status": "completed",
        "reused_sealed_artifact": False,
        "reused_verified_checkpoint": reused_checkpoint,
        "artifact_path": str(out_artifact_path),
        "provenance_path": str(out_provenance_path),
        "provenance": provenance,
        "generation_vm": generation_vm,
    }


def run_preflight(
    *,
    reference_free: bool = False,
    parent_generation: str = "latest",
    parent_artifact: Path | None = None,
    parent_receipt: Path | None = None,
    expected_parent_sha256: str | None = None,
    sealing_compiler_revision: str | None = None,
) -> dict[str, Any]:
    """Run cheap preflight checks without launching a multi-hour build."""
    parent = resolve_parent_generation(
        parent_generation=parent_generation,
        parent_artifact=parent_artifact,
        parent_receipt=parent_receipt,
        expected_parent_sha256=expected_parent_sha256,
    )
    frozen = freeze_compiler_closure(sealing_compiler_revision=sealing_compiler_revision,
                                     reference_free=reference_free)
    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/compiler-succession"
        / (("vm-only-" if reference_free else "") + f"gen-{frozen['manifest_sha256'][:12]}-from-{parent['artifact_sha256'][:12]}")
    )
    return {
        "status": "preflight_passed",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "parent_compiler": parent,
        "frozen_compiler_input": {
            "module_count": len(frozen["closure_source_summary"]),
            "total_pages": frozen["total_pages"],
            "min_bound": frozen["min_bound"],
            "selected_source_index": frozen["selected_source_index"],
            "manifest_sha256": frozen["manifest_sha256"],
            "wrapper_sha256": frozen["wrapper_sha256"],
            "target_callable": frozen["target_callable"],
            "specialization": frozen["specialization"],
            "sealing_compiler_revision": frozen["sealing_compiler_revision"],
            "driver_compiler_revision": frozen["driver_compiler_revision"],
            "locked_stage0_revision": frozen["locked_stage0_revision"],
            "locked_stage0_sha256": frozen["locked_stage0_sha256"],
            "canonical_vm_revision": frozen["canonical_vm_revision"],
            "canonical_vm_sha256": frozen["canonical_vm_sha256"],
            "capacity_pressure": frozen["capacity_pressure"],
            "closure_sources": frozen["closure_source_summary"],
        },
        "custody_dir": str(custody_dir),
        "resource_envelope": {
            "workload_profile": "compiler",
            "max_memory_cells": DEFAULT_COMPILER_CELLS_LIMIT,
            "step_budget": DEFAULT_VM_STEP_BUDGET,
            "host_address_space_guard_bytes": BATCH.single_emit.MAX_AS_BYTES,
        },
    }


def run_build_generation(
    *,
    reference_free: bool = False,
    parent_generation: str = "latest",
    parent_artifact: Path | None = None,
    parent_receipt: Path | None = None,
    expected_parent_sha256: str | None = None,
    sealing_compiler_revision: str | None = None,
    output_path: Path | None = None,
    vm_step_budget: int = DEFAULT_VM_STEP_BUDGET,
    compiler_cells_limit: int = DEFAULT_COMPILER_CELLS_LIMIT,
    keep_checkpoint: bool = False,
    checkpoint_producer_vm: Path | None = None,
    checkpoint_batch_sha256: str | None = None,
) -> dict[str, Any]:
    """Build the next compiler generation from a verified parent generation."""
    started = time.monotonic()
    decl_vm.guard_host_memory()
    parent = resolve_parent_generation(
        parent_generation=parent_generation,
        parent_artifact=parent_artifact,
        parent_receipt=parent_receipt,
        expected_parent_sha256=expected_parent_sha256,
    )
    frozen = freeze_compiler_closure(sealing_compiler_revision=sealing_compiler_revision,
                                     reference_free=reference_free)
    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/compiler-succession"
        / (("vm-only-" if reference_free else "") + f"gen-{frozen['manifest_sha256'][:12]}-from-{parent['artifact_sha256'][:12]}")
    )
    build_res = _run_or_resume_compiler_build(
        producer_path=Path(parent["artifact_path"]),
        producer_sha256=parent["artifact_sha256"],
        producer_artifact_id=parent["artifact_id"],
        frozen=frozen,
        custody_dir=custody_dir,
        artifact_filename=f"vm_emit_4096_1024_gen_{frozen['manifest_sha256'][:12]}.artifact.json",
        stage_label="vm_generated_compiler_succession_build",
        vm_step_budget=vm_step_budget,
        compiler_cells_limit=compiler_cells_limit,
        keep_checkpoint_on_success=keep_checkpoint,
        checkpoint_producer_vm=checkpoint_producer_vm,
        checkpoint_batch_sha256=checkpoint_batch_sha256,
    )
    report: dict[str, Any] = {
        "schema_version": "mncs.compiler.succession-build/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": build_res["status"],
        "parent_compiler": parent,
        "frozen_compiler_input": {
            "module_count": len(frozen["closure_source_summary"]),
            "total_pages": frozen["total_pages"],
            "manifest_sha256": frozen["manifest_sha256"],
            "sealing_compiler_revision": frozen["sealing_compiler_revision"],
            "driver_compiler_revision": frozen["driver_compiler_revision"],
            "capacity_pressure": frozen["capacity_pressure"],
            "closure_sources": frozen["closure_source_summary"],
        },
        "build_result": build_res,
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run_fixed_point_verification(
    *,
    child_artifact: Path,
    child_provenance: Path | None = None,
    output_path: Path | None = None,
    vm_step_budget: int = DEFAULT_VM_STEP_BUDGET,
    compiler_cells_limit: int = DEFAULT_COMPILER_CELLS_LIMIT,
) -> dict[str, Any]:
    """Run a built compiler generation on its own frozen manifest and verify byte-identical fixed point."""
    started = time.monotonic()
    decl_vm.guard_host_memory()
    child_artifact = child_artifact.resolve()
    resolved_prov = compiler_generations.resolve_provenance_path(child_artifact, child_provenance)
    assert child_artifact.is_file(), child_artifact
    assert resolved_prov is not None and resolved_prov.is_file(), (
        f"child provenance missing for {child_artifact}"
    )
    child_provenance = resolved_prov

    child_prov = json.loads(child_provenance.read_text(encoding="utf-8"))
    child_sha256 = compiler_diagnosis.file_sha256(child_artifact)
    assert child_sha256 == child_prov["artifact_sha256"], (child_sha256, child_prov["artifact_sha256"])

    admit_child = BATCH._admit_artifact(child_artifact)
    assert admit_child["ok"], admit_child
    child_artifact_id = admit_child["output"]["artifact_id"]
    assert child_artifact_id == child_prov["artifact_id"]

    sealing_rev = child_prov["compiler_revision"]
    frozen = freeze_compiler_closure(sealing_compiler_revision=sealing_rev,
                                     reference_free=child_prov["locked_stage0_revision"] == "")
    assert frozen["manifest_sha256"] == child_prov["compiler_source_manifest_sha256"], (
        f"Current compiler manifest {frozen['manifest_sha256']} != child provenance manifest {child_prov['compiler_source_manifest_sha256']}"
    )
    assert frozen["closure_source_summary"] == child_prov["closure_sources"], (
        "Reconstructed closure_sources differ from child provenance"
    )
    assert frozen["locked_stage0_revision"] == child_prov["locked_stage0_revision"]
    assert frozen["canonical_vm_sha256"] == child_prov.get(
        "admission_vm_sha256", child_prov["canonical_vm_sha256"]
    )

    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/compiler-succession"
        / f"fixed-point-{child_sha256[:12]}-manifest-{frozen['manifest_sha256'][:12]}"
    )
    rebuild_res = _run_or_resume_compiler_build(
        producer_path=child_artifact,
        producer_sha256=child_sha256,
        producer_artifact_id=child_artifact_id,
        frozen=frozen,
        custody_dir=custody_dir,
        artifact_filename=f"vm_emit_4096_1024_gen_{frozen['manifest_sha256'][:12]}_fixed_point.artifact.json",
        stage_label="vm_generated_compiler_succession_fixed_point",
        vm_step_budget=vm_step_budget,
        compiler_cells_limit=compiler_cells_limit,
        keep_checkpoint_on_success=True,
    )
    if rebuild_res["status"] != "completed":
        report = {
            "schema_version": "mncs.compiler.succession-fixed-point/1",
            "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": rebuild_res["status"],
            "rebuild_result": rebuild_res,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report

    reb_prov = rebuild_res["provenance"]
    rebuilt_path = Path(rebuild_res["artifact_path"])
    child_inv = _extract_inventory(child_artifact)
    reb_inv = _extract_inventory(rebuilt_path)

    wire_equal = reb_prov["wire_result_sha256"] == child_prov["wire_result_sha256"]
    return_digest_equal = reb_prov["return_digest"] == child_prov["return_digest"]
    artifact_id_equal = reb_prov["artifact_id"] == child_artifact_id
    length_equal = reb_prov["artifact_bytes"] == child_prov["artifact_bytes"]
    sealed_equal = reb_prov["artifact_sha256"] == child_sha256
    inventory_equal = child_inv == reb_inv
    fixed_point_reached = (
        wire_equal and return_digest_equal and artifact_id_equal and length_equal and sealed_equal and inventory_equal
    )

    first_differing_layer = None
    first_diff = None
    if not wire_equal:
        first_differing_layer = "wire_result_sha256"
    elif not return_digest_equal:
        first_differing_layer = "return_digest"
    elif not artifact_id_equal:
        first_differing_layer = "artifact_id"
    elif not length_equal or not sealed_equal:
        first_differing_layer = "sealed_artifact_bytes"
    elif not inventory_equal:
        first_differing_layer = "callable_and_specialization_inventory"

    if fixed_point_reached:
        for p in (custody_dir / "batch_out.checkpoint.json", custody_dir / "batch_meta.checkpoint.json"):
            if p.exists():
                p.unlink()
    else:
        with child_artifact.open("rb") as f1:
            o1 = json.load(f1)
        with rebuilt_path.open("rb") as f2:
            o2 = json.load(f2)
        first_diff = hosted._find_first_json_diff(o1, o2)
        del o1, o2
        gc.collect()

    report = {
        "schema_version": "mncs.compiler.succession-fixed-point/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "passed" if fixed_point_reached else "fixed_point_mismatch",
        "stage1_to_stage2_rebuild": (
            "PASS_BYTE_IDENTICAL_FIXED_POINT" if fixed_point_reached else "FIXED_POINT_MISMATCH"
        ),
        "sealing_compiler_revision": sealing_rev,
        "driver_compiler_revision": frozen["driver_compiler_revision"],
        "existing_generation": {
            "artifact_path": str(child_artifact),
            "provenance_path": str(child_provenance),
            "artifact_id": child_artifact_id,
            "artifact_sha256": child_sha256,
            "artifact_bytes": child_prov["artifact_bytes"],
            "wire_result_sha256": child_prov["wire_result_sha256"],
            "return_digest": child_prov["return_digest"],
            "inventory": child_inv,
        },
        "rebuilt_generation": {
            "artifact_path": str(rebuilt_path),
            "provenance_path": rebuild_res["provenance_path"],
            "artifact_id": reb_prov["artifact_id"],
            "artifact_sha256": reb_prov["artifact_sha256"],
            "artifact_bytes": reb_prov["artifact_bytes"],
            "wire_result_sha256": reb_prov["wire_result_sha256"],
            "return_digest": reb_prov["return_digest"],
            "inventory": reb_inv,
            "generation_vm": rebuild_res["generation_vm"],
        },
        "layer_comparison": {
            "wire_results_equal": wire_equal,
            "return_digest_equal": return_digest_equal,
            "artifact_id_equal": artifact_id_equal,
            "sealed_length_equal": length_equal,
            "sealed_bytes_equal": sealed_equal,
            "inventory_equal": inventory_equal,
            "fixed_point_reached": fixed_point_reached,
            "first_differing_layer": first_differing_layer,
            "first_difference": first_diff,
        },
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generalized MNCS self-hosted compiler succession workflow.")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("preflight", "build"):
        p = sub.add_parser(name)
        p.add_argument("--parent-generation", default="latest")
        p.add_argument("--parent-artifact", type=Path, default=None)
        p.add_argument("--parent-receipt", type=Path, default=None)
        p.add_argument("--expected-parent-sha256", default=None)
        p.add_argument("--sealing-compiler-revision", default=None)
        p.add_argument("--output", type=Path, default=None)
        if name == "build":
            p.add_argument("--vm-step-budget", type=int, default=DEFAULT_VM_STEP_BUDGET)
            p.add_argument("--compiler-cells-limit", type=int, default=DEFAULT_COMPILER_CELLS_LIMIT)
            p.add_argument("--keep-checkpoint", action="store_true")
            p.add_argument("--checkpoint-producer-vm", type=Path)
            p.add_argument("--checkpoint-batch-sha256")

    p_fp = sub.add_parser("fixed-point")
    p_fp.add_argument("--child-artifact", type=Path, required=True)
    p_fp.add_argument("--child-provenance", type=Path, default=None)
    p_fp.add_argument("--output", type=Path, default=None)
    p_fp.add_argument("--vm-step-budget", type=int, default=DEFAULT_VM_STEP_BUDGET)
    p_fp.add_argument("--compiler-cells-limit", type=int, default=DEFAULT_COMPILER_CELLS_LIMIT)

    args = parser.parse_args(argv)
    if args.command == "preflight":
        res = run_preflight(
            parent_generation=args.parent_generation,
            parent_artifact=args.parent_artifact,
            parent_receipt=args.parent_receipt,
            expected_parent_sha256=args.expected_parent_sha256,
            sealing_compiler_revision=args.sealing_compiler_revision,
        )
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "status": res["status"],
            "parent_sha256": res["parent_compiler"]["artifact_sha256"],
            "manifest_sha256": res["frozen_compiler_input"]["manifest_sha256"],
            "total_pages": res["frozen_compiler_input"]["total_pages"],
            "highest_pressure_module": res["frozen_compiler_input"]["capacity_pressure"]["highest_pressure_module"],
            "custody_dir": res["custody_dir"],
        }, indent=2))
        return 0
    if args.command == "build":
        res = run_build_generation(
            parent_generation=args.parent_generation,
            parent_artifact=args.parent_artifact,
            parent_receipt=args.parent_receipt,
            expected_parent_sha256=args.expected_parent_sha256,
            sealing_compiler_revision=args.sealing_compiler_revision,
            output_path=args.output,
            vm_step_budget=args.vm_step_budget,
            compiler_cells_limit=args.compiler_cells_limit,
            keep_checkpoint=args.keep_checkpoint,
            checkpoint_producer_vm=args.checkpoint_producer_vm,
            checkpoint_batch_sha256=args.checkpoint_batch_sha256,
        )
        print(json.dumps({
            "status": res["status"],
            "artifact_path": res["build_result"].get("artifact_path"),
            "artifact_sha256": (res["build_result"].get("provenance") or {}).get("artifact_sha256"),
            "artifact_id": (res["build_result"].get("provenance") or {}).get("artifact_id"),
            "steps": (res["build_result"].get("generation_vm") or {}).get("steps"),
            "max_memory_cells": (res["build_result"].get("generation_vm") or {}).get("max_memory_cells"),
            "execution_wall_seconds": (res["build_result"].get("generation_vm") or {}).get("execution_wall_seconds"),
        }, indent=2))
        return 0 if res["status"] == "completed" else 1
    if args.command == "fixed-point":
        res = run_fixed_point_verification(
            child_artifact=args.child_artifact,
            child_provenance=args.child_provenance,
            output_path=args.output,
            vm_step_budget=args.vm_step_budget,
            compiler_cells_limit=args.compiler_cells_limit,
        )
        print(json.dumps({
            "status": res["status"],
            "stage1_to_stage2_rebuild": res.get("stage1_to_stage2_rebuild"),
            "layer_comparison": res.get("layer_comparison"),
        }, indent=2))
        return 0 if res["status"] == "passed" else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
