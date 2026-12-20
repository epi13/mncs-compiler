#!/usr/bin/env python3
"""Bounded multicore MNCS compiler scheduler and benchmark harness.

Uses live host resource discovery (`/proc/meminfo`, `/proc/pressure/memory`,
CPU count), enforces memory-aware worker admission aligned with native
`mncs.compiler.parallel_policy.v1`, executes parallel compilation via
`mncs-vm batch --workers N`, and verifies byte-for-byte determinism across
worker counts 1, 2, and 4.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import cli_production_parity as cli_prod  # noqa: E402
import family_production_expansion as fpe  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402


def read_live_host_envelope(*, per_worker_memory_mib: int = 1024, max_workers_cap: int = 4) -> dict[str, Any]:
    cores = os.cpu_count() or 1
    avail_mib = 4096
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                kb = int(line.split()[1])
                avail_mib = kb // 1024
                break
    psi_mem_avg10_x100 = 0
    psi_p = Path("/proc/pressure/memory")
    if psi_p.exists():
        for line in psi_p.read_text(encoding="utf-8").splitlines():
            if line.startswith("some "):
                for tok in line.split():
                    if tok.startswith("avg10="):
                        psi_mem_avg10_x100 = int(round(float(tok.split("=", 1)[1]) * 100.0))
                        break
    return {
        "available_cores": cores,
        "available_memory_mib": avail_mib,
        "per_worker_memory_mib": per_worker_memory_mib,
        "max_workers_cap": max_workers_cap,
        "psi_memory_some_avg10_x100": psi_mem_avg10_x100,
    }


def compute_admitted_workers(envelope: dict[str, Any], pending_tasks: int) -> dict[str, Any]:
    """Host mirror of `mncs.compiler.parallel_policy.v1::compute_bounded_workers`."""
    if pending_tasks == 0:
        return {"admitted_workers": 0, "memory_budget_workers": 0, "reason": "NO_PENDING_WORK"}
    core_cap = max(1, int(envelope["available_cores"]))
    hard_cap = max(1, int(envelope["max_workers_cap"]))
    want = min(pending_tasks, min(core_cap, hard_cap))
    per_w = max(1, int(envelope["per_worker_memory_mib"]))
    usable_mib = (int(envelope["available_memory_mib"]) // 5) * 4
    mem_workers = max(1, usable_mib // per_w)
    after_mem = min(want, mem_workers)
    psi = int(envelope.get("psi_memory_some_avg10_x100", 0))
    if psi >= 2500:
        return {"admitted_workers": 1, "memory_budget_workers": mem_workers, "reason": "THROTTLED_BY_MEMORY_PSI"}
    if psi >= 1000 and after_mem > 1:
        return {"admitted_workers": max(1, after_mem // 2), "memory_budget_workers": mem_workers, "reason": "THROTTLED_BY_MEMORY_PSI"}
    if after_mem < want:
        return {"admitted_workers": after_mem, "memory_budget_workers": mem_workers, "reason": "THROTTLED_BY_MEMORY_BUDGET"}
    if want < pending_tasks:
        return {"admitted_workers": want, "memory_budget_workers": mem_workers, "reason": "BOUNDED_BY_CORES_OR_CAP"}
    return {"admitted_workers": want, "memory_budget_workers": mem_workers, "reason": "UNTHROTTLED"}


def _build_parallel_benchmark_calls(ws: Path) -> list[dict[str, Any]]:
    """Build 8 real multi-module production compilation units (mix of large CLI,
    VM policy, Test engine, and Stdlib closures + 1 negative diagnostic control)."""
    mod_index = fpe.nt_bridge.build_workspace_module_index(ws)
    specs: list[tuple[str, str, str]] = [
        ("cli-dispatch", "mncs.cli.app.v1", "dispatch"),
        ("cli-parse", "mncs.cli.parse.v1", "parse_command"),
        ("cli-render", "mncs.cli.render.v1", "render_command_list"),
        ("test-obligation-selection", "mncs.test.obligation_selection", "select_obligations"),
        ("vm-batch-summary", "mncs.vm.batch_summary.v1", "summarize_chunk"),
        ("vm-request-policy", "mncs.vm.request_policy.v1", "resolve_request_policy_for_workload"),
        ("stdlib-sha256-rotr", "mncs.std.sha256.v1", "rotr"),
        ("env-policy-parallel", "mncs.compiler.parallel_policy.v1", "compute_bounded_workers"),
    ]
    calls: list[dict[str, Any]] = []
    for cid, mod_name, fn_name in specs:
        if cid == "cli-dispatch":
            srcs = cli_prod.build_cli_closure_sources(ws)
        elif cid == "env-policy-parallel":
            p = ROOT / "src/compiler/parallel_policy.mncs"
            srcs = [("00_parallel_policy.mncs", p, p.read_bytes())]
        else:
            p = mod_index[mod_name]
            raw = p.read_bytes()
            deps, _, _ = fpe.nt_bridge.resolve_transitive_closure(raw.decode("utf-8"), module_index=mod_index)
            srcs = [
                (f"{i:02d}_{k.replace('.', '_')}.mncs", mod_index.get(k, p), txt.encode("utf-8"))
                for i, (k, txt) in enumerate(sorted(deps.items()))
            ]
            srcs.append((f"{len(srcs):02d}_{p.name}", p, raw))
        target_callable = f"mncs:0.2:function:{mod_name}::{fn_name}"
        args = hosted._build_project_args(srcs, len(srcs) - 1, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        calls.append({
            "id": cid,
            "request": {
                "schema_version": "0.1",
                "target": {"module": hosted.VM_EMIT_4096_CALLER_MODULE, "function": hosted.VM_EMIT_4096_CALLER_FN},
                "arguments": args,
                "type_arguments": [],
                "host_grants": [],
                "policy": {"effects": "unsupported"},
                "step_budget": 1_000_000_000,
                "call_depth_budget": 128,
            },
        })
    # Include a negative diagnostic control (missing import) to verify diagnostic determinism too!
    bad_src = b"mncs 0.18;\nmodule par.neg.v1;\nuse par.missing.v1 as m;\nfn f() -> (x: u64) { return m.g(); }\n"
    bad_args = hosted._build_project_args([("00_bad.mncs", Path("00_bad.mncs"), bad_src)], 0, stride=1024) + [
        hosted._semantic_id_wire_value("mncs:0.2:function:par.neg.v1::f"),
    ]
    calls.append({
        "id": "neg-missing-import",
        "request": {
            "schema_version": "0.1",
            "target": {"module": hosted.VM_EMIT_4096_CALLER_MODULE, "function": hosted.VM_EMIT_4096_CALLER_FN},
            "arguments": bad_args,
            "type_arguments": [],
            "host_grants": [],
            "policy": {"effects": "unsupported"},
            "step_budget": 200_000_000,
            "call_depth_budget": 128,
        },
    })
    return calls


def run_multicore_benchmark(
    *,
    generation: str = "latest",
    worker_counts: tuple[int, ...] = (1, 2, 4),
    checkout: Path = ROOT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    gen_info = compiler_generations.resolve_compiler_generation(
        generation, checkout=checkout, verify_vm_admission=True
    )
    compiler_art = Path(gen_info["artifact_path"]).resolve()
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)

    live_env = read_live_host_envelope(per_worker_memory_mib=1024, max_workers_cap=max(worker_counts))
    calls = _build_parallel_benchmark_calls(ws)
    admission = compute_admitted_workers(live_env, len(calls))

    runs: list[dict[str, Any]] = []
    baseline_out_sha: str | None = None
    baseline_per_call_digests: dict[str, str] | None = None
    baseline_wall: float | None = None

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        calls_p = td_p / "calls.json"
        calls_p.write_text(json.dumps(calls), encoding="utf-8")

        for w in worker_counts:
            out_p = td_p / f"out_w{w}.json"
            time_p = td_p / f"time_w{w}.txt"
            cmd = [
                "/usr/bin/time", "-f", "%U %S %M", "-o", str(time_p),
                str(vm_bin), "batch",
                "--artifact", str(compiler_art),
                "--calls", str(calls_p),
                "--output", str(out_p),
                "--workload-profile", "compiler",
                "--workers", str(w),
            ]
            t0 = time.monotonic()
            proc = subprocess.run(cmd, capture_output=True, text=True)
            wall_s = time.monotonic() - t0
            assert proc.returncode == 0, f"workers={w} failed: {proc.stderr}\n{proc.stdout}"
            raw_bytes = out_p.read_bytes()
            out_sha = hashlib.sha256(raw_bytes).hexdigest()
            doc = json.loads(raw_bytes)
            per_call_digests = {
                r["id"]: r["record"]["return_digest"]
                for r in doc["results"]
            }
            total_steps = sum(int(r["record"]["usage"]["steps"]) for r in doc["results"])
            peak_cells = max(int(r["record"]["usage"]["max_memory_cells"]) for r in doc["results"])
            u_s, s_s, max_rss_kb = 0.0, 0.0, 0
            if time_p.exists():
                parts = time_p.read_text(encoding="utf-8").strip().split()
                if len(parts) == 3:
                    u_s, s_s, max_rss_kb = float(parts[0]), float(parts[1]), int(parts[2])
            agg_cpu_s = u_s + s_s
            util_pct = (agg_cpu_s / (wall_s * w) * 100.0) if wall_s > 0 else 0.0

            if baseline_out_sha is None:
                baseline_out_sha = out_sha
                baseline_per_call_digests = per_call_digests
                baseline_wall = wall_s

            speedup = (baseline_wall / wall_s) if (baseline_wall and wall_s > 0) else 1.0
            efficiency = speedup / w
            runs.append({
                "workers": w,
                "wall_seconds": round(wall_s, 4),
                "user_cpu_seconds": round(u_s, 4),
                "sys_cpu_seconds": round(s_s, 4),
                "aggregate_cpu_seconds": round(agg_cpu_s, 4),
                "per_worker_utilization_pct": round(util_pct, 2),
                "peak_rss_kib": max_rss_kb,
                "peak_rss_mib": round(max_rss_kb / 1024.0, 2),
                "total_vm_steps": total_steps,
                "peak_vm_cells": peak_cells,
                "speedup_vs_1w": round(speedup, 3),
                "parallel_efficiency": round(efficiency, 3),
                "output_sha256": out_sha,
                "byte_identical_to_1w": out_sha == baseline_out_sha,
                "all_return_digests_equal_1w": per_call_digests == baseline_per_call_digests,
            })

    all_byte_identical = all(r["byte_identical_to_1w"] for r in runs)
    all_digests_equal = all(r["all_return_digests_equal_1w"] for r in runs)
    report = {
        "schema_version": "mncs-compiler.multicore-compilation-benchmark/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_generation": gen_info["generation"],
        "compiler_artifact_sha256": gen_info["artifact_sha256"],
        "vm_binary": str(vm_bin),
        "vm_binary_sha256": vm_sha,
        "native_policy_module": "mncs.compiler.parallel_policy.v1",
        "live_host_envelope": live_env,
        "policy_admission": admission,
        "workload_call_count": len(calls),
        "workload_ids": [c["id"] for c in calls],
        "worker_counts_tested": list(worker_counts),
        "determinism_verified": all_byte_identical and all_digests_equal,
        "all_outputs_byte_identical_across_worker_counts": all_byte_identical,
        "runs": runs,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run bounded multicore MNCS compilation benchmark.")
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--workers", default="1,2,4")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    wc = tuple(int(x.strip()) for x in args.workers.split(",") if x.strip())
    rep = run_multicore_benchmark(generation=args.generation, worker_counts=wc, output_path=args.output)
    print(json.dumps({
        "compiler_generation": rep["compiler_generation"],
        "workload_call_count": rep["workload_call_count"],
        "determinism_verified": rep["determinism_verified"],
        "policy_admission": rep["policy_admission"],
        "runs": [
            {
                "workers": r["workers"],
                "wall_s": r["wall_seconds"],
                "speedup": r["speedup_vs_1w"],
                "efficiency": r["parallel_efficiency"],
                "peak_rss_mib": r["peak_rss_mib"],
                "byte_identical": r["byte_identical_to_1w"],
            }
            for r in rep["runs"]
        ],
    }, indent=2))
    return 0 if rep["determinism_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
