#!/usr/bin/env python3
"""Verify whether the corrected <4096,1024> VM-generated successor compiler
(707a6f58...) reproduces itself byte-for-byte on its own frozen 13-module manifest
(24e9dd7d...), then exercise the rebuilt compiler on the four-case family corpus."""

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

SUCCESSOR_CONFORMANCE_RECEIPT_REL = "evidence/stage2-successor-cli-outcome-conformance-20261211.json"
EXPECTED_SUCCESSOR_SHA256 = "707a6f58202719d8246727551623217a468128cd25153053598d79b5d4fdfbae"
EXPECTED_MANIFEST_SHA256 = "24e9dd7de563a4ca79cd723ad9545cb06eed1778df59ef41e2bb3f72604261ad"
EXPECTED_SEALING_COMPILER_REVISION_PREFIX = "a08ad74"


def run_successor_fixed_point(
    *,
    output_path: Path | None = None,
    preflight_only: bool = False,
    vm_step_budget: int = 100_000_000_000,
    compiler_cells_limit: int = 30_000_000,
) -> dict:
    started = time.monotonic()
    decl_vm.guard_host_memory()

    # 1. Verify existing successor against conformance receipt and custody provenance sidecar.
    succ_receipt_path = (ROOT / SUCCESSOR_CONFORMANCE_RECEIPT_REL).resolve()
    assert succ_receipt_path.is_file(), succ_receipt_path
    succ_receipt_bytes = succ_receipt_path.read_bytes()
    succ_receipt_sha256 = hashlib.sha256(succ_receipt_bytes).hexdigest()
    succ_receipt = json.loads(succ_receipt_bytes)

    succ_info = succ_receipt["successor_compiler"]
    succ_path = Path(succ_info["artifact_path"]).resolve()
    succ_prov_path = Path(succ_info["provenance_path"]).resolve()
    assert succ_path.is_file(), succ_path
    assert succ_prov_path.is_file(), succ_prov_path

    succ_sha256 = compiler_diagnosis.file_sha256(succ_path)
    assert succ_sha256 == EXPECTED_SUCCESSOR_SHA256, (succ_sha256, EXPECTED_SUCCESSOR_SHA256)
    assert succ_sha256 == succ_info["artifact_sha256"]

    succ_prov = json.loads(succ_prov_path.read_text(encoding="utf-8"))
    assert succ_prov["artifact_sha256"] == succ_sha256
    assert succ_prov["artifact_id"] == succ_info["artifact_id"]
    assert succ_prov["compiler_source_manifest_sha256"] == EXPECTED_MANIFEST_SHA256
    sealing_compiler_revision = succ_prov["compiler_revision"]
    assert sealing_compiler_revision.startswith(EXPECTED_SEALING_COMPILER_REVISION_PREFIX), (
        sealing_compiler_revision
    )

    admit_succ = BATCH._admit_artifact(succ_path)
    assert admit_succ["ok"], admit_succ
    succ_artifact_id = admit_succ["output"]["artifact_id"]
    assert succ_artifact_id == succ_prov["artifact_id"]

    # 2. Reconstruct corrected 13-module, 2,446-page manifest and verify exact match.
    sources = hosted._build_vm_emit_4096_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    assert total_pages == 2446 and min_bound == 4096, (min_bound, total_pages)
    compiler_manifest = decl_vm.source_manifest(sources)
    manifest_sha256 = hashlib.sha256(
        json.dumps(compiler_manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert manifest_sha256 == EXPECTED_MANIFEST_SHA256, (manifest_sha256, EXPECTED_MANIFEST_SHA256)

    closure_source_summary = [
        {
            "source_id": sid,
            "bytes": len(raw),
            "pages": len(project.chunk(raw, 1024)),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        for sid, _, raw in sources
    ]
    assert closure_source_summary == succ_prov["closure_sources"], (
        "reconstructed closure_sources differ from successor provenance"
    )
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    wrapper_bytes = hosted.VM_EMIT_4096_CALLER_SOURCE
    selected_source_index = len(sources) - 1
    assert selected_source_index == 12, selected_source_index

    emitter_source_sha256 = compiler_diagnosis.file_sha256(ROOT / "src/compiler/vm_emit.mncs")
    driver_compiler_revision = BATCH.single_emit._git_head(ROOT)
    driver_diff_sha256 = hashlib.sha256(
        subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    ).hexdigest()
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    assert stage0_revision == succ_prov["locked_stage0_revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    vm_revision = BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    assert vm_sha256 == succ_prov["canonical_vm_sha256"]

    # 3. Dedicated custody directory keyed by the successor producer digest.
    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/hosted-project-emission-20261129"
        / f"successor-fixed-point-{succ_sha256[:12]}"
    )
    custody_dir.mkdir(parents=True, exist_ok=True)
    batch_out_path = custody_dir / "rebuilt_batch_out.checkpoint.json"
    batch_meta_path = custody_dir / "rebuilt_batch_meta.checkpoint.json"
    rebuilt_artifact_path = custody_dir / "vm_emit_4096_1024_successor_rebuilt_fixed_point.artifact.json"
    rebuilt_provenance_path = rebuilt_artifact_path.with_suffix(".artifact.provenance.json")
    peak_report_path = Path("/tmp/successor-fp-cell-peak-report.json")

    expected_checkpoint_key = {
        "producer_artifact_sha256": succ_sha256,
        "producer_artifact_id": succ_artifact_id,
        "compiler_source_manifest_sha256": manifest_sha256,
        "target_callable": hosted.VM_EMIT_4096_CALLER_TARGET,
    }

    if preflight_only:
        return {
            "status": "preflight_passed",
            "producer_artifact_sha256": succ_sha256,
            "producer_artifact_id": succ_artifact_id,
            "manifest_sha256": manifest_sha256,
            "total_pages": total_pages,
            "selected_source_index": selected_source_index,
            "sealing_compiler_revision": sealing_compiler_revision,
            "driver_compiler_revision": driver_compiler_revision,
            "custody_dir": str(custody_dir),
        }

    # 4. Run the successor on its own 13-module manifest in canonical VM.
    reused_checkpoint = False
    if batch_out_path.is_file() and batch_meta_path.is_file():
        meta = json.loads(batch_meta_path.read_text(encoding="utf-8"))
        if all(meta.get(k) == v for k, v in expected_checkpoint_key.items()):
            reused_checkpoint = True
            reb_rss = meta["peak_rss_bytes"]
            reb_elapsed = meta["execution_wall_seconds"]

    if not reused_checkpoint:
        if peak_report_path.exists():
            peak_report_path.unlink()
        frozen_compiler_args = hosted._build_project_args(sources, selected_source_index, stride=1024) + [
            hosted._semantic_id_wire_value(hosted.VM_EMIT_4096_CALLER_TARGET),
        ]
        _, reb_rss, reb_elapsed = hosted._run_vm_one_shot_to_file(
            succ_path,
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
            "peak_rss_bytes": reb_rss,
            "execution_wall_seconds": round(reb_elapsed, 4),
        }, indent=2) + "\n", encoding="utf-8")

    # 5. Stream-decode and seal using the recorded a08ad74 compiler_revision.
    reb_res, wire_type_id, reb_wire_sha = hosted._load_vm_batch_decoded_streaming(batch_out_path)
    reb_usage = reb_res.get("record", {}).get("usage", {})
    reb_outcome = reb_res.get("outcome", {}).get("kind")
    generation_info = {
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "reused_verified_checkpoint": reused_checkpoint,
        "producer_artifact_sha256": succ_sha256,
        "producer_artifact_id": succ_artifact_id,
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": reb_res.get("record", {}).get("resource_limits"),
        "outcome": reb_outcome,
        "steps": reb_usage.get("steps"),
        "max_memory_cells": reb_usage.get("max_memory_cells"),
        "peak_rss_bytes": reb_rss,
        "execution_wall_seconds": round(reb_elapsed, 4),
    }
    if reb_outcome != "completed":
        report = {
            "status": "rebuilt_vm_budget_exhausted",
            "rebuilt_generation_vm": generation_info,
            "failure_outcome": reb_res.get("outcome"),
        }
        if peak_report_path.is_file():
            report["cell_peak_report"] = json.loads(peak_report_path.read_text(encoding="utf-8"))
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report

    emitted_reb = reb_res["record"]["returned"][0]
    reb_return_digest = reb_res["record"].get("return_digest")
    del reb_res
    gc.collect()
    assert emitted_reb["ok"] is True, BATCH._emit_detail_summary(emitted_reb)
    generation_info.update({
        "wire_result_sha256": reb_wire_sha,
        "return_digest": reb_return_digest,
        "result_type_identity": wire_type_id,
        "emitted_function_count": emitted_reb["function_count"],
        "emitted_record_type_count": emitted_reb["record_type_count"],
        "emitted_finite_type_count": emitted_reb["finite_type_count"],
        "emitted_block_count": emitted_reb["block_count"],
        "emitted_instruction_count": emitted_reb["instruction_count"],
    })

    reb_artifact = native_vm_artifact.package_native_vm_artifact(
        emitted_reb,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=sealing_compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_reb
    gc.collect()
    ssa_mod = source_ascii_emit._extract_dag_module(reb_artifact)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)
    del ssa_mod
    gc.collect()

    reb_artifact_sha256, reb_artifact_len = hosted._stream_write_json_sha256(
        reb_artifact, rebuilt_artifact_path,
    )
    reb_artifact_id = reb_artifact["artifact_id"]
    reb_callable_count = len(reb_artifact["callables"])
    reb_generic_count = len(reb_artifact.get("generic_entrypoints", []))
    del reb_artifact
    gc.collect()

    admit_reb = BATCH._admit_artifact(rebuilt_artifact_path)
    assert admit_reb["ok"], admit_reb
    assert admit_reb["output"]["artifact_id"] == reb_artifact_id

    reb_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "stage": "vm_generated_successor_fixed_point_rebuild",
        "artifact_path": str(rebuilt_artifact_path),
        "artifact_id": reb_artifact_id,
        "artifact_sha256": reb_artifact_sha256,
        "artifact_bytes": reb_artifact_len,
        "wire_result_sha256": reb_wire_sha,
        "return_digest": reb_return_digest,
        "compiler_source_manifest_sha256": manifest_sha256,
        "project_source_sha256": succ_prov["project_source_sha256"],
        "closure_sources": closure_source_summary,
        "producer_artifact_path": str(succ_path),
        "producer_artifact_id": succ_artifact_id,
        "producer_artifact_sha256": succ_sha256,
        "compiler_revision": sealing_compiler_revision,
        "driver_compiler_revision": driver_compiler_revision,
        "driver_worktree_diff_sha256": driver_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
    }
    rebuilt_provenance_path.write_text(json.dumps(reb_provenance, indent=2) + "\n", encoding="utf-8")

    # 6. Compare every layer against the existing successor.
    wire_equal = reb_wire_sha == succ_prov["wire_result_sha256"]
    return_digest_equal = reb_return_digest == succ_prov["return_digest"]
    artifact_id_equal = reb_artifact_id == succ_artifact_id
    length_equal = reb_artifact_len == succ_prov["artifact_bytes"]
    sealed_equal = reb_artifact_sha256 == succ_sha256
    fixed_point_reached = (
        wire_equal and return_digest_equal and artifact_id_equal and length_equal and sealed_equal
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

    if not fixed_point_reached:
        with succ_path.open("rb") as f1:
            o1 = json.load(f1)
        with rebuilt_artifact_path.open("rb") as f2:
            o2 = json.load(f2)
        first_diff = hosted._find_first_json_diff(o1, o2)
        del o1, o2
        gc.collect()
    else:
        # Clean up 782 MiB raw batch checkpoint once fixed-point equality is verified.
        for p in (batch_out_path, batch_meta_path):
            if p.exists():
                p.unlink()

    # 7. Exercise the rebuilt compiler on the four-case family corpus.
    rebuilt_conf = conf.run_campaign(
        compiler_artifact_path=rebuilt_artifact_path,
        compiler_provenance_path=rebuilt_provenance_path,
        expected_artifact_sha256=reb_artifact_sha256,
        compiler_role="vm_generated_successor_fixed_point_rebuilt_4096_1024",
    )
    assert rebuilt_conf["cases"]["cli-outcome"]["verdict"] == "COMPILER_PASS_MATCHES_STAGE0"
    assert rebuilt_conf["cases"]["cli-outcome"]["vm_execution"]["all_6_exit_class_variants_matched_locked_stage0"] is True
    assert rebuilt_conf["cases"]["lang-cre1-combine"]["verdict"] == "COMPILER_PASS_MATCHES_STAGE0"
    assert rebuilt_conf["cases"]["lang-cre1-combine"]["vm_execution"]["all_9_combinations_matched_locked_stage0"] is True
    assert rebuilt_conf["cases"]["lang-cre1-non-exhaustive"]["verdict"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"
    assert rebuilt_conf["cases"]["doctor-healthy-pair-bare-use"]["verdict"] == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE"

    report = {
        "schema_version": "mncs.compiler.stage2-successor-fixed-point/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "passed" if fixed_point_reached else "fixed_point_mismatch",
        "stage1_to_stage2_rebuild": (
            "PASS_BYTE_IDENTICAL_FIXED_POINT" if fixed_point_reached else "FIXED_POINT_MISMATCH"
        ),
        "sealing_compiler_revision": sealing_compiler_revision,
        "driver_compiler_revision": driver_compiler_revision,
        "successor_conformance_receipt": {
            "path": SUCCESSOR_CONFORMANCE_RECEIPT_REL,
            "sha256": succ_receipt_sha256,
        },
        "frozen_manifest": {
            "compiler_source_manifest_sha256": manifest_sha256,
            "project_source_sha256": succ_prov["project_source_sha256"],
            "emitter_source_sha256": emitter_source_sha256,
            "total_pages": total_pages,
            "stride": 1024,
            "selected_source_index": selected_source_index,
            "target_callable": hosted.VM_EMIT_4096_CALLER_TARGET,
            "closure_sources": closure_source_summary,
        },
        "existing_successor_producer": {
            "artifact_path": str(succ_path),
            "provenance_path": str(succ_prov_path),
            "artifact_id": succ_artifact_id,
            "artifact_sha256": succ_sha256,
            "artifact_bytes": succ_prov["artifact_bytes"],
            "wire_result_sha256": succ_prov["wire_result_sha256"],
            "return_digest": succ_prov["return_digest"],
        },
        "rebuilt_successor_artifact": {
            "artifact_path": str(rebuilt_artifact_path),
            "provenance_path": str(rebuilt_provenance_path),
            "artifact_id": reb_artifact_id,
            "artifact_sha256": reb_artifact_sha256,
            "artifact_bytes": reb_artifact_len,
            "callable_count": reb_callable_count,
            "generic_entrypoint_count": reb_generic_count,
            "canonical_vm_admission": "PASS",
        },
        "rebuilt_generation_vm": generation_info,
        "layer_comparison": {
            "wire_results_equal": wire_equal,
            "wire_result_sha256_existing": succ_prov["wire_result_sha256"],
            "wire_result_sha256_rebuilt": reb_wire_sha,
            "return_digest_equal": return_digest_equal,
            "return_digest_existing": succ_prov["return_digest"],
            "return_digest_rebuilt": reb_return_digest,
            "artifact_id_equal": artifact_id_equal,
            "artifact_id_existing": succ_artifact_id,
            "artifact_id_rebuilt": reb_artifact_id,
            "sealed_length_equal": length_equal,
            "sealed_length_existing": succ_prov["artifact_bytes"],
            "sealed_length_rebuilt": reb_artifact_len,
            "sealed_bytes_equal": sealed_equal,
            "sealed_artifact_sha256_existing": succ_sha256,
            "sealed_artifact_sha256_rebuilt": reb_artifact_sha256,
            "fixed_point_reached": fixed_point_reached,
            "first_differing_layer": first_differing_layer,
            "first_difference": first_diff,
        },
        "rebuilt_family_conformance": {
            "summary": rebuilt_conf["summary"],
            "locked_stage0_oracles": rebuilt_conf["locked_stage0_oracles"],
            "cases": {
                name: {
                    "verdict": row["verdict"],
                    "phases": row["phases"],
                    "compiler_steps": row["compiler_run"]["steps"],
                    "compiler_max_memory_cells": row["compiler_run"]["max_memory_cells"],
                    "compiler_elapsed_seconds": row["compiler_run"]["elapsed_seconds"],
                    **(
                        {"exit_codes": {v["variant"]: v["returned"] for v in row["vm_execution"]["variants"]}}
                        if name == "cli-outcome" and "vm_execution" in row else {}
                    ),
                    **(
                        {"cre1_combinations_passed": row["vm_execution"]["cases_passed"]}
                        if name == "lang-cre1-combine" and "vm_execution" in row else {}
                    ),
                    **(
                        {"diagnostics": row["compiler_project_diagnostic"].get("diagnostics", [])}
                        if "compiler_project_diagnostic" in row else {}
                    ),
                }
                for name, row in rebuilt_conf["cases"].items()
            },
        },
        "canonical_vm": rebuilt_conf["canonical_vm"],
        "stage1_claimed": fixed_point_reached,
        "stage2_claimed": fixed_point_reached,
        "canonical_compiler_promotion_claimed": False,
        "host_peak_rss_bytes": (
            decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
        ),
        "total_wall_seconds": round(time.monotonic() - started, 3),
    }

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--preflight-only", action="store_true")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    report = run_successor_fixed_point(
        output_path=args.output,
        preflight_only=args.preflight_only,
    )
    print(json.dumps(
        report if args.preflight_only else {
            "status": report["status"],
            "layer_comparison": report.get("layer_comparison"),
            "rebuilt_family_summary": report.get("rebuilt_family_conformance", {}).get("summary"),
        },
        indent=2,
    ))
    return 0 if report.get("status") in ("passed", "preflight_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
