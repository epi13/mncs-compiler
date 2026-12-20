#!/usr/bin/env python3
"""Schema-driven, Stage-0-verified production ecosystem qualification expander.

Discovers unverified pure concrete production modules across all 44 ecosystem
repositories, selects operationally meaningful (non-zero-arg, non-accessor)
entrypoints from independent locked Stage-0 (`6a3f6907`) elaboration, synthesizes
deterministic type-exact multi-case behavioral corpora, compiles unchanged
production closures through a verified self-hosted compiler generation using
bounded parallel `mncs-vm batch --workers N`, seals and admits each generated
artifact in a fresh canonical `mncs-vm`, and verifies complete returned values
and canonical type identities against locked Stage-0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import native_test_comparison_bridge as nt_bridge  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_vm_emit as single_emit  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import test_project as proj_probe  # noqa: E402
import os  # noqa: E402


class _PersistentProjectOracle:
    """Keep ONE locked Stage-0 `project_oracle` probe open across all candidates."""

    def __init__(self) -> None:
        self._prev = {
            k: os.environ.get(k)
            for k in ("MNCS_PROBE_BIN", "MNCS_PROBE_BACKEND", "MNCS_PROBE_MODULES")
        }
        os.environ["MNCS_PROBE_BIN"] = str(decl_vm.LOCKED_ORACLE_PROBE)
        os.environ["MNCS_PROBE_BACKEND"] = "none"
        os.environ["MNCS_PROBE_MODULES"] = "source"
        self.probe = proj_probe.Probe()

    def elaborate(self, root_src: str, modules: dict[str, str]) -> dict[str, Any]:
        return self.probe.send({"project_oracle": {"root": root_src, "modules": modules}})

    def close(self) -> None:
        try:
            self.probe.close()
        finally:
            for k, v in self._prev.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


def _stage0_eval_cases(
    mod_name: str,
    src_text: str,
    deps_map: dict[str, str],
    fn_name: str,
    cases: list[tuple[str, list[dict[str, Any]]]],
) -> list[dict[str, Any]]:
    """Run all behavioral cases for one module against ONE locked Stage-0 oracle process."""
    with tempfile.TemporaryDirectory(prefix="mncs_s0_exp_") as td:
        lib_root = Path(td)
        # Stage root + every transitive dependency in standard module-path layout
        all_mods = dict(deps_map)
        all_mods[mod_name] = src_text
        for mname, msrc in all_mods.items():
            # Stage both exact path and unversioned `.v1` stem path so Stage-0 resolver always finds it
            rel_parts = mname.split(".")
            p_exact = lib_root.joinpath(*rel_parts).with_suffix(".mncs")
            p_exact.parent.mkdir(parents=True, exist_ok=True)
            p_exact.write_text(msrc, encoding="utf-8")
            if rel_parts[-1].startswith("v") and rel_parts[-1][1:].isdigit() and len(rel_parts) >= 2:
                p_stem = lib_root.joinpath(*rel_parts[:-1]).with_suffix(".mncs")
                p_stem.parent.mkdir(parents=True, exist_ok=True)
                if not p_stem.exists():
                    p_stem.write_text(msrc, encoding="utf-8")
        oracle = single_emit.Stage0ModuleOracle(
            mod_name,
            [lib_root],
            probe_bin=decl_vm.LOCKED_ORACLE_PROBE.resolve(),
            toolchain_identity_root=lib_root,
        )
        out: list[dict[str, Any]] = []
        try:
            for cname, args in cases:
                try:
                    ores = oracle.call(fn_name, args)
                except Exception as exc:
                    ores = {"status": "oracle_error", "error": str(exc)}
                out.append({"case": cname, "args": args, "oracle": ores})
        finally:
            try:
                oracle.close()
            except Exception:
                pass
        return out

TRIVIAL_FN_NAMES = {
    "request_schema",
    "response_schema",
    "schema_version",
    "version",
    "module_id",
    "module_name",
    "default_version",
    "schema_id",
    "contract_schema",
}

MAX_SYNTH_EXACT_SEQ = 64
MAX_SYNTH_UPTO_LEN = 4


def _resolve_ws(checkout: Path) -> Path:
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    if not (ws / "mncs-stdlib").exists():
        ws = Path("/home/epi13/Documents/Projects")
    return ws


def _synth_value(
    ty: Any,
    seed: int,
    rec_by_id: dict[str, dict[str, Any]],
    fin_by_id: dict[str, dict[str, Any]],
    depth: int = 0,
) -> dict[str, Any] | None:
    if depth > 6:
        return None
    if ty == "bool" or ty == "Bool":
        return {"boolean": {"value": bool(seed % 2 == 1)}}
    if ty == "byte" or ty == "Byte":
        vals = [0, 65, 97, 48, 122, 255]
        return {"byte": {"value": vals[seed % len(vals)]}}
    if isinstance(ty, dict):
        if "integer" in ty:
            info = ty["integer"]
            bits = int(info["bits"])
            signed = bool(info["signed"])
            if signed:
                vals = [0, 1, 7, -3, 19, 42]
                if bits == 8:
                    vals = [0, 1, 7, -3, 19, 42]
                v = vals[seed % len(vals)]
            else:
                vals = [0, 1, 3, 7, 19, 42]
                v = vals[seed % len(vals)]
            return {"integer": {"value": v, "type": {"bits": bits, "signed": signed}}}
        if "finite" in ty:
            fid = ty["finite"]["identity"]
            fmeta = fin_by_id.get(fid)
            if not fmeta or not fmeta.get("variants"):
                return None
            variants = sorted(fmeta["variants"], key=lambda v: int(v["discriminant"]))
            var = variants[seed % len(variants)]
            payload_items = []
            for idx, pf in enumerate(var.get("payload", [])):
                pname = pf["name"] if isinstance(pf, dict) else pf[0]
                pty = pf["ty"] if isinstance(pf, dict) else pf[1]
                pv = _synth_value(pty, seed + idx + 1, rec_by_id, fin_by_id, depth + 1)
                if pv is None:
                    return None
                payload_items.append([pname, pv])
            return {
                "finite": {
                    "type_identity": fid,
                    "variant_identity": var["identity"],
                    "discriminant": int(var["discriminant"]),
                    "payload": payload_items,
                }
            }
        if "record" in ty:
            rid = ty["record"]["identity"]
            rmeta = rec_by_id.get(rid)
            if not rmeta:
                return None
            raw_fields = rmeta.get("fields", [])
            norm = [
                (f["name"], f["ty"]) if isinstance(f, dict) else (f[0], f[1])
                for f in raw_fields
            ]
            norm.sort(key=lambda kv: kv[0])
            fields_out = []
            for idx, (fname, fty) in enumerate(norm):
                fv = _synth_value(fty, seed + idx, rec_by_id, fin_by_id, depth + 1)
                if fv is None:
                    return None
                fields_out.append([fname, fv])
            return {
                "record": {
                    "type_identity": rid,
                    "name": rmeta["name"],
                    "fields": fields_out,
                }
            }
        if "sequence" in ty:
            seq = ty["sequence"]
            elem_ty = seq["element"]
            bnd = seq["bound"]
            if "exact" in bnd:
                n = int(bnd["exact"])
                if n > MAX_SYNTH_EXACT_SEQ:
                    return None
                length = n
            elif "up_to" in bnd:
                cap = int(bnd["up_to"])
                if seed == 0:
                    length = 0
                else:
                    length = min(cap, 1 + ((seed - 1) % MAX_SYNTH_UPTO_LEN))
            else:
                return None
            vals = []
            for i in range(length):
                ev = _synth_value(elem_ty, seed + i, rec_by_id, fin_by_id, depth + 1)
                if ev is None:
                    return None
                vals.append(ev)
            return {"sequence": {"values": vals}}
    return None


def _can_vm_accept_type(
    ty: Any,
    rec_by_id: dict[str, dict[str, Any]],
    fin_by_id: dict[str, dict[str, Any]],
    depth: int = 0,
) -> bool:
    """Check if type is cleanly supported by our synthesis + VM wire ABI."""
    if depth > 5:
        return False
    if ty in ("bool", "Bool", "byte", "Byte"):
        return True
    if isinstance(ty, dict):
        if "integer" in ty:
            return int(ty["integer"]["bits"]) in (8, 16, 32, 64)
        if "finite" in ty:
            fmeta = fin_by_id.get(ty["finite"]["identity"])
            if not fmeta or not fmeta.get("variants"):
                return False
            for v in fmeta["variants"]:
                for pf in v.get("payload", []):
                    pty = pf["ty"] if isinstance(pf, dict) else pf[1]
                    if not _can_vm_accept_type(pty, rec_by_id, fin_by_id, depth + 1):
                        return False
            return True
        if "record" in ty:
            rmeta = rec_by_id.get(ty["record"]["identity"])
            if not rmeta:
                return False
            for f in rmeta.get("fields", []):
                fty = f["ty"] if isinstance(f, dict) else f[1]
                if not _can_vm_accept_type(fty, rec_by_id, fin_by_id, depth + 1):
                    return False
            return True
        if "sequence" in ty:
            bnd = ty["sequence"]["bound"]
            if "exact" in bnd and int(bnd["exact"]) > MAX_SYNTH_EXACT_SEQ:
                return False
            return _can_vm_accept_type(ty["sequence"]["element"], rec_by_id, fin_by_id, depth + 1)
    return False


def _select_entrypoint_and_cases(
    mod_name: str,
    src_text: str,
    deps_map: dict[str, str],
    oracle_session: _PersistentProjectOracle,
) -> tuple[dict[str, Any] | None, str | None]:
    """Elaborate module via independent locked Stage-0 (`6a3f6907`), pick the
    richest operational non-zero-arg concrete function, and synthesize >= 3
    Stage-0-verified behavioral cases."""
    try:
        s0 = oracle_session.elaborate(src_text, deps_map)
    except Exception as exc:
        return None, f"stage0_elaboration_failed: {exc}"
    prog = s0.get("program")
    if not prog:
        return None, "stage0_no_program"

    rec_by_id = {r["identity"]: r for r in prog.get("record_types", [])}
    fin_by_id = {f["identity"]: f for f in prog.get("finite_types", [])}

    # Filter to concrete pure functions declared in this module with >= 1 input and non-trivial name
    candidates = []
    for fn in prog.get("functions", []):
        if fn.get("module") != mod_name:
            continue
        fname = fn.get("name", "")
        if fname in TRIVIAL_FN_NAMES or fname.startswith("_"):
            continue
        if fn.get("type_parameters"):
            continue
        if fn.get("effects"):
            continue
        inputs = fn.get("inputs", [])
        outputs = fn.get("outputs", [])
        if not inputs or len(outputs) != 1:
            continue
        if not all(_can_vm_accept_type(inp["ty"], rec_by_id, fin_by_id) for inp in inputs):
            continue
        if not _can_vm_accept_type(outputs[0]["ty"], rec_by_id, fin_by_id):
            continue
        # Score richness: prefer functions taking records/finites/sequences or multiple inputs
        score = len(inputs)
        for inp in inputs:
            if isinstance(inp["ty"], dict):
                if "finite" in inp["ty"]:
                    score += 5
                elif "record" in inp["ty"]:
                    score += 4
                elif "sequence" in inp["ty"]:
                    score += 3
        candidates.append((score, fname, fn))

    if not candidates:
        return None, "no_non_trivial_concrete_entrypoint"

    candidates.sort(key=lambda item: (-item[0], item[1]))

    # Try top candidates until we get one with >= 2 Stage-0 returning cases!
    for _, fname, fn in candidates[:4]:
        inputs = fn["inputs"]
        num_cases = 4
        # If first input is a small finite enum, sweep all variants up to 6
        if isinstance(inputs[0]["ty"], dict) and "finite" in inputs[0]["ty"]:
            fmeta = fin_by_id.get(inputs[0]["ty"]["finite"]["identity"])
            if fmeta:
                num_cases = max(4, min(6, len(fmeta.get("variants", []))))

        cases: list[tuple[str, list[dict[str, Any]]]] = []
        seen_args_json: set[str] = set()
        for seed in range(num_cases + 4):
            if len(cases) >= num_cases:
                break
            arg_vals = []
            ok_synth = True
            for pi, inp in enumerate(inputs):
                v = _synth_value(inp["ty"], seed + pi, rec_by_id, fin_by_id)
                if v is None:
                    ok_synth = False
                    break
                arg_vals.append(v)
            if not ok_synth:
                continue
            key = json.dumps(arg_vals, sort_keys=True, separators=(",", ":"))
            if key in seen_args_json:
                continue
            seen_args_json.add(key)
            cases.append((f"case_{len(cases)}", arg_vals))

        if len(cases) < 2:
            continue

        # Run all cases on independent locked Stage-0 (`6a3f6907`)
        try:
            oracle_results = _stage0_eval_cases(mod_name, src_text, deps_map, fname, cases)
        except Exception as exc:
            continue
        returned_count = sum(1 for r in oracle_results if r["oracle"].get("status") == "returned")

        if returned_count >= 2:
            return {
                "function": fname,
                "callable": f"mncs:0.2:function:{mod_name}::{fname}",
                "input_count": len(inputs),
                "cases": oracle_results,
                "stage0_returned_cases": returned_count,
            }, None

    return None, "no_entrypoint_with_2_stage0_returning_cases"


def _normalize_value_for_parity(val: Any) -> Any:
    """Canonical structural + type-identity signature matching Stage-0 wire and VM batch value."""
    if isinstance(val, dict):
        # Stage-0 wire format
        if "integer" in val:
            t = val["integer"]["type"]
            return ("int", int(t["bits"]), bool(t["signed"]), int(val["integer"]["value"]))
        if "boolean" in val:
            return ("bool", bool(val["boolean"]["value"]))
        if "byte" in val:
            return ("byte", int(val["byte"]["value"]))
        if "record" in val:
            r = val["record"]
            raw_f = r["fields"]
            pairs = sorted(
                [(f["name"], f["value"]) if isinstance(f, dict) else (f[0], f[1]) for f in raw_f],
                key=lambda x: x[0],
            )
            return ("record", r["type_identity"], tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "finite" in val:
            f = val["finite"]
            raw_p = f.get("payload", [])
            pairs = sorted(
                [(p["name"], p["value"]) if isinstance(p, dict) else (p[0], p[1]) for p in raw_p],
                key=lambda x: x[0],
            )
            return ("finite", f["type_identity"], int(f["discriminant"]), tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "sequence" in val:
            return ("seq", tuple(_normalize_value_for_parity(e) for e in val["sequence"]["values"]))
        # VM batch Value format
        if "Integer" in val:
            i = val["Integer"]
            return ("int", int(i["bits"]), bool(i["signed"]), int(i["value"]))
        if "Boolean" in val:
            return ("bool", bool(val["Boolean"]))
        if "Byte" in val:
            return ("byte", int(val["Byte"]))
        if "Record" in val:
            r = val["Record"]
            pairs = sorted(r["fields"], key=lambda x: x[0])
            return ("record", r["type_identity"], tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "Finite" in val:
            f = val["Finite"]
            pairs = sorted(f.get("payload", []), key=lambda x: x[0])
            return ("finite", f["type_identity"], int(f["discriminant"]), tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "Sequence" in val:
            return ("seq", tuple(_normalize_value_for_parity(e) for e in val["Sequence"]["elements"]))
    return val


def run_ecosystem_expansion(
    *,
    generation: str = "latest",
    gap_path: Path = ROOT / "evidence/ecosystem-gap-classification-20261220.json",
    inventory_path: Path = ROOT / "evidence/ecosystem-production-inventory-20261220.json",
    max_targets: int = 160,
    workers: int = 4,
    checkout: Path = ROOT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    ws = _resolve_ws(checkout)
    mod_index = nt_bridge.build_workspace_module_index(ws)
    gap_doc = json.loads(gap_path.read_text(encoding="utf-8"))
    inv_doc = json.loads(inventory_path.read_text(encoding="utf-8"))
    gen_info = compiler_generations.resolve_compiler_generation(
        generation, checkout=checkout, verify_vm_admission=True
    )
    compiler_art = Path(gen_info["artifact_path"]).resolve()
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)
    lock = json.loads((hosted.BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
    stage0_rev = lock["revision"]

    # Order candidates: unrepresented repos FIRST (round-robin so EVERY repo gets covered!),
    # then remaining unattempted pure concrete modules!
    unrep_repos = {r["repository"] for r in gap_doc.get("unrepresented_repositories_with_ready_modules", [])}
    ready_mods = [
        m for m in gap_doc["modules"]
        if m["gap_classification"] == "unattempted_pure_concrete_ready"
    ]
    by_repo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in ready_mods:
        by_repo[m["repository"]].append(m)

    # Round-robin pick from unrepresented repos first, then remaining repos
    ordered_candidates: list[dict[str, Any]] = []
    for repo_group in (sorted(unrep_repos), sorted(set(by_repo.keys()) - unrep_repos)):
        queues = {r: list(by_repo[r]) for r in repo_group if r in by_repo}
        while queues:
            for r in list(queues.keys()):
                if queues[r]:
                    ordered_candidates.append(queues[r].pop(0))
                if not queues[r]:
                    del queues[r]

    selected_targets: list[dict[str, Any]] = []
    skipped_candidates: list[dict[str, Any]] = []

    print(f"Discovering Stage-0 behavioral corpora across {len(ordered_candidates)} ready production modules (cap={max_targets})...", flush=True)
    oracle_session = _PersistentProjectOracle()
    try:
        for item in ordered_candidates:
            if len(selected_targets) >= max_targets:
                break
            mod_name = item["module_name"]
            repo = item["repository"]
            abs_p = ws / repo / item["relative_path"]
            raw = abs_p.read_bytes()
            src_text = raw.decode("utf-8", errors="replace")
            deps, _, missing = nt_bridge.resolve_transitive_closure(src_text, module_index=mod_index)
            if missing:
                skipped_candidates.append({"repository": repo, "module": mod_name, "reason": f"missing_deps:{missing}"})
                continue
            # Ensure total closure fits comfortably in <4096,1024> (skip only if > 60 modules or > 3800 pages)
            if len(deps) + 1 > 60:
                skipped_candidates.append({"repository": repo, "module": mod_name, "reason": "closure_exceeds_60_modules"})
                continue

            ep, err = _select_entrypoint_and_cases(mod_name, src_text, deps, oracle_session)
            if ep is None:
                skipped_candidates.append({"repository": repo, "module": mod_name, "reason": err})
                continue

            srcs: list[tuple[str, Path, bytes]] = [
                (f"{idx:02d}_{k.replace('.', '_')}.mncs", mod_index.get(k, abs_p), txt.encode("utf-8"))
                for idx, (k, txt) in enumerate(sorted(deps.items()))
            ]
            srcs.append((f"{len(srcs):02d}_{abs_p.name}", abs_p, raw))
            selected_targets.append({
                "repository": repo,
                "module": mod_name,
                "relative_path": item["relative_path"],
                "sources": srcs,
                "entrypoint": ep,
            })
            if len(selected_targets) % 20 == 0:
                print(f"  Stage-0 ready: {len(selected_targets)} targets (skipped {len(skipped_candidates)})", flush=True)
    finally:
        oracle_session.close()

    print(f"Prepared {len(selected_targets)} Stage-0-verified operational targets across {len({t['repository'] for t in selected_targets})} repos. Compiling via {gen_info['generation']} (--workers {workers})...", flush=True)

    # Compile in bounded chunks of 24 targets per mncs-vm batch call so memory stays bounded!
    results: list[dict[str, Any]] = []
    passed_count = 0
    failed_compile = 0
    failed_parity = 0
    total_cases_passed = 0
    total_cases_attempted = 0
    verified_modules_by_repo: dict[str, list[str]] = defaultdict(list)

    chunk_size = 24
    for start in range(0, len(selected_targets), chunk_size):
        chunk = selected_targets[start : start + chunk_size]
        comp_calls = []
        for idx, t in enumerate(chunk):
            tid = f"exp_{start + idx:03d}_{t['module']}"
            args = hosted._build_project_args(t["sources"], len(t["sources"]) - 1, stride=1024) + [
                hosted._semantic_id_wire_value(t["entrypoint"]["callable"]),
            ]
            comp_calls.append({
                "id": tid,
                "request": {
                    "schema_version": "0.1",
                    "target": {"module": hosted.VM_EMIT_4096_CALLER_MODULE, "function": hosted.VM_EMIT_4096_CALLER_FN},
                    "arguments": args,
                    "type_arguments": [],
                    "host_grants": [],
                    "policy": {"effects": "unsupported"},
                    "step_budget": 500_000_000,
                    "call_depth_budget": 128,
                },
            })

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cp = td_p / "comp_calls.json"
            op = td_p / "comp_out.json"
            cp.write_text(json.dumps(comp_calls), encoding="utf-8")
            subprocess.run(
                [str(vm_bin), "batch", "--artifact", str(compiler_art), "--calls", str(cp), "--output", str(op), "--workload-profile", "compiler", "--workers", str(workers)],
                check=True, capture_output=True, text=True,
            )
            comp_out = {r["id"]: r for r in json.loads(op.read_text(encoding="utf-8"))["results"]}

            for idx, t in enumerate(chunk):
                tid = f"exp_{start + idx:03d}_{t['module']}"
                c_res = comp_out[tid]
                mod_name = t["module"]
                repo = t["repository"]
                ep = t["entrypoint"]
                fn_name = ep["function"]
                if c_res["outcome"]["kind"] != "completed":
                    failed_compile += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "COMPILER_VM_FAILURE",
                        "outcome": c_res["outcome"],
                    })
                    continue

                emitted = hosted._decode_vm_batch_value(c_res["record"]["returned"][0])
                if not emitted.get("ok"):
                    failed_compile += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "COMPILER_REFUSAL",
                        "detail": hosted.BATCH._emit_detail_summary(emitted),
                        "compile_steps": int(c_res["record"]["usage"]["steps"]),
                    })
                    continue

                # Seal artifact and execute all cases in a fresh canonical VM!
                try:
                    digests = [(n, hashlib.sha256(b).hexdigest()) for n, _, b in t["sources"]]
                    art = native_vm_artifact.package_native_vm_artifact(
                        emitted,
                        t["sources"][-1][2],
                        allow_multi_module=len(t["sources"]) > 1,
                        closure_source_digests=digests,
                        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
                        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                        emitter_source_sha256=gen_info.get("origin_manifest_sha256") or gen_info["artifact_sha256"],
                        compiler_revision=gen_info.get("origin_compiler_revision") or gen_info["generation"],
                        stage0_revision=stage0_rev,
                    )
                    art_bytes = json.dumps(art, sort_keys=True, separators=(",", ":")).encode("utf-8")
                    art_sha = hashlib.sha256(art_bytes).hexdigest()
                    art_p = td_p / f"{tid}.artifact.json"
                    art_p.write_bytes(art_bytes)

                    vm_calls = [
                        {
                            "id": c["case"],
                            "request": {
                                "schema_version": "0.1",
                                "target": {"module": mod_name, "function": fn_name},
                                "arguments": c["args"],
                                "type_arguments": [],
                                "host_grants": [],
                                "policy": {"effects": "unsupported"},
                                "step_budget": 20_000_000,
                                "call_depth_budget": 128,
                            },
                        }
                        for c in ep["cases"]
                    ]
                    vcp = td_p / f"{tid}.vm_calls.json"
                    vop = td_p / f"{tid}.vm_out.json"
                    vcp.write_text(json.dumps(vm_calls), encoding="utf-8")
                    vproc = subprocess.run(
                        [str(vm_bin), "batch", "--artifact", str(art_p), "--calls", str(vcp), "--output", str(vop)],
                        capture_output=True, text=True,
                    )
                    if vproc.returncode != 0:
                        failed_parity += 1
                        results.append({
                            "repository": repo, "module": mod_name, "function": fn_name,
                            "verdict": "VM_ADMISSION_OR_EXEC_ERROR",
                            "stderr": (vproc.stderr or vproc.stdout)[:300],
                        })
                        continue
                    vm_res_by_id = {r["id"]: r for r in json.loads(vop.read_text(encoding="utf-8"))["results"]}
                    c_pass = 0
                    c_fail_detail = None
                    for c in ep["cases"]:
                        total_cases_attempted += 1
                        ores = c["oracle"]
                        vres = vm_res_by_id[c["case"]]
                        if ores.get("status") == "returned":
                            if vres["outcome"]["kind"] != "completed":
                                c_fail_detail = f"{c['case']}: stage0=returned vm={vres['outcome']}"
                                break
                            s0_norm = _normalize_value_for_parity(ores["returned"][0])
                            vm_norm = _normalize_value_for_parity(vres["record"]["returned"][0])
                            if s0_norm != vm_norm:
                                c_fail_detail = f"{c['case']}: value/type mismatch s0={s0_norm!r} vm={vm_norm!r}"
                                break
                            c_pass += 1
                            total_cases_passed += 1
                        else:
                            # Stage-0 trapped/failed -> VM must ALSO not complete normally!
                            if vres["outcome"]["kind"] == "completed":
                                c_fail_detail = f"{c['case']}: stage0={ores.get('status')} but vm=completed"
                                break
                            c_pass += 1
                            total_cases_passed += 1

                    if c_fail_detail is None and c_pass == len(ep["cases"]) and ep["stage0_returned_cases"] >= 2:
                        passed_count += 1
                        verified_modules_by_repo[repo].append(mod_name)
                        results.append({
                            "repository": repo, "module": mod_name, "function": fn_name,
                            "verdict": "PASS",
                            "cases_passed": c_pass,
                            "cases_total": len(ep["cases"]),
                            "artifact_sha256": art_sha,
                            "compile_steps": int(c_res["record"]["usage"]["steps"]),
                        })
                    else:
                        failed_parity += 1
                        results.append({
                            "repository": repo, "module": mod_name, "function": fn_name,
                            "verdict": "BEHAVIORAL_DISCREPANCY",
                            "detail": c_fail_detail,
                        })
                except Exception as exc:
                    failed_parity += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "PACKAGING_OR_EXEC_EXCEPTION",
                        "detail": str(exc)[:300],
                    })

        print(f"  Batch {start + len(chunk)}/{len(selected_targets)}: passed={passed_count} compile_fail={failed_compile} parity_fail={failed_parity}", flush=True)

    verdict_counts = Counter(r["verdict"] for r in results)
    report = {
        "schema_version": "mncs-compiler.ecosystem-gen6-expansion/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_generation": gen_info["generation"],
        "compiler_artifact_sha256": gen_info["artifact_sha256"],
        "vm_binary": str(vm_bin),
        "vm_binary_sha256": vm_sha,
        "stage0_oracle_revision": stage0_rev,
        "ecosystem_inventory_sha256": inv_doc.get("inventory_sha256"),
        "workers_used": workers,
        "elapsed_seconds": round(time.monotonic() - t0, 3),
        "summary": {
            "candidates_attempted": len(selected_targets),
            "candidates_skipped_before_compile": len(skipped_candidates),
            "targets_passed": passed_count,
            "compiler_refusals_or_failures": failed_compile,
            "parity_or_admission_failures": failed_parity,
            "behavioral_cases_passed": total_cases_passed,
            "behavioral_cases_attempted": total_cases_attempted,
            "newly_verified_repositories_count": len(verified_modules_by_repo),
            "verdict_counts": dict(sorted(verdict_counts.items())),
        },
        "newly_verified_modules_by_repository": {
            k: sorted(set(v)) for k, v in sorted(verified_modules_by_repo.items())
        },
        "results": results,
        "skipped_candidates": skipped_candidates,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run schema-driven Stage-0-verified ecosystem production expansion.")
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--max-targets", type=int, default=160)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    rep = run_ecosystem_expansion(
        generation=args.generation,
        max_targets=args.max_targets,
        workers=args.workers,
        output_path=args.output,
    )
    print(json.dumps(rep["summary"], indent=2))
    print("\n=== NEWLY VERIFIED MODULES BY REPOSITORY ===")
    for repo, mods in rep["newly_verified_modules_by_repository"].items():
        print(f"  {repo:44s} +{len(mods):2d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
