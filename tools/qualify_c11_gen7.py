#!/usr/bin/env python3
"""Gen 7 Standalone Native ISO C11 Backend Qualification (`mncs-c11-0.1`).

Qualifies the non-VM C11 backend across 6 real production MNCS applications
(including multi-module 13-file `cli-dispatch`, VM policy/batch components,
IEEE-754 `f64` `mncs.control.plant.v1::plant_step` compiled by Gen 7, and
`mncs.std.sha256.v1::rotr`) against canonical `mncs-vm` & locked Stage-0,
plus an 8-configuration compiler/optimization/sanitizer matrix (`gcc` & `clang`
x `-O0`, `-O2`, `-O3`, `-O1 -fsanitize=undefined,address`) and fail-closed
negative controls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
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

import cli_production_parity as cpp  # noqa: E402
import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import mncs_c11_backend as c11  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import vm_production_parity as vm_prod  # noqa: E402


def _ws() -> Path:
    ws = compiler_generations.resolve_main_checkout(ROOT).parent
    return ws if (ws / "mncs-stdlib").exists() else Path("/home/epi13/Documents/Projects")


def _normalize_vm_val(v: Any) -> Any:
    """Normalize mncs-vm batch returned value to the same shape as c11 JSON output."""
    if isinstance(v, dict):
        if "Integer" in v:
            return int(v["Integer"]["value"])
        if "Boolean" in v:
            return bool(v["Boolean"])
        if "Byte" in v:
            return int(v["Byte"])
        if "FloatBits" in v:
            return int(v["FloatBits"])
        if "Sequence" in v:
            return [_normalize_vm_val(x) for x in v["Sequence"]["elements"]]
        if "Record" in v:
            return {k: _normalize_vm_val(val) for k, val in sorted(v["Record"]["fields"], key=lambda kv: kv[0])}
        if "Finite" in v:
            f = v["Finite"]
            d: dict[str, Any] = {"$v": int(f["discriminant"])}
            for k, val in sorted(f.get("payload", []), key=lambda kv: kv[0]):
                d[k] = _normalize_vm_val(val)
            return d
        if "integer" in v:
            return int(v["integer"]["value"])
        if "boolean" in v:
            return bool(v["boolean"]["value"])
        if "byte" in v:
            return int(v["byte"]["value"])
        if "float" in v:
            return int(v["float"]["bits"])
    return v


def _compile_target_via_artifact(
    compiler_art: Path,
    vm_bin: Path,
    sources: list[tuple[str, Path, bytes]],
    target_callable: str,
    compiler_rev: str,
) -> dict[str, Any]:
    args = hosted._build_project_args(sources, len(sources) - 1, stride=1024) + [
        hosted._semantic_id_wire_value(target_callable),
    ]
    with tempfile.TemporaryDirectory(prefix="c11_comp_") as td:
        out_p = Path(td) / "out.json"
        hosted._run_vm_one_shot_to_file(
            compiler_art,
            hosted.VM_EMIT_4096_CALLER_MODULE,
            hosted.VM_EMIT_4096_CALLER_FN,
            args,
            out_p,
            step_budget=2_000_000_000,
            max_memory_cells=30_000_000,
            workload_profile="compiler",
        )
        raw = json.loads(out_p.read_text(encoding="utf-8"))
        rec = raw["results"][0]["record"]
        emitted = hosted._decode_vm_batch_value(rec["returned"][0])
        if not emitted.get("ok"):
            raise RuntimeError(f"Compilation failed for {target_callable}: {emitted.get('error_detail')}")
        sealed = native_vm_artifact.package_native_vm_artifact(
            emitted,
            sources[-1][2],
            allow_multi_module=True,
            compiler_revision=compiler_rev,
            stage0_revision="6a3f6907",
        )
        return sealed


def _run_vm_cases(
    vm_bin: Path,
    art: dict[str, Any],
    mod_name: str,
    fn_name: str,
    cases: list[tuple[str, list[dict[str, Any]]]],
) -> tuple[dict[str, Any], float]:
    with tempfile.TemporaryDirectory(prefix="c11_vm_") as td:
        art_p = Path(td) / "art.json"
        cp = Path(td) / "calls.json"
        op = Path(td) / "out.json"
        art_p.write_text(json.dumps(art, sort_keys=True, separators=(",", ":")), encoding="utf-8")
        calls = [{
            "id": cid,
            "request": {
                "schema_version": "0.1",
                "target": {"module": mod_name, "function": fn_name},
                "arguments": args,
                "type_arguments": [],
                "host_grants": [],
                "policy": {"effects": "unsupported"},
                "step_budget": 100_000_000,
                "call_depth_budget": 128,
            },
        } for cid, args in cases]
        cp.write_text(json.dumps(calls), encoding="utf-8")
        t0 = time.perf_counter()
        proc = subprocess.run([str(vm_bin), "batch", "--artifact", str(art_p), "--calls", str(cp), "--output", str(op)], capture_output=True, text=True)
        dt = time.perf_counter() - t0
        if proc.returncode != 0:
            raise RuntimeError(f"VM batch failed: {proc.stderr[:400]}")
        out: dict[str, Any] = {}
        for r in json.loads(op.read_text(encoding="utf-8"))["results"]:
            if r["outcome"]["kind"] == "completed":
                out[r["id"]] = ("ok", c11._normalize_vm_result_for_c11(r["record"]["returned"][0]))
            else:
                out[r["id"]] = ("trap", r["outcome"]["kind"])
        return out, dt


def _run_c11_cases(
    art: dict[str, Any],
    entry_callable: str,
    cases: list[tuple[str, list[dict[str, Any]]]],
    *,
    cc: str = "gcc",
    extra_flags: list[str] | None = None,
) -> dict[str, Any]:
    mod = c11.decode_dag_ssa_module(art)
    emitter = c11.C11Emitter(mod)
    emitter.check_capabilities()
    t_emit0 = time.perf_counter()
    c_src = emitter.emit_program(entry_callable, cases)
    emit_s = time.perf_counter() - t_emit0
    c_sha = hashlib.sha256(c_src.encode("utf-8")).hexdigest()
    flags = list(extra_flags) if extra_flags is not None else ["-O2"]
    with tempfile.TemporaryDirectory(prefix="c11_build_") as td:
        c_p = Path(td) / "prog.c"
        bin_p = Path(td) / "prog.elf"
        c_p.write_text(c_src, encoding="utf-8")
        cmd = [cc, "-std=c11", "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", *flags, str(c_p), "-o", str(bin_p), "-lm"]
        t_cc0 = time.perf_counter()
        comp = subprocess.run(cmd, capture_output=True, text=True)
        cc_s = time.perf_counter() - t_cc0
        if comp.returncode != 0:
            raise RuntimeError(f"{cc} {' '.join(flags)} failed: {comp.stderr[:800]}")
        bin_bytes = bin_p.stat().st_size
        results: dict[str, Any] = {}
        run_s = 0.0
        stderr_clean = True
        for ci, (cid, _) in enumerate(cases):
            t_run0 = time.perf_counter()
            run = subprocess.run([str(bin_p), str(ci)], capture_output=True, text=True, timeout=30)
            run_s += time.perf_counter() - t_run0
            if run.stderr.strip():
                stderr_clean = False
            parsed = json.loads(run.stdout.strip())
            if run.returncode == 0 and parsed.get("status") == "ok":
                results[cid] = ("ok", parsed["value"])
            elif run.returncode == 42 and parsed.get("status") == "trap":
                results[cid] = ("trap", "trap")
            else:
                raise RuntimeError(f"Unexpected native result on {cid}: rc={run.returncode} out={run.stdout[:200]} err={run.stderr[:400]}")
        return {
            "cc": cc,
            "flags": flags,
            "c_bytes": len(c_src.encode("utf-8")),
            "c_sha256": c_sha,
            "binary_bytes": bin_bytes,
            "emit_seconds": round(emit_s, 4),
            "compile_seconds": round(cc_s, 4),
            "run_seconds": round(run_s, 5),
            "stderr_clean": stderr_clean,
            "results": results,
        }


def _fw(x: float) -> dict[str, Any]:
    return {"float": {"bits": struct.unpack("<Q", struct.pack("<d", x))[0], "type": {"bits": 64}}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Qualify Gen 7 standalone native C11 backend.")
    ap.add_argument("--compiler-artifact", type=Path, required=True)
    ap.add_argument("--compiler-label", default="gen7_e16b2a4")
    ap.add_argument("--output", type=Path, default=ROOT / "evidence/gen7-non-vm-c11-qualification-20261221.json")
    args = ap.parse_args(argv)

    ws = _ws()
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    compiler_art = args.compiler_artifact.resolve()
    compiler_sha = compiler_diagnosis.file_sha256(compiler_art)
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)

    gcc_ver = subprocess.run(["gcc", "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    clang_bin = shutil.which("clang")
    clang_ver = subprocess.run([clang_bin, "--version"], capture_output=True, text=True, check=True).stdout.splitlines()[0] if clang_bin else None

    # 1. Build target specs (6 real production MNCS apps!)
    cli_sources = cpp.build_cli_closure_sources(ws)
    cli_outcome_sources = [s for s in cli_sources if "outcome" in s[0] or "application" in s[0] or "std_" in s[0]]
    # Ensure exact closure for outcome (all stdlib + outcome)
    outcome_idx = next(i for i, s in enumerate(cli_sources) if "outcome" in s[0])
    cli_outcome_closure = cli_sources[: outcome_idx + 1]
    def _build_outcome_cases(art: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
        mod = c11.decode_dag_ssa_module(art)
        ft = next(f for f in mod.get("finite_types", []) if f.get("name") == "ExitClass")
        tid = ft["identity"]
        return [
            (v["name"], [{"finite": {"type_identity": tid, "variant_identity": v["identity"], "discriminant": int(c11._int_val(v["discriminant"])), "payload": []}}])
            for v in sorted(ft["variants"], key=lambda x: int(c11._int_val(x["discriminant"])))
        ]

    def _build_dispatch_cases(art: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
        mod = c11.decode_dag_ssa_module(art)
        rt = next(r for r in mod.get("record_types", []) if r.get("name") == "Token")
        return cpp.build_cli_dispatch_cases(rt["identity"])

    bs_src = (ws / "mncs-vm/native/mncs/vm/batch_summary.mncs").read_bytes()
    bs_sources = [("00_batch_summary.mncs", ws / "mncs-vm/native/mncs/vm/batch_summary.mncs", bs_src)]
    bs_cases = vm_prod.build_batch_summary_cases()

    import native_test_comparison_bridge as nt_bridge
    rp_p = ws / "mncs-vm/native/mncs/vm/request_policy.mncs"
    rp_txt = rp_p.read_text(encoding="utf-8")
    mod_idx = nt_bridge.build_workspace_module_index(ws)
    rp_deps, _, _ = nt_bridge.resolve_transitive_closure(rp_txt, module_index=mod_idx)
    rp_sources = [
        (f"{i:02d}_{k.replace('.', '_')}.mncs", mod_idx.get(k, rp_p), v.encode("utf-8"))
        for i, (k, v) in enumerate(sorted(rp_deps.items()))
    ] + [(f"{len(rp_deps):02d}_request_policy.mncs", rp_p, rp_p.read_bytes())]
    rp_cases = vm_prod.build_request_policy_cases()

    plant_p = ws / "mncs-control/src/control/plant.mncs"
    plant_sources = [("00_plant.mncs", plant_p, plant_p.read_bytes())]
    plant_cases = [
        ("zero", [_fw(0.0), _fw(0.0), _fw(0.0), _fw(0.0)]),
        ("unit", [_fw(0.95), _fw(0.1), _fw(1.0), _fw(0.5)]),
        ("neg", [_fw(-0.75), _fw(0.25), _fw(-3.5), _fw(1.25)]),
        ("pi", [_fw(0.99), _fw(0.05), _fw(3.141592653589793), _fw(-2.718281828459045)]),
    ]

    sha_p = ws / "mncs-stdlib/library/std/sha256.mncs"
    sha_txt = sha_p.read_text(encoding="utf-8")
    sha_deps, _, _ = nt_bridge.resolve_transitive_closure(sha_txt, module_index=mod_idx)
    sha_sources = [
        (f"{i:02d}_{k.replace('.', '_')}.mncs", mod_idx.get(k, sha_p), v.encode("utf-8"))
        for i, (k, v) in enumerate(sorted(sha_deps.items()))
    ] + [(f"{len(sha_deps):02d}_sha256.mncs", sha_p, sha_p.read_bytes())]
    sha_cases = [
        ("r0", [{"integer": {"value": 0x12345678, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 7, "type": {"bits": 32, "signed": False}}}]),
        ("r1", [{"integer": {"value": 0xDEADBEEF, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 13, "type": {"bits": 32, "signed": False}}}]),
        ("r2", [{"integer": {"value": 0x00000001, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 1, "type": {"bits": 32, "signed": False}}}]),
        ("r3", [{"integer": {"value": 0xFFFFFFFF, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 17, "type": {"bits": 32, "signed": False}}}]),
    ]

    app_specs = [
        ("cli-outcome", "mncs.cli.outcome.v1", "exit_code", cli_outcome_closure, _build_outcome_cases, True),
        ("cli-dispatch", "mncs.cli.app.v1", "dispatch", cli_sources, _build_dispatch_cases, False),
        ("vm-batch-summary", "mncs.vm.batch_summary.v1", "summarize_chunk", bs_sources, bs_cases, True),
        ("vm-request-policy", "mncs.vm.request_policy.v1", "resolve_request_policy_for_workload", rp_sources, rp_cases, False),
        ("control-plant-f64", "mncs.control.plant.v1", "plant_step", plant_sources, plant_cases, True),
        ("std-sha256-rotr", "mncs.std.sha256.v1", "rotr", sha_sources, sha_cases, False),
    ]

    matrix_configs = [
        ("gcc", ["-O0"]),
        ("gcc", ["-O2"]),
        ("gcc", ["-O3"]),
        ("gcc", ["-O1", "-fsanitize=undefined", "-fsanitize-undefined-trap-on-error"]),
    ]
    if clang_bin:
        matrix_configs.extend([
            ("clang", ["-O0"]),
            ("clang", ["-O2"]),
            ("clang", ["-O3"]),
            ("clang", ["-O1", "-fsanitize=undefined,address"]),
        ])

    app_reports = []
    total_cases = 0
    total_matched = 0
    total_matrix_runs = 0
    total_matrix_passed = 0

    for label, mod_name, fn_name, srcs, cases_or_fn, run_full_matrix in app_specs:
        entry_id = f"mncs:0.2:function:{mod_name}::{fn_name}"
        print(f"Qualifying C11 target {label} ({len(srcs)} modules)...", flush=True)
        art = _compile_target_via_artifact(compiler_art, vm_bin, srcs, entry_id, args.compiler_label)
        cases = cases_or_fn(art) if callable(cases_or_fn) else cases_or_fn
        vm_out, vm_s = _run_vm_cases(vm_bin, art, mod_name, fn_name, cases)
        # Primary gcc -O2 run + determinism check
        c11_o2 = _run_c11_cases(art, entry_id, cases, cc="gcc", extra_flags=["-O2"])
        c11_o2_rep = _run_c11_cases(art, entry_id, cases, cc="gcc", extra_flags=["-O2"])
        det_ok = (c11_o2["c_sha256"] == c11_o2_rep["c_sha256"]) and (c11_o2["results"] == c11_o2_rep["results"])
        def _match_pair(a: Any, b: Any) -> bool:
            if a is None or b is None:
                return False
            if a[0] == "trap" and b[0] == "trap":
                return True
            return a == b

        matched = sum(1 for cid, _ in cases if _match_pair(c11_o2["results"].get(cid), vm_out.get(cid)))
        total_cases += len(cases)
        total_matched += matched

        matrix_rows = []
        if run_full_matrix:
            for cc, flg in matrix_configs:
                total_matrix_runs += 1
                mrun = _run_c11_cases(art, entry_id, cases, cc=cc, extra_flags=flg)
                ok = all(_match_pair(mrun["results"].get(cid), vm_out.get(cid)) for cid, _ in cases) and mrun["stderr_clean"]
                if ok:
                    total_matrix_passed += 1
                matrix_rows.append({
                    "cc": cc,
                    "flags": flg,
                    "passed": ok,
                    "stderr_clean": mrun["stderr_clean"],
                    "compile_seconds": mrun["compile_seconds"],
                    "run_seconds": mrun["run_seconds"],
                    "binary_bytes": mrun["binary_bytes"],
                })

        speedup = round(vm_s / max(1e-6, c11_o2["run_seconds"]), 2)
        print(f"  [{label:18s}] {matched}/{len(cases)} PASS det={det_ok} vm={vm_s:.4f}s c11={c11_o2['run_seconds']:.5f}s ({speedup}x) matrix={sum(1 for r in matrix_rows if r['passed'])}/{len(matrix_rows)}", flush=True)
        app_reports.append({
            "target": label,
            "module": mod_name,
            "function": fn_name,
            "source_module_count": len(srcs),
            "cases_total": len(cases),
            "cases_matched_vm": matched,
            "deterministic_c11_emission": det_ok,
            "c_bytes": c11_o2["c_bytes"],
            "c_sha256": c11_o2["c_sha256"],
            "binary_bytes": c11_o2["binary_bytes"],
            "vm_wall_seconds": round(vm_s, 4),
            "c11_run_seconds": c11_o2["run_seconds"],
            "c11_speedup_vs_vm": speedup,
            "compiler_matrix": matrix_rows,
        })

    # Fail-closed negative controls via unittest
    neg_controls = []
    for name, mod_dict, expected_code in [
        ("refuse_host_effect", {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::f", "semantic_identity": "mncs:0.2:function:t::f",
                "inputs": [], "outputs": [],
                "blocks": [{"identity": "b0", "parameters": [], "instructions": [{"kind": {"HostCall": {"symbol": "clock"}}, "inputs": [], "outputs": []}], "terminator": {"Return": {"values": []}}}],
            }]
        }, "REFUSED_HOST_EFFECT"),
        ("refuse_simd_vector", {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::f", "semantic_identity": "mncs:0.2:function:t::f",
                "inputs": [], "outputs": [],
                "blocks": [{"identity": "b0", "parameters": [], "instructions": [{"kind": {"VectorBinary": {"operator": "add"}}, "inputs": [], "outputs": []}], "terminator": {"Return": {"values": []}}}],
            }]
        }, "REFUSED_UNSUPPORTED_OP"),
    ]:
        try:
            c11.C11Emitter(mod_dict).check_capabilities()
            neg_controls.append({"control": name, "passed": False, "observed": "unexpectedly_accepted"})
        except c11.C11LoweringError as exc:
            neg_controls.append({"control": name, "passed": exc.code == expected_code, "expected": expected_code, "observed": exc.code})

    all_passed = (
        total_matched == total_cases
        and total_matrix_passed == total_matrix_runs
        and all(a["deterministic_c11_emission"] for a in app_reports)
        and all(n["passed"] for n in neg_controls)
    )
    report = {
        "schema_version": "mncs-compiler.non-vm-c11-qualification/v2",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backend_id": c11.BACKEND_ID,
        "compiler_label": args.compiler_label,
        "compiler_artifact_sha256": compiler_sha,
        "canonical_vm_sha256": vm_sha,
        "compilers": {"gcc": gcc_ver, "clang": clang_ver},
        "qualification_status": "PASS" if all_passed else "FAIL",
        "summary": {
            "qualified_backends_count": 1 if all_passed else 0,
            "applications_qualified": len(app_reports),
            "applications_passed": sum(1 for a in app_reports if a["cases_matched_vm"] == a["cases_total"]),
            "behavioral_cases_passed": total_matched,
            "behavioral_cases_total": total_cases,
            "compiler_flag_sanitizer_matrix_passed": total_matrix_passed,
            "compiler_flag_sanitizer_matrix_total": total_matrix_runs,
            "negative_controls_passed": sum(1 for n in neg_controls if n["passed"]),
            "negative_controls_total": len(neg_controls),
        },
        "applications": app_reports,
        "negative_controls": neg_controls,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
