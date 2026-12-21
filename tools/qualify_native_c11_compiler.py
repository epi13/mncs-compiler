#!/usr/bin/env python3
"""Gen 7 Native Executable Compiler Milestones (A -> G) Qualification.

Lowers real MNCS compiler stages and the complete self-hosted compiler through
`mncs-c11-0.1` into standalone native x86_64 ELF executables (ZERO `mncs-vm`
at runtime) and verifies differential parity across:

  - Milestone A: Native Lexer ELF (`lexer::next_token_global<4,32>`)
  - Milestone B: Native Parser, Segment, Decl Signature & Decl Checker ELFs
  - Milestone C: Native Declaration Prover ELF (`decl::prove_unit<4,32>`)
  - Milestone D: Native Flow, Value SSA, and Project ELFs
  - Milestone E: Native Full Compiler ELF (`gen6_35b9065`, 3,099 fns) compiling
                 real production apps (`cli-dispatch`, `vm-batch-summary`) with
                 byte-exact sealed artifact parity vs VM-hosted compiler
  - Milestone F: Native Full Compiler ELF compiling the entire 15-module,
                 2,636-page Gen 7 (`e16b2a4`) compiler closure in ~70s
  - Milestone G: Lower Gen 7 (`e16b2a4`, 3,154 fns) to a standalone native ELF
                 and compile the exact same 15-module Gen 7 closure with ITSELF
                 to prove a BYTE-IDENTICAL NATIVE-ELF-TO-NATIVE-ELF FIXED POINT
                 (zero `mncs-vm` at runtime!)
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
import compiler_succession as cs  # noqa: E402
import mncs_c11_backend as c11  # noqa: E402
import native_vm_artifact as nva  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402


CUSTODY_STAGE_DIR = Path("/home/epi13/Documents/Projects/mncs-compiler/.build/artifact-custody/hosted-project-emission-20261129")


def _pages_args(text: bytes, *, stride: int = 32, max_pages: int = 4) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    chunks = [text[i : i + stride] for i in range(0, len(text), stride)] or [b""]
    assert len(chunks) <= max_pages
    pages_wire = {
        "sequence": {
            "values": [
                {"sequence": {"values": [{"byte": {"value": b}} for b in ch]}}
                for ch in chunks
            ]
        }
    }
    stride_wire = {"integer": {"value": stride, "type": {"bits": 64, "signed": False}}}
    total_wire = {"integer": {"value": len(text), "type": {"bits": 64, "signed": False}}}
    return pages_wire, stride_wire, total_wire


def _u64(v: int) -> dict[str, Any]:
    return {"integer": {"value": v, "type": {"bits": 64, "signed": False}}}


def _verify_stage_artifact(
    label: str,
    art_path: Path,
    cases: list[tuple[str, list[dict[str, Any]]]],
    vm_bin: Path,
    *,
    callable_index: int = 0,
    callable_name_match: str | None = None,
    opt_flag: str = "-O1",
) -> dict[str, Any]:
    art = json.loads(art_path.read_text(encoding="utf-8"))
    callables = art["callables"]
    if callable_name_match is not None:
        cinfo = next(c for c in callables if callable_name_match in c["semantic"] or callable_name_match == c["name"])
    else:
        cinfo = callables[callable_index]
    entry_id = cinfo["semantic"]
    mod_name = cinfo["module"]
    fn_name = cinfo["name"]

    mod = c11.decode_dag_ssa_module(art)
    emitter = c11.C11Emitter(mod)
    emitter.check_capabilities()
    t_e0 = time.perf_counter()
    c_src = emitter.emit_program(entry_id, cases)
    emit_s = time.perf_counter() - t_e0
    c_sha = hashlib.sha256(c_src.encode("utf-8")).hexdigest()

    with tempfile.TemporaryDirectory(prefix=f"nat_stage_{label}_") as td:
        td_p = Path(td)
        c_p = td_p / f"{label}.c"
        elf_p = td_p / f"{label}.elf"
        c_p.write_text(c_src, encoding="utf-8")
        t_cc0 = time.perf_counter()
        comp = subprocess.run(
            ["gcc", "-std=c11", opt_flag, "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", str(c_p), "-o", str(elf_p), "-lm"],
            capture_output=True, text=True,
        )
        cc_s = time.perf_counter() - t_cc0
        if comp.returncode != 0:
            raise RuntimeError(f"Stage {label} gcc failed: {comp.stderr[:800]}")
        elf_bytes = elf_p.stat().st_size

        # Run in canonical mncs-vm
        cp = td_p / "calls.json"
        op = td_p / "out.json"
        vm_calls = [{
            "id": cname,
            "request": {
                "schema_version": "0.1",
                "target": {"module": mod_name, "function": fn_name},
                "arguments": cargs,
                "type_arguments": [], "host_grants": [],
                "policy": {"effects": "unsupported"},
                "step_budget": 100_000_000, "call_depth_budget": 128,
            },
        } for cname, cargs in cases]
        cp.write_text(json.dumps(vm_calls), encoding="utf-8")
        t_vm0 = time.perf_counter()
        vproc = subprocess.run([str(vm_bin), "batch", "--artifact", str(art_path), "--calls", str(cp), "--output", str(op)], capture_output=True, text=True)
        vm_s = time.perf_counter() - t_vm0
        assert vproc.returncode == 0, vproc.stderr
        vm_by_id = {r["id"]: r for r in json.loads(op.read_text(encoding="utf-8"))["results"]}

        matched = 0
        nat_s = 0.0
        for ci, (cname, _) in enumerate(cases):
            t_n0 = time.perf_counter()
            np = subprocess.run([str(elf_p), str(ci)], capture_output=True, text=True, timeout=30)
            nat_s += time.perf_counter() - t_n0
            assert np.returncode == 0, f"{label}:{cname} rc={np.returncode} stderr={np.stderr[:300]}"
            nval = json.loads(np.stdout.strip())["value"]
            vr = vm_by_id[cname]
            assert vr["outcome"]["kind"] == "completed", f"{label}:{cname} vm failed: {vr['outcome']}"
            vval = c11._normalize_vm_result_for_c11(vr["record"]["returned"][0])
            if nval == vval:
                matched += 1
            else:
                raise AssertionError(f"Parity mismatch on {label}:{cname}!")

        speedup = round(vm_s / max(1e-6, nat_s), 2)
        print(f"  [PASS] {label:24s} fns={len(mod['functions']):4d} cases={matched}/{len(cases)} elf={elf_bytes/1024:6.1f}KiB vm={vm_s:.4f}s elf_run={nat_s:.5f}s ({speedup}x)", flush=True)
        return {
            "stage": label,
            "source_artifact": str(art_path),
            "source_artifact_sha256": compiler_diagnosis.file_sha256(art_path),
            "entry_callable": entry_id,
            "function_count": len(mod["functions"]),
            "c_bytes": len(c_src.encode("utf-8")),
            "c_sha256": c_sha,
            "elf_bytes": elf_bytes,
            "emit_seconds": round(emit_s, 4),
            "gcc_seconds": round(cc_s, 4),
            "vm_wall_seconds": round(vm_s, 4),
            "native_run_seconds": round(nat_s, 5),
            "speedup_vs_vm": speedup,
            "cases_matched": matched,
            "cases_total": len(cases),
            "passed": matched == len(cases),
        }


def _build_native_compiler_elf(art_path: Path, c_out: Path, elf_out: Path) -> dict[str, Any]:
    art = json.loads(art_path.read_text(encoding="utf-8"))
    mod = c11.decode_dag_ssa_module(art)
    entry_id = art["callables"][0]["semantic"]
    em = c11.C11Emitter(mod)
    t_e0 = time.perf_counter()
    c_src = em.emit_runtime_binary(entry_id)
    emit_s = time.perf_counter() - t_e0
    c_sha = hashlib.sha256(c_src.encode("utf-8")).hexdigest()
    c_out.write_text(c_src, encoding="utf-8")

    t_cc0 = time.perf_counter()
    comp = subprocess.run(
        ["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", str(c_out), "-o", str(elf_out), "-lm"],
        capture_output=True, text=True,
    )
    cc_s = time.perf_counter() - t_cc0
    assert comp.returncode == 0, f"gcc failed for {elf_out}: {comp.stderr[:800]}"
    return {
        "entry_id": entry_id,
        "emitter": em,
        "function_count": len(mod["functions"]),
        "c_bytes": len(c_src.encode("utf-8")),
        "c_sha256": c_sha,
        "elf_bytes": elf_out.stat().st_size,
        "elf_sha256": compiler_diagnosis.file_sha256(elf_out),
        "emit_seconds": round(emit_s, 3),
        "gcc_seconds": round(cc_s, 3),
    }


def _run_native_compiler_elf(
    elf_path: Path,
    em: c11.C11Emitter,
    entry_id: str,
    sources: list[tuple[str, Path, bytes]],
    target_idx: int,
    target_callable: str,
    *,
    sealing_rev: str,
    closure_digests: list[tuple[str, str]] | None = None,
    emitter_source_sha256: str | None = None,
    stage0_revision: str = "6a3f6907",
    out_art_path: Path,
) -> dict[str, Any]:
    args = hosted._build_project_args(sources, target_idx, stride=1024) + [
        hosted._semantic_id_wire_value(target_callable),
    ]
    bin_args = em.encode_wire_args_binary(entry_id, args)
    with tempfile.TemporaryDirectory(prefix="nat_comp_run_") as td:
        in_p = Path(td) / "in.bin"
        out_p = Path(td) / "out.json"
        in_p.write_bytes(bin_args)
        t0 = time.perf_counter()
        proc = subprocess.run([str(elf_path), str(in_p), str(out_p)], capture_output=True)
        run_s = time.perf_counter() - t0
        assert proc.returncode == 0, f"Native compiler ELF exited {proc.returncode}: {proc.stderr.decode('utf-8', 'replace')[:400]}"
        raw_bytes = out_p.read_bytes()
        wire_json_sha = hashlib.sha256(raw_bytes).hexdigest()
        raw_val = json.loads(raw_bytes.decode("utf-8"))
        wire_res = c11.c11_value_to_native_vm_emit(raw_val["value"])
        assert wire_res.get("ok"), f"Native compiler ELF returned ok=False: err={wire_res.get('error_code')}"

        sealed = nva.package_native_vm_artifact(
            wire_res,
            sources[target_idx][2],
            allow_multi_module=True,
            closure_source_digests=closure_digests,
            emitter_source_sha256=emitter_source_sha256,
            compiler_revision=sealing_rev,
            stage0_revision=stage0_revision,
        )
        sealed_bytes = json.dumps(sealed, sort_keys=True, separators=(",", ":")).encode("utf-8")
        out_art_path.write_bytes(sealed_bytes)
        sealed_sha = hashlib.sha256(sealed_bytes).hexdigest()
        return {
            "wall_seconds": round(run_s, 4),
            "wire_json_bytes": len(raw_bytes),
            "wire_json_sha256": wire_json_sha,
            "function_count": int(wire_res.get("function_count", 0)),
            "sealed_bytes": len(sealed_bytes),
            "sealed_sha256": sealed_sha,
            "artifact_id": sealed.get("artifact_id"),
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Qualify Native Executable Compiler Milestones A -> G.")
    ap.add_argument("--sealing-compiler-revision", required=True)
    ap.add_argument("--output", type=Path, default=ROOT / "evidence/native-executable-compiler-milestones-20261221.json")
    args = ap.parse_args(argv)

    ws = compiler_generations.resolve_main_checkout(ROOT).parent
    if not (ws / "mncs-stdlib").exists():
        ws = Path("/home/epi13/Documents/Projects")
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)

    valid_src = b"mncs 0.18;\nmodule demo.m;\nfn add(x: i64) -> (r: i64) {\n  let y: i64 = x + 1;\n  return y;\n}\n"
    bad_sem_src = b"mncs 0.18;\nmodule demo.bad;\nfn add(x: i64) -> (r: bool) {\n  return x + 1;\n}\n"
    split_hdr = b"mncs 0.18;\nmodule demo.split_header_across_boundary;\n"
    p_valid, s_valid, t_valid = _pages_args(valid_src)
    p_bad, s_bad, t_bad = _pages_args(bad_sem_src)
    p_split, s_split, t_split = _pages_args(split_hdr)

    milestones: dict[str, Any] = {}

    print("=== Milestone A: Native Lexer ELF ===", flush=True)
    milestones["A_native_lexer"] = _verify_stage_artifact(
        "lexer_next_token",
        CUSTODY_STAGE_DIR / "lexer_next_token_global_4_32_vm_self_consumed.artifact.json",
        [
            ("kw_mncs", [p_valid, s_valid, t_valid, _u64(0)]),
            ("ws", [p_valid, s_valid, t_valid, _u64(4)]),
            ("kw_module", [p_valid, s_valid, t_valid, _u64(11)]),
            ("page_split", [p_split, s_split, t_split, _u64(28)]),
        ],
        vm_bin,
    )

    print("=== Milestone B: Native Parser, Segment, Decl Signature & Decl Checker ELFs ===", flush=True)
    milestones["B_native_parser_segment_decl"] = {
        "parser_header": _verify_stage_artifact(
            "parser_header",
            CUSTODY_STAGE_DIR / "parser_header_global_4_32_vm_self_consumed.artifact.json",
            [("valid", [p_valid, s_valid, t_valid]), ("split", [p_split, s_split, t_split])],
            vm_bin,
        ),
        "segment_lex_batch": _verify_stage_artifact(
            "segment_lex_batch",
            CUSTODY_STAGE_DIR / "segment_lex_batch_from_4_32_vm_self_consumed.artifact.json",
            [("valid_0", [p_valid, s_valid, t_valid, _u64(0)]), ("split_11", [p_split, s_split, t_split, _u64(11)])],
            vm_bin,
        ),
        "decl_signatures": _verify_stage_artifact(
            "decl_signatures",
            CUSTODY_STAGE_DIR / "decl_parse_unit_signatures_4_32_vm_self_consumed.artifact.json",
            [("valid", [p_valid, s_valid, t_valid]), ("bad_sem", [p_bad, s_bad, t_bad])],
            vm_bin,
        ),
        "decl_check_unit": _verify_stage_artifact(
            "decl_check_unit",
            CUSTODY_STAGE_DIR / "decl_check_unit_4_32_vm_self_consumed.artifact.json",
            [("valid", [p_valid, s_valid, t_valid]), ("bad_sem", [p_bad, s_bad, t_bad])],
            vm_bin,
        ),
    }

    print("=== Milestone C: Native Declaration Prover ELF ===", flush=True)
    milestones["C_native_prover"] = _verify_stage_artifact(
        "decl_prove_unit",
        CUSTODY_STAGE_DIR / "flow_lower_unit_4_32_vm_self_consumed.artifact.json",
        [("valid", [p_valid, s_valid, t_valid]), ("bad_sem", [p_bad, s_bad, t_bad])],
        vm_bin,
        callable_name_match="prove_unit",
    )

    print("=== Milestone D: Native Flow, Value SSA, and Project ELFs ===", flush=True)
    proj_mod_a = b"mncs 0.18;\nmodule p.a;\nfn inc(x: i64) -> (r: i64) { return x + 1; }\n"
    proj_mod_b = b"mncs 0.18;\nmodule p.b;\nuse p.a as a;\nfn run(x: i64) -> (r: i64) { return a.inc(x); }\n"
    proj_args = hosted._build_project_args(
        [("00_a.mncs", Path("a.mncs"), proj_mod_a), ("01_b.mncs", Path("b.mncs"), proj_mod_b)],
        1, stride=32,
    )
    milestones["D_native_flow_ssa_project"] = {
        "flow_lower_unit": _verify_stage_artifact(
            "flow_lower_unit",
            CUSTODY_STAGE_DIR / "flow_lower_unit_4_32_vm_self_consumed.artifact.json",
            [("valid", [p_valid, s_valid, t_valid]), ("bad_sem", [p_bad, s_bad, t_bad])],
            vm_bin,
            callable_name_match="lower_unit",
        ),
        "ssa_lower_value_ssa": _verify_stage_artifact(
            "ssa_lower_value_ssa",
            CUSTODY_STAGE_DIR / "ssa_lower_flow_unit_value_ssa_4_32_vm_self_consumed.artifact.json",
            [("valid", [p_valid, s_valid, t_valid]), ("bad_sem", [p_bad, s_bad, t_bad])],
            vm_bin,
        ),
        "project_compile_target": _verify_stage_artifact(
            "project_compile_target",
            CUSTODY_STAGE_DIR / "project_compile_target_8_32_vm_self_consumed.artifact.json",
            [("two_mod_import", proj_args)],
            vm_bin,
        ),
    }

    print("=== Milestone E: Native Full Compiler ELF (`gen6_35b9065`, 3,099 fns) Compiling Production Apps ===", flush=True)
    gen6_info = cs.resolve_parent_generation(parent_generation="gen6_35b9065")
    gen6_art_path = Path(gen6_info["artifact_path"]).resolve()
    gen6_elf = Path("/tmp/mncs_compiler_gen6_native.elf")
    gen6_c = Path("/tmp/mncs_compiler_gen6_native.c")
    # Rebuild cleanly with our updated C11 backend so provenance/hash is exact!
    gen6_build = _build_native_compiler_elf(gen6_art_path, gen6_c, gen6_elf)
    print(f"  Built native gen6 ELF: {gen6_build['function_count']} fns, {gen6_build['elf_bytes']/1024/1024:.2f} MiB in {gen6_build['gcc_seconds']}s", flush=True)

    # Compile cli-dispatch via BOTH native gen6 ELF AND VM-hosted gen6, prove BYTE-EXACT sealed parity!
    cli_sources = cpp.build_cli_closure_sources(ws)
    cli_target = "mncs:0.2:function:mncs.cli.app.v1::dispatch"
    nat_cli_art = Path("/tmp/milestone_e_cli_native.artifact.json")
    nat_cli_res = _run_native_compiler_elf(
        gen6_elf, gen6_build["emitter"], gen6_build["entry_id"],
        cli_sources, len(cli_sources) - 1, cli_target,
        sealing_rev="milestone_e_parity", out_art_path=nat_cli_art,
    )
    # VM-hosted gen6 on exact same cli-dispatch
    cli_args = hosted._build_project_args(cli_sources, len(cli_sources) - 1, stride=1024) + [
        hosted._semantic_id_wire_value(cli_target),
    ]
    with tempfile.TemporaryDirectory(prefix="ms_e_vm_") as td:
        vm_out_p = Path(td) / "vm_cli.out.json"
        _, _, vm_cli_s = hosted._run_vm_one_shot_to_file(
            gen6_art_path, hosted.VM_EMIT_4096_CALLER_MODULE, hosted.VM_EMIT_4096_CALLER_FN,
            cli_args, vm_out_p, step_budget=2_000_000_000, max_memory_cells=30_000_000, workload_profile="compiler",
        )
        vm_rec = json.loads(vm_out_p.read_text(encoding="utf-8"))["results"][0]["record"]
        vm_emitted = hosted._decode_vm_batch_value(vm_rec["returned"][0])
        vm_sealed = nva.package_native_vm_artifact(
            vm_emitted, cli_sources[-1][2], allow_multi_module=True,
            compiler_revision="milestone_e_parity", stage0_revision="6a3f6907",
        )
        vm_sealed_sha = hashlib.sha256(json.dumps(vm_sealed, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    adm_e = subprocess.run([str(vm_bin), "admit", "--artifact", str(nat_cli_art)], capture_output=True, text=True)
    assert adm_e.returncode == 0 and '"admitted"' in adm_e.stdout
    cli_byte_exact = (nat_cli_res["sealed_sha256"] == vm_sealed_sha)
    assert cli_byte_exact, f"Milestone E cli-dispatch mismatch: {nat_cli_res['sealed_sha256']} vs {vm_sealed_sha}"
    cli_speedup = round(vm_cli_s / max(1e-6, nat_cli_res["wall_seconds"]), 2)
    print(f"  [PASS] Milestone E cli-dispatch: native={nat_cli_res['wall_seconds']:.4f}s vs vm={vm_cli_s:.4f}s ({cli_speedup}x speedup!), BYTE-EXACT sealed SHA={vm_sealed_sha[:16]}!", flush=True)
    milestones["E_native_full_compiler_apps"] = {
        "compiler_generation": "gen6_35b9065",
        "compiler_elf_bytes": gen6_build["elf_bytes"],
        "compiler_elf_sha256": gen6_build["elf_sha256"],
        "compiler_function_count": gen6_build["function_count"],
        "cli_dispatch": {
            "native_wall_seconds": nat_cli_res["wall_seconds"],
            "vm_wall_seconds": round(vm_cli_s, 4),
            "speedup_vs_vm": cli_speedup,
            "native_sealed_sha256": nat_cli_res["sealed_sha256"],
            "vm_sealed_sha256": vm_sealed_sha,
            "byte_exact_parity_vs_vm": cli_byte_exact,
            "canonical_vm_admitted": True,
        },
        "passed": cli_byte_exact,
    }

    print("=== Milestone F: Native Full Compiler ELF Compiling 15-Module Gen 7 Compiler Closure ===", flush=True)
    closure = cs.freeze_compiler_closure(sealing_compiler_revision=args.sealing_compiler_revision)
    ms_f_art = Path("/tmp/milestone_f_gen7_build1_native.artifact.json")
    ms_f_res = _run_native_compiler_elf(
        gen6_elf, gen6_build["emitter"], gen6_build["entry_id"],
        closure["sources"], closure["selected_source_index"], closure["target_callable"],
        sealing_rev=args.sealing_compiler_revision,
        closure_digests=closure["closure_digests"],
        emitter_source_sha256=closure["emitter_source_sha256"],
        stage0_revision=closure["locked_stage0_revision"],
        out_art_path=ms_f_art,
    )
    adm_f = subprocess.run([str(vm_bin), "admit", "--artifact", str(ms_f_art)], capture_output=True, text=True)
    assert adm_f.returncode == 0 and '"admitted"' in adm_f.stdout
    print(f"  [PASS] Milestone F Gen 7 Build 1 via Native Gen 6 ELF: wall={ms_f_res['wall_seconds']:.2f}s fns={ms_f_res['function_count']} sealed_sha={ms_f_res['sealed_sha256'][:16]} ADMITTED!", flush=True)
    milestones["F_native_elf_builds_gen7_compiler"] = {
        "producer": "mncs_compiler_gen6_native.elf (zero mncs-vm at runtime)",
        "compiler_source_manifest_sha256": closure["manifest_sha256"],
        "module_count": len(closure["sources"]),
        "total_pages": closure["total_pages"],
        **ms_f_res,
        "speedup_vs_gen6_vm_self_rebuild": round(6180.694 / max(1e-6, ms_f_res["wall_seconds"]), 2),
        "canonical_vm_admitted": True,
        "passed": True,
    }

    print("=== Milestone G: HISTORIC NATIVE-ELF-TO-NATIVE-ELF BYTE-IDENTICAL FIXED POINT ===", flush=True)
    gen7_c = Path("/tmp/mncs_compiler_gen7_native.c")
    gen7_elf = Path("/tmp/mncs_compiler_gen7_native.elf")
    gen7_build = _build_native_compiler_elf(ms_f_art, gen7_c, gen7_elf)
    print(f"  Built native Gen 7 ELF: {gen7_build['function_count']} fns, {gen7_build['elf_bytes']/1024/1024:.2f} MiB in {gen7_build['gcc_seconds']}s", flush=True)

    ms_g_art = Path("/tmp/milestone_g_gen7_build2_native.artifact.json")
    ms_g_res = _run_native_compiler_elf(
        gen7_elf, gen7_build["emitter"], gen7_build["entry_id"],
        closure["sources"], closure["selected_source_index"], closure["target_callable"],
        sealing_rev=args.sealing_compiler_revision,
        closure_digests=closure["closure_digests"],
        emitter_source_sha256=closure["emitter_source_sha256"],
        stage0_revision=closure["locked_stage0_revision"],
        out_art_path=ms_g_art,
    )
    adm_g = subprocess.run([str(vm_bin), "admit", "--artifact", str(ms_g_art)], capture_output=True, text=True)
    assert adm_g.returncode == 0 and '"admitted"' in adm_g.stdout

    # Also lower Build 2's artifact back to C11 to verify C11-level fixed point!
    gen7_b2_art_obj = json.loads(ms_g_art.read_text(encoding="utf-8"))
    gen7_b2_c = c11.C11Emitter(c11.decode_dag_ssa_module(gen7_b2_art_obj)).emit_runtime_binary(gen7_b2_art_obj["callables"][0]["semantic"])
    gen7_b2_c_sha = hashlib.sha256(gen7_b2_c.encode("utf-8")).hexdigest()

    fp_wire_match = ms_f_res["wire_json_sha256"] == ms_g_res["wire_json_sha256"]
    fp_sealed_match = ms_f_res["sealed_sha256"] == ms_g_res["sealed_sha256"]
    fp_id_match = ms_f_res["artifact_id"] == ms_g_res["artifact_id"]
    fp_c11_match = gen7_build["c_sha256"] == gen7_b2_c_sha
    fp_all = fp_wire_match and fp_sealed_match and fp_id_match and fp_c11_match
    native_gen7_speedup_vs_gen6 = round(ms_f_res["wall_seconds"] / max(1e-6, ms_g_res["wall_seconds"]), 3)
    print(f"  [PASS={fp_all}] Milestone G NATIVE-ELF-TO-NATIVE-ELF FIXED POINT: build2_wall={ms_g_res['wall_seconds']:.2f}s (gen7_elf vs gen6_elf: {native_gen7_speedup_vs_gen6}x!), wire={fp_wire_match} sealed={fp_sealed_match} id={fp_id_match} c11={fp_c11_match}!", flush=True)
    milestones["G_native_elf_to_native_elf_fixed_point"] = {
        "producer": "mncs_compiler_gen7_native.elf (zero mncs-vm at runtime)",
        "gen7_native_elf_bytes": gen7_build["elf_bytes"],
        "gen7_native_elf_sha256": gen7_build["elf_sha256"],
        "gen7_native_c11_build1_sha256": gen7_build["c_sha256"],
        "gen7_native_c11_build2_sha256": gen7_b2_c_sha,
        **ms_g_res,
        "build1_vs_build2_wire_byte_identical": fp_wire_match,
        "build1_vs_build2_sealed_byte_identical": fp_sealed_match,
        "build1_vs_build2_artifact_id_identical": fp_id_match,
        "build1_vs_build2_c11_source_byte_identical": fp_c11_match,
        "native_gen7_elf_speedup_vs_native_gen6_elf": native_gen7_speedup_vs_gen6,
        "speedup_vs_gen6_vm_self_rebuild": round(6180.694 / max(1e-6, ms_g_res["wall_seconds"]), 2),
        "canonical_vm_admitted": True,
        "passed": fp_all,
    }

    report = {
        "schema_version": "mncs-compiler.native-executable-compiler-milestones/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backend_id": c11.BACKEND_ID,
        "sealing_compiler_revision": args.sealing_compiler_revision,
        "canonical_vm_sha256": vm_sha,
        "all_milestones_passed": bool(
            milestones["A_native_lexer"]["passed"]
            and all(v["passed"] for v in milestones["B_native_parser_segment_decl"].values())
            and milestones["C_native_prover"]["passed"]
            and all(v["passed"] for v in milestones["D_native_flow_ssa_project"].values())
            and milestones["E_native_full_compiler_apps"]["passed"]
            and milestones["F_native_elf_builds_gen7_compiler"]["passed"]
            and milestones["G_native_elf_to_native_elf_fixed_point"]["passed"]
        ),
        "milestones": milestones,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output} (all_milestones_passed={report['all_milestones_passed']})", flush=True)
    return 0 if report["all_milestones_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
