#!/usr/bin/env python3
"""Demand-driven, incrementally cached self-hosted compiler comparison for
Environment native application builds.

Host responsibilities are strictly bounded to:
- Verified compiler generation resolution (tools/compiler_generations.py)
- Dependency-ordered source snapshot transport
- Canonical mncs-vm invocation and resource-envelope enforcement
- Artifact packaging, fresh canonical VM admission, and differential comparison
- Incremental receipt caching and provenance-bound evidence delivery

Compiler semantics remain wholly inside the self-hosted MNCS compiler artifact.
Comparison failures never corrupt or replace the authoritative Stage-0 result.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402

COMPARISON_SCHEMA = "mncs.compiler.self-hosted-build-comparison/1"
COMPARISON_CACHE_SCHEMA = "mncs.compiler.self-hosted-comparison-cache/1"
COMPARISON_CACHE_REL = Path(".mncs/cache/self-hosted-comparison-cache.json")

_MODULE_RE = re.compile(r"^\s*module\s+([A-Za-z0-9_.]+)\s*;", re.MULTILINE)
_USE_RE = re.compile(r"^\s*use\s+([A-Za-z0-9_.]+)(?:\s+as\s+[A-Za-z0-9_]+)?\s*;", re.MULTILINE)


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _canonical_sha256(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _extract_module_name(src: str) -> str | None:
    m = _MODULE_RE.search(src)
    return m.group(1) if m else None


def _extract_uses(src: str) -> list[str]:
    return _USE_RE.findall(src)


def order_request_sources(
    request: dict[str, Any],
) -> tuple[list[tuple[str, Path, bytes]], int, list[str]]:
    """Order caller-supplied modules + root_source topologically by `use` edges.

    Returns (sources, target_index, missing_imports).
    """
    root_src = str(request.get("root_source") or "")
    root_id = str(request.get("root_source_id") or "root.mncs")
    raw_modules = request.get("modules") or {}
    if not isinstance(raw_modules, dict):
        raw_modules = {}

    root_mod = _extract_module_name(root_src) or "__root__"
    by_mod: dict[str, tuple[str, str]] = {}
    for mod_name, src_text in raw_modules.items():
        if isinstance(mod_name, str) and isinstance(src_text, str):
            by_mod[mod_name] = (f"{mod_name.replace('.', '_')}.mncs", src_text)

    ordered_mods: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()
    missing_imports: list[str] = []

    def visit(mod_name: str, src_text: str) -> None:
        if mod_name in visited or mod_name in visiting:
            return
        visiting.add(mod_name)
        for dep in _extract_uses(src_text):
            if dep == root_mod:
                continue
            if dep in by_mod:
                visit(dep, by_mod[dep][1])
            elif dep not in missing_imports:
                missing_imports.append(dep)
        visiting.discard(mod_name)
        visited.add(mod_name)
        if mod_name != root_mod:
            ordered_mods.append(mod_name)

    # First visit root's transitive closure, then any remaining supplied modules deterministically
    visit(root_mod, root_src)
    for mod_name in sorted(by_mod):
        visit(mod_name, by_mod[mod_name][1])

    sources: list[tuple[str, Path, bytes]] = []
    for idx, mod_name in enumerate(ordered_mods):
        fname, src_text = by_mod[mod_name]
        sid = f"{idx:02d}_{fname}"
        sources.append((sid, Path(sid), src_text.encode("utf-8")))
    target_idx = len(sources)
    root_sid = f"{target_idx:02d}_{Path(root_id).name}"
    sources.append((root_sid, Path(root_sid), root_src.encode("utf-8")))
    return sources, target_idx, missing_imports


def extract_target_callable(request: dict[str, Any]) -> tuple[str | None, str | None, str | None, str | None]:
    """Extract (module, function, canonical_callable_id, unsupported_reason)."""
    entry = request.get("entry")
    roots = request.get("callable_roots")
    mod = None
    fn = None
    if isinstance(entry, dict) and entry.get("module") and entry.get("function"):
        mod = str(entry["module"])
        fn = str(entry["function"])
    elif isinstance(roots, list) and len(roots) == 1 and isinstance(roots[0], dict):
        if roots[0].get("module") and roots[0].get("function"):
            mod = str(roots[0]["module"])
            fn = str(roots[0]["function"])
    elif isinstance(roots, list) and len(roots) > 1:
        return None, None, None, "multi_root_callable_scope_not_supported_by_single_callable_comparator"
    else:
        return None, None, None, "missing_concrete_entry_target"

    if request.get("capabilities"):
        return mod, fn, f"mncs:0.2:function:{mod}::{fn}", "capabilities_not_supported_by_pure_vm_emitter"
    if request.get("effect_assumptions"):
        return mod, fn, f"mncs:0.2:function:{mod}::{fn}", "effect_assumptions_not_supported_by_pure_vm_emitter"

    return mod, fn, f"mncs:0.2:function:{mod}::{fn}", None


def _load_cache(cache_path: Path) -> dict[str, Any]:
    if not cache_path.is_file():
        return {"schema_version": COMPARISON_CACHE_SCHEMA, "entries": {}}
    try:
        doc = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("entries"), dict):
            return doc
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema_version": COMPARISON_CACHE_SCHEMA, "entries": {}}


def _save_cache(cache_path: Path, doc: dict[str, Any]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    # Keep bounded history (most recent 64 entries)
    entries = doc.get("entries", {})
    if len(entries) > 64:
        ordered = sorted(
            entries.items(),
            key=lambda kv: str((kv[1] or {}).get("observed_at") or ""),
            reverse=True,
        )[:64]
        doc["entries"] = dict(ordered)
    doc["updated_at"] = _utcnow()
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(cache_path)


def summarize_comparison_cache(checkout: Path = ROOT, cache_path: Path | None = None) -> dict[str, Any]:
    """Read-only O(1ms) summary of retained self-hosted comparison evidence."""
    path = cache_path or (checkout / COMPARISON_CACHE_REL)
    if not path.is_file():
        return {
            "present": False,
            "cache_path": str(COMPARISON_CACHE_REL),
            "total_comparisons": 0,
            "matched": 0,
            "matched_negative": 0,
            "discrepancies": 0,
            "unsupported": 0,
            "resource_exhausted": 0,
            "provider_failures": 0,
            "covered_callables": [],
            "discrepancy_callables": [],
            "latest_generation": None,
            "updated_at": None,
        }
    doc = _load_cache(path)
    entries = doc.get("entries", {})
    counts = {
        "matched": 0,
        "matched_negative": 0,
        "semantic_disagreement": 0,
        "unsupported_capability": 0,
        "resource_exhaustion": 0,
        "provider_failure": 0,
        "unavailable_evidence": 0,
    }
    covered: set[str] = set()
    discrepancies: set[str] = set()
    latest_gen = None
    latest_ts = ""
    for item in entries.values():
        if not isinstance(item, dict):
            continue
        st = str(item.get("status") or "")
        if st in counts:
            counts[st] += 1
        tc = item.get("target_callable")
        if isinstance(tc, str) and tc:
            if st in ("matched", "matched_negative"):
                covered.add(tc)
            elif st == "semantic_disagreement":
                discrepancies.add(tc)
        ts = str(item.get("observed_at") or "")
        if ts >= latest_ts:
            latest_ts = ts
            gen_info = item.get("compiler_generation_info")
            if isinstance(gen_info, dict):
                latest_gen = gen_info.get("generation")
    return {
        "present": True,
        "cache_path": str(COMPARISON_CACHE_REL),
        "total_comparisons": len(entries),
        "matched": counts["matched"],
        "matched_negative": counts["matched_negative"],
        "discrepancies": counts["semantic_disagreement"],
        "unsupported": counts["unsupported_capability"],
        "resource_exhausted": counts["resource_exhaustion"],
        "provider_failures": counts["provider_failure"] + counts["unavailable_evidence"],
        "covered_callables": sorted(covered),
        "discrepancy_callables": sorted(discrepancies),
        "latest_generation": latest_gen,
        "updated_at": doc.get("updated_at"),
    }


def _extract_artifact_metadata(art_doc: dict[str, Any]) -> dict[str, Any]:
    """Extract declaring modules, callable identities, and canonical type identities."""
    import test_native_source_ascii_loop_vm_emit as source_ascii_emit

    dag = source_ascii_emit._extract_dag_module(art_doc)
    fn_param_counts: dict[str, int] = {}
    declaring_modules = set()
    for f in dag.get("functions", []):
        if isinstance(f, dict):
            inputs = f.get("inputs")
            pcount = len(inputs) if isinstance(inputs, list) else None
            for fid in (f.get("identity"), f.get("semantic_identity")):
                if isinstance(fid, str) and fid:
                    if pcount is not None:
                        fn_param_counts[fid] = pcount
                    if "::" in fid:
                        mod_part = fid.split("::", 1)[0].split(":")[-1]
                        if mod_part:
                            declaring_modules.add(mod_part)
                            fn_short = fid.split("::", 1)[1]
                            if pcount is not None:
                                fn_param_counts[f"{mod_part}::{fn_short}"] = pcount

    callables = {}
    for c in art_doc.get("callables", []):
        if isinstance(c, dict):
            mod = c.get("module")
            fn = c.get("name") or c.get("function")
            if mod:
                declaring_modules.add(mod)
            if mod and fn:
                pcount = fn_param_counts.get(str(c.get("function") or ""))
                if pcount is None:
                    pcount = fn_param_counts.get(str(c.get("semantic") or ""))
                if pcount is None:
                    pcount = fn_param_counts.get(f"{mod}::{fn}")
                callables[f"{mod}::{fn}"] = {
                    "module": mod,
                    "function": fn,
                    "parameter_count": pcount,
                }
    record_types = {
        rt["name"]: (rt.get("identity") or rt.get("type_identity"))
        for rt in dag.get("record_types", [])
        if isinstance(rt, dict) and rt.get("name")
    }
    finite_types = {
        ft["name"]: {
            "identity": ft.get("identity") or ft.get("type_identity"),
            "variants": {
                int(v["discriminant"]): (v.get("identity") or v.get("variant_identity"))
                for v in ft.get("variants", [])
                if isinstance(v, dict) and "discriminant" in v
            },
        }
        for ft in dag.get("finite_types", [])
        if isinstance(ft, dict) and ft.get("name")
    }
    return {
        "declaring_modules": sorted(declaring_modules),
        "callables": callables,
        "record_types": record_types,
        "finite_types": finite_types,
    }


def _extract_authoritative_vm_artifact(authoritative_response: dict[str, Any]) -> dict[str, Any] | None:
    art = authoritative_response.get("artifact")
    if isinstance(art, dict):
        inner = art.get("value") or art.get("vm_artifact") or art.get("document") or art.get("payload")
        if isinstance(inner, dict) and ("code" in inner or "callables" in inner):
            return inner
        if "code" in art or "callables" in art:
            return art
    return None


def _compare_behavioral_calls(
    *,
    module_name: str,
    function_name: str,
    auth_artifact_doc: dict[str, Any],
    self_artifact_path: Path,
    verification_calls: list[list[dict[str, Any]]],
) -> dict[str, Any]:
    """Execute identical wire calls against both artifacts in fresh canonical VMs."""
    import cli_production_parity as cli_prod
    import test_vm_hosted_vm_emit as hosted

    with tempfile.TemporaryDirectory(prefix="mncs_sh_auth_") as td:
        auth_path = Path(td) / "authoritative.artifact.json"
        auth_path.write_bytes(
            json.dumps(auth_artifact_doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        vm_auth = hosted.VmSessionWithBudget(auth_path)
        vm_self = hosted.VmSessionWithBudget(self_artifact_path)
        cases = []
        all_matched = True
        try:
            for idx, args in enumerate(verification_calls):
                r_auth = vm_auth.call_with_budget(module_name, function_name, args, step_budget=2_000_000)
                r_self = vm_self.call_with_budget(module_name, function_name, args, step_budget=2_000_000)
                ok_kind = r_auth["outcome"]["kind"] == r_self["outcome"]["kind"]
                auth_sig = None
                self_sig = None
                if ok_kind and r_auth["outcome"]["kind"] == "completed":
                    auth_sig = cli_prod._deep_wire_signature(r_auth["execution"]["returned"][0])
                    self_sig = cli_prod._deep_wire_signature(r_self["execution"]["returned"][0])
                    matched = auth_sig == self_sig
                else:
                    matched = ok_kind
                if not matched:
                    all_matched = False
                cases.append({
                    "case_index": idx,
                    "authoritative_outcome": r_auth["outcome"]["kind"],
                    "self_hosted_outcome": r_self["outcome"]["kind"],
                    "matched": matched,
                    "mismatch": None if matched else {"authoritative": auth_sig, "self_hosted": self_sig},
                })
        finally:
            vm_auth.close()
            vm_self.close()
    return {
        "executed": True,
        "cases_passed": sum(1 for c in cases if c["matched"]),
        "total_cases": len(cases),
        "all_cases_passed": all_matched and len(cases) > 0,
        "cases": cases,
    }


def compare_application_build(
    *,
    request: dict[str, Any],
    authoritative_response: dict[str, Any],
    generation: str = "latest",
    checkout: Path = ROOT,
    cache_path: Path | None = None,
    verification_calls: list[list[dict[str, Any]]] | None = None,
    step_budget: int = 2_000_000_000,
    compiler_artifact_override: Path | None = None,
    development_candidate: bool = False,
) -> dict[str, Any]:
    """Compare an Environment application build against verified Generation 3.

    Never raises for comparison failures; returns a structured receipt whose
    status cleanly distinguishes:
      - matched
      - matched_negative
      - semantic_disagreement
      - unsupported_capability
      - resource_exhaustion
      - provider_failure
      - unavailable_evidence
    """
    t0 = time.monotonic()
    checkout = checkout.resolve()
    target_cache = cache_path or (checkout / COMPARISON_CACHE_REL)

    # 1. Resolve and strictly verify compiler generation
    try:
        gen_info = compiler_generations.resolve_compiler_generation(
            generation=generation,
            checkout=checkout,
            compiler_artifact_path=compiler_artifact_override,
            development_candidate=development_candidate,
            verify_vm_admission=True,
        )
    except compiler_generations.GenerationVerificationError as exc:
        return {
            "schema_version": COMPARISON_SCHEMA,
            "observed_at": _utcnow(),
            "status": "unavailable_evidence",
            "verdict": "UNAVAILABLE",
            "reused": False,
            "reason": str(exc),
            "compiler_generation_requested": generation,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        }
    except Exception as exc:
        return {
            "schema_version": COMPARISON_SCHEMA,
            "observed_at": _utcnow(),
            "status": "provider_failure",
            "verdict": "ERROR",
            "reused": False,
            "reason": f"generation resolution failed: {exc}",
            "compiler_generation_requested": generation,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        }

    # 2. Extract target & ordered source closure
    mod_name, fn_name, target_callable, unsupported_reason = extract_target_callable(request)
    sources, target_idx, missing_imports = order_request_sources(request)
    source_digests = [
        {"source_id": sid, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "pages_1024": max(1, (len(raw) + 1023) // 1024)}
        for sid, _, raw in sources
    ]
    total_pages = sum(s["pages_1024"] for s in source_digests)
    max_mod_pages = max((s["pages_1024"] for s in source_digests), default=0)

    if unsupported_reason is None:
        if total_pages > 4096:
            unsupported_reason = f"closure_pages_{total_pages}_exceeds_4096"
        elif max_mod_pages > 1024:
            unsupported_reason = f"module_pages_{max_mod_pages}_exceeds_1024"

    import test_native_decl_vm_emit as decl_vm
    import test_vm_hosted_vm_emit as hosted
    import native_vm_artifact
    import run_stage2_family_conformance as conf

    BATCH = decl_vm.batch
    SEM = hosted.SEM
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    auth_status = str(authoritative_response.get("status") or "unknown")
    auth_art_doc = _extract_authoritative_vm_artifact(authoritative_response)
    auth_art_id = (
        authoritative_response.get("artifact", {}).get("identity")
        if isinstance(authoritative_response.get("artifact"), dict) else None
    )
    auth_diag_sha = _canonical_sha256(authoritative_response.get("diagnostics") or [])

    cache_key_inputs = {
        "schema_version": COMPARISON_SCHEMA,
        "compiler_generation": gen_info["generation"],
        "compiler_artifact_sha256": gen_info["artifact_sha256"],
        "compiler_artifact_id": gen_info["artifact_id"],
        "canonical_vm_sha256": vm_sha256,
        "target_callable": target_callable,
        "unsupported_reason": unsupported_reason,
        "source_closure_digests": [(s["source_id"], s["sha256"]) for s in source_digests],
        "missing_imports": missing_imports,
        "authoritative_status": auth_status,
        "authoritative_artifact_identity": auth_art_id,
        "authoritative_diagnostics_sha256": auth_diag_sha,
        "verification_calls_sha256": _canonical_sha256(verification_calls or []),
    }
    cache_key = _canonical_sha256(cache_key_inputs)

    # 3. Check incremental comparison cache
    cache_doc = _load_cache(target_cache)
    cached_entry = cache_doc["entries"].get(cache_key)
    if isinstance(cached_entry, dict) and cached_entry.get("cache_key") == cache_key:
        reused = dict(cached_entry)
        reused["reused"] = True
        reused["vm_invocations"] = 0
        reused["elapsed_seconds"] = round(time.monotonic() - t0, 4)
        return reused

    base_receipt: dict[str, Any] = {
        "schema_version": COMPARISON_SCHEMA,
        "observed_at": _utcnow(),
        "cache_key": cache_key,
        "cache_inputs": cache_key_inputs,
        "reused": False,
        "target_callable": target_callable,
        "compiler_generation_info": {
            "generation": gen_info["generation"],
            "generation_kind": gen_info["generation_kind"],
            "artifact_sha256": gen_info["artifact_sha256"],
            "artifact_id": gen_info["artifact_id"],
            "provenance_verified": gen_info["provenance_verified"],
            "origin_manifest_sha256": gen_info["origin_manifest_sha256"],
            "fixed_point_receipt": gen_info["fixed_point_receipt"],
        },
        "canonical_vm_sha256": vm_sha256,
        "authoritative_summary": {
            "status": auth_status,
            "artifact_identity": auth_art_id,
            "diagnostics_count": len(authoritative_response.get("diagnostics") or []),
        },
        "source_closure": {
            "module_count": len(source_digests),
            "total_pages_1024": total_pages,
            "missing_imports": missing_imports,
            "sources": source_digests,
        },
    }

    if unsupported_reason is not None:
        base_receipt.update({
            "status": "unsupported_capability",
            "verdict": "UNSUPPORTED",
            "reason": unsupported_reason,
            "vm_invocations": 0,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        cache_doc["entries"][cache_key] = base_receipt
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # 4. Execute verified Generation 3 compiler in canonical mncs-vm
    assert target_callable is not None and mod_name is not None and fn_name is not None
    compiler_path = Path(gen_info["artifact_path"])
    vm_invocations = 0
    try:
        args = hosted._build_project_args(sources, target_idx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        vm = hosted.VmSessionWithBudget(compiler_path)
        vm_invocations += 1
        try:
            vm_res = vm.call_with_budget(
                hosted.VM_EMIT_4096_CALLER_MODULE,
                hosted.VM_EMIT_4096_CALLER_FN,
                args,
                step_budget=step_budget,
            )
        finally:
            vm.close()
    except Exception as exc:
        base_receipt.update({
            "status": "provider_failure",
            "verdict": "ERROR",
            "reason": f"self-hosted compiler VM execution crashed: {exc}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        return base_receipt

    vm_outcome = vm_res["outcome"]["kind"]
    usage = vm_res.get("record", {}).get("usage", {})
    base_receipt["self_hosted_compile"] = {
        "vm_outcome": vm_outcome,
        "steps": usage.get("steps"),
        "max_memory_cells": usage.get("max_memory_cells"),
    }

    if vm_outcome == "budget_exhausted":
        base_receipt.update({
            "status": "resource_exhaustion",
            "verdict": "RESOURCE_EXHAUSTED",
            "reason": f"self-hosted compiler exhausted {vm_res['outcome'].get('dimension', 'budget')}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        cache_doc["entries"][cache_key] = base_receipt
        _save_cache(target_cache, cache_doc)
        return base_receipt

    if vm_outcome != "completed":
        base_receipt.update({
            "status": "provider_failure",
            "verdict": "ERROR",
            "reason": f"unexpected self-hosted compiler VM outcome: {vm_res['outcome']}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        return base_receipt

    emitted = SEM.decode(vm_res["execution"]["returned"][0])
    emitted_ok = bool(emitted.get("ok"))
    base_receipt["self_hosted_compile"]["emitted_ok"] = emitted_ok

    # 5. Compare authoritative vs self-hosted outcomes
    if auth_status != "verified":
        if not emitted_ok:
            emit_detail = BATCH._emit_detail_summary(emitted)
            proj_diag = conf._compiler_project_diagnostic(compiler_path, sources, target_idx)
            vm_invocations += 1
            base_receipt["self_hosted_compile"]["emitted_detail"] = emit_detail
            base_receipt["self_hosted_compile"]["project_diagnostic"] = proj_diag
            base_receipt.update({
                "status": "matched_negative",
                "verdict": "PASS",
                "reason": "both authoritative Stage-0 and verified self-hosted compiler refused invalid input",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        else:
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "reason": f"authoritative Stage-0 returned {auth_status!r} but self-hosted compiler emitted ok=True",
                "discrepancy_details": {
                    "kind": "self_hosted_accepted_invalid_input",
                    "authoritative_status": auth_status,
                },
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        cache_doc["entries"][cache_key] = base_receipt
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # Authoritative is "verified"
    if not emitted_ok:
        emit_detail = BATCH._emit_detail_summary(emitted)
        proj_diag = conf._compiler_project_diagnostic(compiler_path, sources, target_idx)
        vm_invocations += 1
        refusal = conf.build_refusal_diagnosis(
            compiler_info=gen_info,
            target_callable=target_callable,
            vm_outcome=vm_outcome,
            usage=usage,
            emit_detail=emit_detail,
            proj_diag=proj_diag,
        )
        base_receipt["self_hosted_compile"]["emitted_detail"] = emit_detail
        base_receipt["self_hosted_compile"]["refusal_diagnosis"] = refusal
        base_receipt.update({
            "status": "semantic_disagreement",
            "verdict": "DISCREPANCY",
            "reason": "self-hosted compiler refused input verified by authoritative Stage-0",
            "discrepancy_details": {
                "kind": "self_hosted_refused_valid_input",
                "refusal_diagnosis": refusal,
            },
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        cache_doc["entries"][cache_key] = base_receipt
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # Both verified / emitted ok: seal, admit in fresh VM, compare types/modules/behavior
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
    digests = [(s["source_id"], s["sha256"]) for s in source_digests]
    self_art = native_vm_artifact.package_native_vm_artifact(
        emitted,
        sources[target_idx][2],
        allow_multi_module=len(sources) > 1,
        closure_source_digests=digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=gen_info["emitter_source_sha256"],
        compiler_revision=gen_info["origin_compiler_revision"] or "unknown",
        stage0_revision=lock["revision"],
    )
    self_art_bytes = json.dumps(self_art, sort_keys=True, separators=(",", ":")).encode("utf-8")
    self_art_sha = hashlib.sha256(self_art_bytes).hexdigest()

    with tempfile.TemporaryDirectory(prefix="mncs_sh_gen_") as td:
        self_art_path = Path(td) / "self_hosted.artifact.json"
        self_art_path.write_bytes(self_art_bytes)
        admit = BATCH._admit_artifact(self_art_path)
        vm_invocations += 1
        admitted = bool(admit.get("ok"))
        base_receipt["self_hosted_artifact"] = {
            "artifact_id": self_art["artifact_id"],
            "artifact_sha256": self_art_sha,
            "artifact_bytes": len(self_art_bytes),
            "admitted": admitted,
            "declaring_modules": sorted({c["module"] for c in self_art.get("callables", [])}),
        }
        if not admitted:
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "reason": "self-hosted generated artifact failed fresh canonical VM admission",
                "discrepancy_details": {"kind": "self_hosted_admission_refused", "admit": admit},
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
            cache_doc["entries"][cache_key] = base_receipt
            _save_cache(target_cache, cache_doc)
            return base_receipt

        # Compare structural identities (declaring modules & canonical type identities)
        discrepancies: list[dict[str, Any]] = []
        self_meta = _extract_artifact_metadata(self_art)
        auth_meta = _extract_artifact_metadata(auth_art_doc) if auth_art_doc is not None else None
        if auth_meta is not None:
            for rname, r_tid in self_meta["record_types"].items():
                if rname in auth_meta["record_types"] and auth_meta["record_types"][rname] != r_tid:
                    discrepancies.append({
                        "kind": "record_type_identity_mismatch",
                        "name": rname,
                        "self_hosted": r_tid,
                        "authoritative": auth_meta["record_types"][rname],
                    })
            for fname, f_info in self_meta["finite_types"].items():
                if fname in auth_meta["finite_types"]:
                    a_info = auth_meta["finite_types"][fname]
                    if a_info["identity"] != f_info["identity"] or a_info["variants"] != f_info["variants"]:
                        discrepancies.append({
                            "kind": "finite_type_identity_mismatch",
                            "name": fname,
                            "self_hosted": f_info,
                            "authoritative": a_info,
                        })
            entry_key = f"{mod_name}::{fn_name}"
            if entry_key not in self_meta["callables"]:
                discrepancies.append({
                    "kind": "missing_entry_callable",
                    "callable": entry_key,
                })
            for mod in self_meta["declaring_modules"]:
                if auth_meta["declaring_modules"] and mod not in auth_meta["declaring_modules"]:
                    discrepancies.append({
                        "kind": "unexpected_declaring_module",
                        "module": mod,
                        "authoritative_modules": auth_meta["declaring_modules"],
                    })

        # Behavioral execution comparison (auto-execute 0-arg entry or caller-supplied verification_calls)
        calls_to_run = list(verification_calls or [])
        if not calls_to_run and auth_art_doc is not None:
            entry_key = f"{mod_name}::{fn_name}"
            if self_meta["callables"].get(entry_key, {}).get("parameter_count") == 0:
                calls_to_run = [[]]
        behavioral = None
        if calls_to_run and auth_art_doc is not None:
            behavioral = _compare_behavioral_calls(
                module_name=mod_name,
                function_name=fn_name,
                auth_artifact_doc=auth_art_doc,
                self_artifact_path=self_art_path,
                verification_calls=calls_to_run,
            )
            vm_invocations += 2
            if not behavioral["all_cases_passed"]:
                discrepancies.append({
                    "kind": "behavioral_return_mismatch",
                    "behavioral": behavioral,
                })

        base_receipt["structural_comparison"] = {
            "self_hosted_declaring_modules": self_meta["declaring_modules"],
            "authoritative_declaring_modules": auth_meta["declaring_modules"] if auth_meta else None,
            "self_hosted_record_type_count": len(self_meta["record_types"]),
            "self_hosted_finite_type_count": len(self_meta["finite_types"]),
            "canonical_identities_matched": len(discrepancies) == 0,
        }
        base_receipt["behavioral_comparison"] = behavioral

        if discrepancies:
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "reason": f"{len(discrepancies)} structural or behavioral discrepancies detected",
                "discrepancy_details": discrepancies,
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        else:
            base_receipt.update({
                "status": "matched",
                "verdict": "PASS",
                "reason": "verified self-hosted compiler matched authoritative Stage-0 artifact",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })

    cache_doc["entries"][cache_key] = base_receipt
    _save_cache(target_cache, cache_doc)
    return base_receipt
