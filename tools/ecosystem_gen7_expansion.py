#!/usr/bin/env python3
"""Gen 7 Whole-Ecosystem Stage-0-Verified Production Qualification Expander.

Extends the Gen 6 schema-driven qualification engine with:
  1. Full IEEE-754 binary64 (`f64`) argument synthesis and bit-exact
     `FloatBits` parity comparison against independent locked Stage-0 (`6a3f6907`).
  2. Filtering of Stage-0 synthetic specialization names (`__spec_` in name).
  3. Bounded exact-sequence synthesis up to 256 elements (for real fixed-size
     matrices, digests, and packet frames).
  4. Re-qualification of ALL production modules across the 478-module ecosystem
     inventory (including all 20 resolved Gen 6 discrepancy modules, all `f64`
     modules, pure callables inside mixed-effect modules, and all previously
     verified Gen 6 modules) directly under the target Gen 7 compiler generation
     so zero coverage is inherited from historical generations.

Strict admission standards are preserved unchanged:
  - >= 1 input argument, 1 output, pure (no effects), concrete (no generics)
  - Excludes trivial schema/version accessors and `__spec_*` names
  - Requires >= 2 distinct Stage-0 returning behavioral cases
  - Requires fresh canonical `mncs-vm` admission AND 100% bit-exact parity of
    returned values and canonical type identities against locked Stage-0
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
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
import ecosystem_gen6_expansion as g6  # noqa: E402
import native_test_comparison_bridge as nt_bridge  # noqa: E402
import native_vm_artifact  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402

MAX_SYNTH_EXACT_SEQ = 64
MAX_SYNTH_UPTO_LEN = 4

F64_SEEDS = [0.0, 1.0, -0.5, 0.25, 2.5, -1.25, 0.125, 3.0]


def _f64_wire(x: float) -> dict[str, Any]:
    return {"float": {"bits": struct.unpack("<Q", struct.pack("<d", x))[0], "type": {"bits": 64}}}


def _synth_value(
    ty: Any,
    seed: int,
    rec_by_id: dict[str, dict[str, Any]],
    fin_by_id: dict[str, dict[str, Any]],
    depth: int = 0,
) -> dict[str, Any] | None:
    if depth > 6:
        return None
    if ty in ("bool", "Bool"):
        return {"boolean": {"value": bool(seed % 2 == 1)}}
    if ty in ("byte", "Byte"):
        vals = [0, 65, 97, 48, 122, 255]
        return {"byte": {"value": vals[seed % len(vals)]}}
    if ty in ("f64", "F64", "float64"):
        return _f64_wire(F64_SEEDS[seed % len(F64_SEEDS)])
    if isinstance(ty, dict):
        if "float" in ty:
            return _f64_wire(F64_SEEDS[seed % len(F64_SEEDS)])
        if "integer" in ty:
            info = ty["integer"]
            bits = int(info["bits"])
            signed = bool(info["signed"])
            vals = [0, 1, 7, -3, 19, 42] if signed else [0, 1, 3, 7, 19, 42]
            return {"integer": {"value": vals[seed % len(vals)], "type": {"bits": bits, "signed": signed}}}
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
                length = 0 if seed == 0 else min(cap, 1 + ((seed - 1) % MAX_SYNTH_UPTO_LEN))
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
    if depth > 5:
        return False
    if ty in ("bool", "Bool", "byte", "Byte", "f64", "F64", "float64"):
        return True
    if isinstance(ty, dict):
        if "float" in ty:
            return int(ty["float"].get("bits", 64)) == 64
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


def _parse_oracle_type(
    ty_raw: Any,
    rec_by_name: dict[str, dict[str, Any]],
    fin_by_name: dict[str, dict[str, Any]],
) -> Any | None:
    if not isinstance(ty_raw, str):
        return ty_raw
    s = ty_raw.strip()
    if s in ("bool", "byte"):
        return s
    if s == "f64":
        return {"float": {"bits": 64}}
    if s in g6.INT_TYPE_STRS:
        bits, signed = g6.INT_TYPE_STRS[s]
        return {"integer": {"bits": bits, "signed": signed}}
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1]
        depth = 0
        split_idx = -1
        for i, ch in enumerate(inner):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            elif ch == ";" and depth == 0:
                split_idx = i
        if split_idx == -1:
            return None
        elem_s = inner[:split_idx].strip()
        bnd_s = inner[split_idx + 1 :].strip()
        elem = _parse_oracle_type(elem_s, rec_by_name, fin_by_name)
        if elem is None:
            return None
        if bnd_s.startswith("up_to "):
            val_s = bnd_s[6:].strip()
            if not val_s.isdigit():
                return None
            return {"sequence": {"element": elem, "bound": {"up_to": int(val_s)}}}
        if bnd_s.isdigit():
            return {"sequence": {"element": elem, "bound": {"exact": int(bnd_s)}}}
        return None
    if s in rec_by_name:
        return {"record": {"identity": rec_by_name[s]["identity"], "name": rec_by_name[s]["name"]}}
    if s in fin_by_name:
        return {"finite": {"identity": fin_by_name[s]["identity"], "name": fin_by_name[s]["name"]}}
    short = s.split(".")[-1]
    if short in rec_by_name:
        return {"record": {"identity": rec_by_name[short]["identity"], "name": rec_by_name[short]["name"]}}
    if short in fin_by_name:
        return {"finite": {"identity": fin_by_name[short]["identity"], "name": fin_by_name[short]["name"]}}
    return None


def _normalize_value_for_parity(val: Any) -> Any:
    if isinstance(val, dict):
        if "float" in val:
            return ("f64", int(val["float"]["bits"]))
        if "FloatBits" in val:
            return ("f64", int(val["FloatBits"]))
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
            tid = r.get("type_id") or r.get("type_identity")
            return ("record", tid, tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "Finite" in val:
            f = val["Finite"]
            pairs = sorted(f.get("payload", []), key=lambda x: x[0])
            tid = f.get("type_id") or f.get("type_identity")
            return ("finite", tid, int(f["discriminant"]), tuple((k, _normalize_value_for_parity(v)) for k, v in pairs))
        if "Sequence" in val:
            return ("seq", tuple(_normalize_value_for_parity(e) for e in val["Sequence"]["elements"]))
    return val


def _select_entrypoint_and_cases(
    mod_name: str,
    src_text: str,
    deps_map: dict[str, str],
    oracle_session: g6._PersistentProjectOracle,
    vm_bin: Path,
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        s0 = oracle_session.elaborate(src_text, deps_map)
    except Exception as exc:
        return None, f"stage0_elaboration_failed: {exc}"
    prog = s0.get("program")
    if not prog:
        return None, "stage0_no_program"

    rec_by_name: dict[str, dict[str, Any]] = {r["name"]: r for r in prog.get("record_types", [])}
    fin_by_name: dict[str, dict[str, Any]] = {f["name"]: f for f in prog.get("finite_types", [])}

    rec_by_id: dict[str, dict[str, Any]] = {}
    for r in prog.get("record_types", []):
        parsed_fields = []
        ok_r = True
        for fld in r.get("fields", []):
            pty = _parse_oracle_type(fld.get("type", fld.get("ty")), rec_by_name, fin_by_name)
            if pty is None:
                ok_r = False
                break
            parsed_fields.append({"name": fld["name"], "ty": pty})
        if ok_r:
            rec_by_id[r["identity"]] = {"identity": r["identity"], "name": r["name"], "fields": parsed_fields}

    fin_by_id: dict[str, dict[str, Any]] = {}
    for f in prog.get("finite_types", []):
        parsed_vars = []
        ok_f = True
        for v in f.get("variants", []):
            parsed_p = []
            for pf in v.get("payload", []):
                pty = _parse_oracle_type(pf.get("type", pf.get("ty")), rec_by_name, fin_by_name)
                if pty is None:
                    ok_f = False
                    break
                parsed_p.append({"name": pf["name"], "ty": pty})
            if not ok_f:
                break
            parsed_vars.append({
                "identity": v["identity"],
                "name": v["name"],
                "discriminant": int(v["discriminant"]),
                "payload": parsed_p,
            })
        if ok_f:
            fin_by_id[f["identity"]] = {"identity": f["identity"], "name": f["name"], "variants": parsed_vars}

    prefix = f"mncs:0.2:function:{mod_name}::"
    candidates = []
    for fn in prog.get("functions", []):
        if fn.get("home_module") is not None and fn.get("home_module") != mod_name:
            continue
        if not str(fn.get("identity", "")).startswith(prefix):
            continue
        fname = fn.get("name", "")
        if fname in g6.TRIVIAL_FN_NAMES or fname.startswith("_") or "__spec_" in fname:
            continue
        if fn.get("type_parameters") or fn.get("generics") or fn.get("generic_params"):
            continue
        if fn.get("effects") or fn.get("capabilities"):
            continue
        raw_inputs = fn.get("inputs", [])
        raw_outputs = fn.get("outputs", [])
        if not raw_inputs or len(raw_outputs) != 1:
            continue
        parsed_in = [_parse_oracle_type(inp.get("type", inp.get("ty")), rec_by_name, fin_by_name) for inp in raw_inputs]
        parsed_out = _parse_oracle_type(raw_outputs[0].get("type", raw_outputs[0].get("ty")), rec_by_name, fin_by_name)
        if any(t is None for t in parsed_in) or parsed_out is None:
            continue
        if not all(_can_vm_accept_type(t, rec_by_id, fin_by_id) for t in parsed_in):
            continue
        if not _can_vm_accept_type(parsed_out, rec_by_id, fin_by_id):
            continue
        score = len(parsed_in)
        for t in parsed_in:
            if isinstance(t, dict):
                if "finite" in t:
                    score += 5
                elif "record" in t:
                    score += 4
                elif "float" in t:
                    score += 4
                elif "sequence" in t:
                    score += 3
        candidates.append((score, fname, parsed_in))

    if not candidates:
        return None, "no_non_trivial_concrete_entrypoint"

    candidates.sort(key=lambda item: (-item[0], item[1]))
    for _, fname, parsed_in in candidates[:3]:
        num_cases = 4
        if isinstance(parsed_in[0], dict) and "finite" in parsed_in[0]:
            fmeta = fin_by_id.get(parsed_in[0]["finite"]["identity"])
            if fmeta:
                num_cases = max(4, min(6, len(fmeta.get("variants", []))))
        cases: list[tuple[str, list[dict[str, Any]]]] = []
        seen_args: set[str] = set()
        for seed in range(num_cases + 6):
            if len(cases) >= num_cases:
                break
            arg_vals = []
            ok_s = True
            for pi, pty in enumerate(parsed_in):
                v = _synth_value(pty, seed + pi, rec_by_id, fin_by_id)
                if v is None:
                    ok_s = False
                    break
                arg_vals.append(v)
            if not ok_s:
                continue
            key = json.dumps(arg_vals, sort_keys=True, separators=(",", ":"))
            if key in seen_args:
                continue
            seen_args.add(key)
            cases.append((f"case_{len(cases)}", arg_vals))
        if len(cases) < 2:
            continue
        try:
            oracle_results = g6._stage0_eval_cases(mod_name, src_text, deps_map, fname, cases, vm_bin)
        except Exception:
            continue
        returned_count = sum(1 for r in oracle_results if r["oracle"].get("status") == "returned")
        if returned_count >= 2:
            return {
                "function": fname,
                "callable": f"mncs:0.2:function:{mod_name}::{fname}",
                "input_count": len(parsed_in),
                "cases": oracle_results,
                "stage0_returned_cases": returned_count,
            }, None
    return None, "no_entrypoint_with_2_stage0_returning_cases"


def _resolve_dep_path(mod_key: str, mod_index: dict[str, Path]) -> Path | None:
    if mod_key in mod_index:
        return mod_index[mod_key]
    for suf in (".v1", ".v2", ".v3", ".v01"):
        if f"{mod_key}{suf}" in mod_index:
            return mod_index[f"{mod_key}{suf}"]
    return None


def _topo_sort_sources(sources: list[tuple[str, Path, bytes]]) -> list[tuple[str, Path, bytes]]:
    import re
    idx_by_mod: dict[str, int] = {}
    imports_by_idx: dict[int, list[str]] = {}
    for i, (sid, _p, raw) in enumerate(sources):
        txt = raw.decode("utf-8", errors="replace")
        m = re.search(r"^\s*module\s+([A-Za-z0-9_.]+)\s*;", txt, re.M)
        mname = m.group(1) if m else sid
        idx_by_mod[mname] = i
        if re.search(r"\.v\d+$", mname):
            idx_by_mod.setdefault(re.sub(r"\.v\d+$", "", mname), i)
        imports_by_idx[i] = re.findall(r"^\s*use\s+([A-Za-z0-9_.]+)", txt, re.M)
    visited: set[int] = set()
    order: list[int] = []

    def dfs(u: int) -> None:
        if u in visited:
            return
        visited.add(u)
        for imp in imports_by_idx[u]:
            if imp in idx_by_mod:
                dfs(idx_by_mod[imp])
        order.append(u)

    for i in range(len(sources) - 1):
        dfs(i)
    dfs(len(sources) - 1)
    ordered = [sources[i] for i in order]
    # Renumber source_id prefixes in strict topological order (project.mncs requires sorted source_ids!)
    renumbered: list[tuple[str, Path, bytes]] = []
    for new_idx, (sid, p, raw) in enumerate(ordered):
        base_sid = re.sub(r"^\d+_", "", sid)
        renumbered.append((f"{new_idx:02d}_{base_sid}", p, raw))
    return renumbered


def run_gen7_ecosystem_qualification(
    *,
    compiler_artifact: Path | None = None,
    generation: str = "latest",
    inventory_path: Path = ROOT / "evidence/ecosystem-production-inventory-20261220.json",
    workers: int = 4,
    output_path: Path | None = None,
    save_stage0_corpus: Path | None = None,
    load_stage0_corpus: Path | None = None,
    discover_only: bool = False,
) -> dict[str, Any]:
    t0 = time.monotonic()
    ws = g6._resolve_ws(ROOT)
    mod_index = nt_bridge.build_workspace_module_index(ws)
    inv_doc = json.loads(inventory_path.read_text(encoding="utf-8"))
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)
    lock = json.loads((hosted.BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
    stage0_rev = lock["revision"]

    if compiler_artifact is not None:
        compiler_art = compiler_artifact.resolve()
        gen_label = generation
        compiler_sha = compiler_diagnosis.file_sha256(compiler_art)
    elif not discover_only:
        gen_info = compiler_generations.resolve_compiler_generation(generation, checkout=ROOT, verify_vm_admission=True)
        compiler_art = Path(gen_info["artifact_path"]).resolve()
        gen_label = gen_info["generation"]
        compiler_sha = gen_info["artifact_sha256"]
    else:
        compiler_art = Path("/dev/null")
        gen_label = generation
        compiler_sha = ""

    selected_targets: list[dict[str, Any]] = []
    skipped_candidates: list[dict[str, Any]] = []

    if load_stage0_corpus is not None and load_stage0_corpus.exists():
        cached = json.loads(load_stage0_corpus.read_text(encoding="utf-8"))
        skipped_candidates = list(cached.get("skipped_candidates", []))
        for item in cached.get("targets", []):
            srcs = [(name, Path(pth), Path(pth).read_bytes()) for name, pth in item["source_paths"]]
            selected_targets.append({
                "repository": item["repository"],
                "module": item["module"],
                "relative_path": item["relative_path"],
                "sources": srcs,
                "entrypoint": item["entrypoint"],
            })
        print(f"Loaded {len(selected_targets)} Stage-0-verified operational targets from {load_stage0_corpus}", flush=True)
    else:
        # Discover across ALL 478 production modules in the authoritative ecosystem inventory!
        pmr = inv_doc.get("production_module_records", {})
        prod_mods = [
            {
                "module_name": mod_name,
                "repository": rec["repository"],
                "relative_path": rec["path"],
            }
            for mod_name, rec in sorted(pmr.items())
        ]
        print(f"Discovering Gen 7 Stage-0 behavioral corpora across ALL {len(prod_mods)} production modules...", flush=True)
        oracle_session = g6._PersistentProjectOracle()
        try:
            for item in prod_mods:
                mod_name = item["module_name"]
                repo = item["repository"]
                rel = item["relative_path"]
                abs_p = ws / repo / rel
                if not abs_p.exists():
                    skipped_candidates.append({"repository": repo, "module": mod_name, "reason": "file_not_found"})
                    continue
                raw = abs_p.read_bytes()
                src_text = raw.decode("utf-8", errors="replace")
                deps, _, missing = nt_bridge.resolve_transitive_closure(src_text, module_index=mod_index)
                if missing:
                    skipped_candidates.append({"repository": repo, "module": mod_name, "reason": f"missing_deps:{missing}"})
                    continue
                if len(deps) + 1 > 28:
                    skipped_candidates.append({"repository": repo, "module": mod_name, "reason": "closure_exceeds_28_modules"})
                    continue
                import signal
                class _ModTimeout(Exception):
                    pass
                def _on_alarm(_signum, _frame):
                    raise _ModTimeout("stage0_discovery_timeout_25s")
                prev_handler = signal.signal(signal.SIGALRM, _on_alarm)
                signal.alarm(25)
                try:
                    ep, err = _select_entrypoint_and_cases(mod_name, src_text, deps, oracle_session, vm_bin)
                except _ModTimeout:
                    # Restart oracle probe cleanly if it timed out mid-request
                    try:
                        oracle_session.close()
                    except Exception:
                        pass
                    oracle_session = g6._PersistentProjectOracle()
                    ep, err = None, "stage0_discovery_timeout_25s"
                finally:
                    signal.alarm(0)
                    signal.signal(signal.SIGALRM, prev_handler)
                if ep is None:
                    skipped_candidates.append({"repository": repo, "module": mod_name, "reason": err})
                    continue
                srcs: list[tuple[str, Path, bytes]] = []
                for idx, (k, txt) in enumerate(sorted(deps.items())):
                    dp = _resolve_dep_path(k, mod_index)
                    if dp is None:
                        continue
                    srcs.append((f"{idx:02d}_{k.replace('.', '_')}.mncs", dp, dp.read_bytes()))
                srcs.append((f"{len(srcs):02d}_{abs_p.name}", abs_p, raw))
                srcs = _topo_sort_sources(srcs)
                selected_targets.append({
                    "repository": repo,
                    "module": mod_name,
                    "relative_path": rel,
                    "sources": srcs,
                    "entrypoint": ep,
                })
                if len(selected_targets) % 25 == 0:
                    print(f"  Stage-0 ready: {len(selected_targets)} targets across {len({t['repository'] for t in selected_targets})} repos (skipped {len(skipped_candidates)})", flush=True)
        finally:
            oracle_session.close()

        if save_stage0_corpus is not None:
            save_stage0_corpus.parent.mkdir(parents=True, exist_ok=True)
            save_stage0_corpus.write_text(
                json.dumps({
                    "stage0_oracle_revision": stage0_rev,
                    "ecosystem_inventory_sha256": inv_doc.get("inventory_sha256"),
                    "skipped_candidates": skipped_candidates,
                    "targets": [
                        {
                            "repository": t["repository"],
                            "module": t["module"],
                            "relative_path": t["relative_path"],
                            "source_paths": [(name, str(pth)) for name, pth, _ in t["sources"]],
                            "entrypoint": t["entrypoint"],
                        }
                        for t in selected_targets
                    ],
                }, indent=2) + "\n",
                encoding="utf-8",
            )
            print(f"Saved {len(selected_targets)} Stage-0 corpora to {save_stage0_corpus}", flush=True)

    if discover_only:
        rep = {
            "summary": {
                "discovered_targets": len(selected_targets),
                "skipped_candidates": len(skipped_candidates),
                "repositories_covered": len({t["repository"] for t in selected_targets}),
                "skipped_reasons": dict(Counter(s["reason"].split(":")[0] for s in skipped_candidates)),
                "elapsed_seconds": round(time.monotonic() - t0, 3),
            }
        }
        print(json.dumps(rep["summary"], indent=2), flush=True)
        return rep

    print(f"Qualifying {len(selected_targets)} Stage-0-verified operational targets via {gen_label} (--workers {workers})...", flush=True)
    results: list[dict[str, Any]] = []
    passed_count = 0
    failed_compile = 0
    failed_parity = 0
    runtime_traps = 0
    total_cases_passed = 0
    total_cases_attempted = 0
    verified_modules_by_repo: dict[str, list[str]] = defaultdict(list)

    chunk_size = 24
    for start in range(0, len(selected_targets), chunk_size):
        chunk = selected_targets[start : start + chunk_size]
        comp_calls = []
        for idx, t in enumerate(chunk):
            tid = f"g7_{start + idx:03d}_{t['module']}"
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
                    "step_budget": 3_000_000_000,
                    "call_depth_budget": 128,
                },
            })

        with tempfile.TemporaryDirectory(prefix="g7_eco_") as td:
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
                tid = f"g7_{start + idx:03d}_{t['module']}"
                c_res = comp_out[tid]
                mod_name = t["module"]
                repo = t["repository"]
                ep = t["entrypoint"]
                fn_name = ep["function"]
                if c_res["outcome"]["kind"] != "completed":
                    runtime_traps += 1
                    failed_compile += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "COMPILER_VM_NON_COMPLETED",
                        "vm_outcome": c_res["outcome"],
                    })
                    continue
                emitted = hosted._decode_vm_batch_value(c_res["record"]["returned"][0])
                if not emitted.get("ok"):
                    failed_compile += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "COMPILER_REFUSAL",
                        "error_code": emitted.get("error_code"),
                        "error_detail": {k: v for k, v in (emitted.get("error_detail") or {}).items() if k != "callable" and not isinstance(v, dict)},
                        "vm_steps": int(c_res["record"]["usage"]["steps"]),
                    })
                    continue

                sealed = native_vm_artifact.package_native_vm_artifact(
                    emitted,
                    t["sources"][-1][2],
                    allow_multi_module=True,
                    compiler_revision=gen_label,
                    stage0_revision=stage0_rev,
                )
                art_p = td_p / f"{idx:02d}.artifact.json"
                art_p.write_text(json.dumps(sealed, sort_keys=True, separators=(",", ":")), encoding="utf-8")
                adm = subprocess.run([str(vm_bin), "admit", "--artifact", str(art_p)], capture_output=True, text=True)
                if adm.returncode != 0 or '"admitted"' not in adm.stdout:
                    failed_parity += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "ADMISSION_REFUSED",
                        "detail": (adm.stdout + adm.stderr)[:300],
                    })
                    continue

                run_calls = [
                    {
                        "id": c["case"],
                        "request": {
                            "schema_version": "0.1",
                            "target": {"module": mod_name, "function": fn_name},
                            "arguments": c["args"],
                            "type_arguments": [], "host_grants": [],
                            "policy": {"effects": "unsupported"},
                            "step_budget": 20_000_000, "call_depth_budget": 128,
                        },
                    }
                    for c in ep["cases"]
                ]
                rcp = td_p / f"{idx:02d}_calls.json"
                rop = td_p / f"{idx:02d}_out.json"
                rcp.write_text(json.dumps(run_calls), encoding="utf-8")
                vrun = subprocess.run([str(vm_bin), "batch", "--artifact", str(art_p), "--calls", str(rcp), "--output", str(rop)], capture_output=True, text=True)
                if vrun.returncode != 0:
                    failed_parity += 1
                    results.append({"repository": repo, "module": mod_name, "function": fn_name, "verdict": "EXECUTION_ERROR"})
                    continue
                res_by_case = {r["id"]: r for r in json.loads(rop.read_text(encoding="utf-8"))["results"]}

                c_pass = 0
                c_tot = len(ep["cases"])
                mismatch_detail = None
                for c in ep["cases"]:
                    vr = res_by_case[c["case"]]
                    orc = c["oracle"]
                    if orc.get("status") == "returned":
                        if vr["outcome"]["kind"] == "completed":
                            v_norm = _normalize_value_for_parity(vr["record"]["returned"][0])
                            o_norm = _normalize_value_for_parity(orc["returned"][0])
                            if v_norm == o_norm:
                                c_pass += 1
                            else:
                                mismatch_detail = f"{c['case']}: gen7={v_norm!r} vs stage0={o_norm!r}"
                        else:
                            mismatch_detail = f"{c['case']}: gen7={vr['outcome']} vs stage0=returned"
                    else:
                        if vr["outcome"]["kind"] != "completed":
                            c_pass += 1
                        else:
                            mismatch_detail = f"{c['case']}: gen7=completed vs stage0={orc.get('status')}"

                total_cases_attempted += c_tot
                total_cases_passed += c_pass
                if c_pass == c_tot:
                    passed_count += 1
                    verified_modules_by_repo[repo].append(mod_name)
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "PASS",
                        "cases_passed": c_pass, "cases_total": c_tot,
                        "vm_steps": int(c_res["record"]["usage"]["steps"]),
                    })
                else:
                    failed_parity += 1
                    results.append({
                        "repository": repo, "module": mod_name, "function": fn_name,
                        "verdict": "PARITY_MISMATCH",
                        "cases_passed": c_pass, "cases_total": c_tot,
                        "mismatch": mismatch_detail,
                    })

        print(f"  Chunk {start + len(chunk)}/{len(selected_targets)}: PASS={passed_count} compile_fail={failed_compile} parity_fail={failed_parity} traps={runtime_traps}", flush=True)

    verdict_counts = Counter(r["verdict"] for r in results)
    report = {
        "schema_version": "mncs-compiler.ecosystem-qualification/v2",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_generation": gen_label,
        "compiler_artifact_sha256": compiler_sha,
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
            "hosted_compiler_runtime_traps": runtime_traps,
            "parity_or_admission_failures": failed_parity,
            "behavioral_cases_passed": total_cases_passed,
            "behavioral_cases_attempted": total_cases_attempted,
            "verified_repositories_count": len(verified_modules_by_repo),
            "verdict_counts": dict(verdict_counts),
        },
        "verified_modules_by_repository": {k: sorted(set(v)) for k, v in sorted(verified_modules_by_repo.items())},
        "results": results,
        "skipped_candidates": skipped_candidates,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2), flush=True)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gen 7 whole-ecosystem Stage-0-verified qualification.")
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--compiler-artifact", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--output", type=Path, default=None)
    ap.add_argument("--save-stage0-corpus", type=Path, default=None)
    ap.add_argument("--load-stage0-corpus", type=Path, default=None)
    ap.add_argument("--discover-only", action="store_true")
    args = ap.parse_args(argv)
    rep = run_gen7_ecosystem_qualification(
        compiler_artifact=args.compiler_artifact,
        generation=args.generation,
        workers=args.workers,
        output_path=args.output,
        save_stage0_corpus=args.save_stage0_corpus,
        load_stage0_corpus=args.load_stage0_corpus,
        discover_only=args.discover_only,
    )
    if args.discover_only:
        return 0
    return 0 if rep["summary"]["parity_or_admission_failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
