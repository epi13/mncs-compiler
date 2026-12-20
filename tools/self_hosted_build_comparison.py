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

Evidence levels are tracked explicitly:
- compilation: passed | refused | resource_exhausted | failed | unsupported | unavailable
- admission: passed | refused | not_run
- structural: matched | mismatched | unavailable | not_run
- behavioral: matched | mismatched | resource_exhausted | failed | not_run
- diagnostic: matched | mismatched | unavailable | resource_exhausted | not_applicable

Top-level statuses never conflate structural compatibility with behavioral
parity, never accept missing authoritative artifacts, never treat two failed VM
outcomes as parity, and require equivalent diagnostic category, source identity,
and exact byte span for matched_negative.
"""

from __future__ import annotations

import hashlib
import json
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

COMPARISON_SCHEMA = "mncs.compiler.self-hosted-build-comparison/2"
COMPARISON_CACHE_SCHEMA = "mncs.compiler.self-hosted-comparison-cache/2"
COMPARISON_CACHE_REL = Path(".mncs/cache/self-hosted-comparison-cache.json")

DEFAULT_COMPILE_STEP_BUDGET = 2_000_000_000
DEFAULT_COMPILE_MAX_MEMORY_CELLS = 10_000_000
DEFAULT_COMPILE_WORKLOAD_PROFILE = "standard"
DEFAULT_BEHAVIORAL_CALL_STEP_BUDGET = 2_000_000
DEFAULT_DIAGNOSTIC_STEP_BUDGET = 500_000_000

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
            elif f"{dep}.v1" in by_mod:
                visit(f"{dep}.v1", by_mod[f"{dep}.v1"][1])
            elif dep not in missing_imports:
                missing_imports.append(dep)
        visiting.discard(mod_name)
        visited.add(mod_name)
        if mod_name != root_mod:
            ordered_mods.append(mod_name)

    visit(root_mod, root_src)
    for mod_name in sorted(by_mod):
        visit(mod_name, by_mod[mod_name][1])

    sources: list[tuple[str, Path, bytes]] = []
    seen_declared: set[str] = set()
    for mod_name in ordered_mods:
        fname, src_text = by_mod[mod_name]
        decl_mod = _extract_module_name(src_text) or mod_name
        if decl_mod in seen_declared:
            continue
        seen_declared.add(decl_mod)
        sid = f"{len(sources):02d}_{fname}"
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


def _empty_evidence_levels() -> dict[str, str]:
    return {
        "compilation": "unavailable",
        "admission": "not_run",
        "structural": "not_run",
        "behavioral": "not_run",
        "diagnostic": "not_applicable",
    }


def _load_cache(cache_path: Path) -> dict[str, Any]:
    if not cache_path.is_file():
        return {"schema_version": COMPARISON_CACHE_SCHEMA, "entries": {}, "current_by_target": {}}
    try:
        doc = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(doc, dict) and isinstance(doc.get("entries"), dict):
            if doc.get("schema_version") != COMPARISON_CACHE_SCHEMA:
                # Preserve legacy entries separately without letting them count as current v2 coverage
                return {
                    "schema_version": COMPARISON_CACHE_SCHEMA,
                    "entries": {},
                    "current_by_target": {},
                    "migrated_legacy_entry_count": len(doc.get("entries", {})),
                }
            if not isinstance(doc.get("current_by_target"), dict):
                doc["current_by_target"] = {}
            return doc
    except (OSError, json.JSONDecodeError):
        pass
    return {"schema_version": COMPARISON_CACHE_SCHEMA, "entries": {}, "current_by_target": {}}


def _record_cache_entry(cache_doc: dict[str, Any], receipt: dict[str, Any]) -> None:
    cache_key = receipt["cache_key"]
    target_callable = receipt.get("target_callable")
    entries = cache_doc.setdefault("entries", {})
    current_by_target = cache_doc.setdefault("current_by_target", {})

    if isinstance(target_callable, str) and target_callable:
        prev_key = current_by_target.get(target_callable)
        if isinstance(prev_key, str) and prev_key and prev_key != cache_key:
            prev_entry = entries.get(prev_key)
            if isinstance(prev_entry, dict):
                prev_entry["superseded_by"] = cache_key
            receipt["supersedes_cache_key"] = prev_key
        current_by_target[target_callable] = cache_key

    entries[cache_key] = receipt


def _save_cache(cache_path: Path, doc: dict[str, Any]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    entries = doc.get("entries", {})
    current_keys = set((doc.get("current_by_target") or {}).values())
    if len(entries) > 96:
        ordered = sorted(
            entries.items(),
            key=lambda kv: (kv[0] in current_keys, str((kv[1] or {}).get("observed_at") or "")),
            reverse=True,
        )[:96]
        kept = dict(ordered)
        doc["entries"] = kept
        doc["current_by_target"] = {
            t: k for t, k in (doc.get("current_by_target") or {}).items() if k in kept
        }
    doc["schema_version"] = COMPARISON_CACHE_SCHEMA
    doc["updated_at"] = _utcnow()
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(cache_path)


def _entry_sources_still_fresh(item: dict[str, Any]) -> tuple[bool, str | None]:
    """Verify any on-disk source_paths recorded in the comparison receipt still match."""
    tracked = item.get("tracked_source_paths")
    if not isinstance(tracked, dict) or not tracked:
        return True, None
    for path_str, expected_sha in tracked.items():
        p = Path(path_str)
        if not p.is_file():
            return False, f"tracked_source_missing:{path_str}"
        actual_sha = compiler_diagnosis.file_sha256(p)
        if actual_sha != expected_sha:
            return False, f"tracked_source_modified:{path_str}"
    return True, None


def summarize_comparison_cache(
    checkout: Path = ROOT,
    cache_path: Path | None = None,
    *,
    active_generation: str | None = None,
) -> dict[str, Any]:
    """Read-only O(1ms) summary of CURRENT, non-superseded self-hosted comparison evidence.

    Historical and superseded entries are counted separately and never inflate
    current ambient verification coverage. Behavioral parity is tracked
    separately from structural-only compatibility.
    """
    path = cache_path or (checkout / COMPARISON_CACHE_REL)
    empty = {
        "present": False,
        "cache_path": str(COMPARISON_CACHE_REL),
        "schema_version": COMPARISON_CACHE_SCHEMA,
        "total_comparisons": 0,
        "current_targets": 0,
        "behavioral_matched": 0,
        "structural_matched": 0,
        "matched": 0,
        "matched_negative": 0,
        "discrepancies": 0,
        "unsupported": 0,
        "resource_exhausted": 0,
        "provider_failures": 0,
        "unavailable_evidence": 0,
        "stale_entries": 0,
        "superseded_entries": 0,
        "historical_total_entries": 0,
        "behaviorally_verified_callables": [],
        "structurally_only_callables": [],
        "negative_verified_callables": [],
        "covered_callables": [],
        "discrepancy_callables": [],
        "stale_callables": [],
        "latest_generation": None,
        "updated_at": None,
    }
    if not path.is_file():
        return empty

    doc = _load_cache(path)
    entries = doc.get("entries", {})
    current_by_target = doc.get("current_by_target", {})

    if active_generation is None:
        try:
            gen_info = compiler_generations.resolve_compiler_generation(
                generation="latest", checkout=checkout, verify_vm_admission=False,
            )
            active_generation = str(gen_info.get("generation") or "")
        except Exception:
            active_generation = None

    counts = {
        "behavioral_matched": 0,
        "structural_matched": 0,
        "matched_negative": 0,
        "semantic_disagreement": 0,
        "unsupported_capability": 0,
        "resource_exhaustion": 0,
        "provider_failure": 0,
        "unavailable_evidence": 0,
    }
    beh_callables: set[str] = set()
    struct_callables: set[str] = set()
    neg_callables: set[str] = set()
    disc_callables: set[str] = set()
    stale_callables: set[str] = set()
    stale_count = 0
    latest_gen = None
    latest_ts = ""

    current_keys = set()
    for target, key in current_by_target.items():
        if not isinstance(key, str):
            continue
        item = entries.get(key)
        if not isinstance(item, dict):
            continue
        current_keys.add(key)
        if item.get("schema_version") != COMPARISON_SCHEMA or item.get("superseded_by"):
            stale_count += 1
            stale_callables.add(str(target))
            continue
        gen_info = item.get("compiler_generation_info") if isinstance(item.get("compiler_generation_info"), dict) else {}
        item_gen = gen_info.get("generation")
        if active_generation and item_gen and item_gen != active_generation:
            stale_count += 1
            stale_callables.add(str(target))
            continue
        fresh_ok, _ = _entry_sources_still_fresh(item)
        if not fresh_ok:
            stale_count += 1
            stale_callables.add(str(target))
            continue

        st = str(item.get("status") or "")
        if st in counts:
            counts[st] += 1
        tc = str(item.get("target_callable") or target)
        if st == "behavioral_matched":
            beh_callables.add(tc)
        elif st == "structural_matched":
            struct_callables.add(tc)
        elif st == "matched_negative":
            neg_callables.add(tc)
        elif st == "semantic_disagreement":
            disc_callables.add(tc)

        ts = str(item.get("observed_at") or "")
        if ts >= latest_ts:
            latest_ts = ts
            if item_gen:
                latest_gen = item_gen

    superseded_count = sum(
        1 for k, v in entries.items()
        if isinstance(v, dict) and (k not in current_keys or bool(v.get("superseded_by")))
    )
    active_total = sum(counts.values())
    return {
        "present": True,
        "cache_path": str(COMPARISON_CACHE_REL),
        "schema_version": COMPARISON_CACHE_SCHEMA,
        "total_comparisons": active_total,
        "current_targets": len(current_by_target),
        "behavioral_matched": counts["behavioral_matched"],
        "structural_matched": counts["structural_matched"],
        # Legacy field kept strictly behavioral-only (never inflated by structural-only!)
        "matched": counts["behavioral_matched"],
        "matched_negative": counts["matched_negative"],
        "discrepancies": counts["semantic_disagreement"],
        "unsupported": counts["unsupported_capability"],
        "resource_exhausted": counts["resource_exhaustion"],
        "provider_failures": counts["provider_failure"],
        "unavailable_evidence": counts["unavailable_evidence"],
        "stale_entries": stale_count,
        "superseded_entries": superseded_count,
        "historical_total_entries": len(entries),
        "behaviorally_verified_callables": sorted(beh_callables),
        "structurally_only_callables": sorted(struct_callables),
        "negative_verified_callables": sorted(neg_callables),
        "covered_callables": sorted(beh_callables | neg_callables),
        "discrepancy_callables": sorted(disc_callables),
        "stale_callables": sorted(stale_callables),
        "latest_generation": latest_gen,
        "updated_at": doc.get("updated_at"),
    }


def _extract_artifact_metadata(art_doc: dict[str, Any]) -> dict[str, Any]:
    """Extract declaring modules, callable signatures, and canonical type identities."""
    import test_native_source_ascii_loop_vm_emit as source_ascii_emit

    dag = source_ascii_emit._extract_dag_module(art_doc)
    fn_param_counts: dict[str, int] = {}
    fn_return_counts: dict[str, int] = {}
    declaring_modules = set()
    for f in dag.get("functions", []):
        if isinstance(f, dict):
            inputs = f.get("inputs")
            outputs = f.get("outputs")
            pcount = len(inputs) if isinstance(inputs, list) else None
            rcount = len(outputs) if isinstance(outputs, list) else None
            for fid in (f.get("identity"), f.get("semantic_identity")):
                if isinstance(fid, str) and fid:
                    if pcount is not None:
                        fn_param_counts[fid] = pcount
                    if rcount is not None:
                        fn_return_counts[fid] = rcount
                    if "::" in fid:
                        mod_part = fid.split("::", 1)[0].split(":")[-1]
                        if mod_part:
                            declaring_modules.add(mod_part)
                            fn_short = fid.split("::", 1)[1]
                            if pcount is not None:
                                fn_param_counts[f"{mod_part}::{fn_short}"] = pcount
                            if rcount is not None:
                                fn_return_counts[f"{mod_part}::{fn_short}"] = rcount

    callables = {}
    for c in art_doc.get("callables", []):
        if isinstance(c, dict):
            mod = c.get("module")
            fn = c.get("name") or c.get("function")
            if mod:
                declaring_modules.add(mod)
            if mod and fn:
                keys = (str(c.get("function") or ""), str(c.get("semantic") or ""), f"{mod}::{fn}")
                pcount = next((fn_param_counts[k] for k in keys if k in fn_param_counts), None)
                rcount = next((fn_return_counts[k] for k in keys if k in fn_return_counts), None)
                callables[f"{mod}::{fn}"] = {
                    "module": mod,
                    "function": fn,
                    "parameter_count": pcount,
                    "return_count": rcount,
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


def _map_stage0_diagnostic_to_kind(diag: dict[str, Any]) -> str | None:
    code = str(diag.get("code") or "").strip().upper()
    stage = str(diag.get("stage") or "").strip().lower()
    msg = str(diag.get("message") or "").strip().lower()
    if code == "MNE173" or "unavailable to the resolver" in msg or "missing import" in msg:
        return "MissingImport"
    if "duplicate module" in msg:
        return "DuplicateModule"
    if stage in ("lex", "lexer", "parse", "parser") or code.startswith(("MNL", "MNP")):
        return "ParseFailed"
    if stage == "flow" or code.startswith("MNB"):
        return "FlowFailed"
    if stage == "elaboration" or code.startswith("MNE"):
        return "ProofFailed"
    return None


def extract_expected_negative_diagnostic(
    authoritative_response: dict[str, Any],
    sources: list[tuple[str, Path, bytes]],
    target_idx: int,
) -> dict[str, Any] | None:
    """Derive strict expected (kind, source_id, start, end) from authoritative diagnostics.

    Returns None when authoritative response lacks structured diagnostic category
    or exact byte span, preventing unverified matched_negative verdicts.
    """
    raw_diags = authoritative_response.get("diagnostics")
    if not isinstance(raw_diags, list) or not raw_diags:
        return None
    root_sid = sources[target_idx][0] if 0 <= target_idx < len(sources) else None
    source_ids_by_tail: dict[str, str] = {}
    for sid, _, _ in sources:
        source_ids_by_tail[sid] = sid
        if "_" in sid:
            source_ids_by_tail[sid.split("_", 1)[1]] = sid

    def resolve_sid(d: dict[str, Any]) -> str | None:
        for field in ("source_id", "source", "file"):
            val = d.get(field)
            if isinstance(val, str) and val:
                base = Path(val).name
                if val in source_ids_by_tail:
                    return source_ids_by_tail[val]
                if base in source_ids_by_tail:
                    return source_ids_by_tail[base]
                return val
        return root_sid

    candidates: list[dict[str, Any]] = []
    for d in raw_diags:
        if not isinstance(d, dict):
            continue
        severity = str(d.get("severity") or "error").lower()
        if severity != "error":
            continue
        # If MNE172 wraps an imported module failure, inspect related diagnostics first
        if str(d.get("code") or "").upper() == "MNE172" and isinstance(d.get("related"), list) and d["related"]:
            # Determine imported source_id from message "(source: ...)" if present
            m_src = re.search(r"\(source:\s*([^)]+)\)", str(d.get("message") or ""))
            rel_sid = resolve_sid({"file": m_src.group(1)}) if m_src else None
            for rel in d["related"]:
                if not isinstance(rel, dict):
                    continue
                kind = _map_stage0_diagnostic_to_kind(rel)
                span = rel.get("span")
                if kind and isinstance(span, dict) and isinstance(span.get("start"), int) and isinstance(span.get("end"), int):
                    sid = resolve_sid(rel) if any(rel.get(f) for f in ("source_id", "source", "file")) else (rel_sid or root_sid)
                    candidates.append({
                        "kind": kind,
                        "source_id": sid,
                        "start": span["start"],
                        "end": span["end"],
                        "authoritative_code": rel.get("code"),
                        "authoritative_stage": rel.get("stage"),
                    })
        kind = _map_stage0_diagnostic_to_kind(d)
        span = d.get("span")
        if kind and isinstance(span, dict) and isinstance(span.get("start"), int) and isinstance(span.get("end"), int):
            candidates.append({
                "kind": kind,
                "source_id": resolve_sid(d),
                "start": span["start"],
                "end": span["end"],
                "authoritative_code": d.get("code"),
                "authoritative_stage": d.get("stage"),
            })

    if not candidates:
        return None
    return candidates[0]


def _compare_behavioral_calls(
    *,
    module_name: str,
    function_name: str,
    auth_artifact_doc: dict[str, Any],
    self_artifact_path: Path,
    verification_calls: list[list[dict[str, Any]]],
    call_step_budget: int = DEFAULT_BEHAVIORAL_CALL_STEP_BUDGET,
) -> dict[str, Any]:
    """Execute identical wire calls against both artifacts in fresh canonical VMs.

    Strict parity rules:
    - Empty verification_calls never earns all_cases_passed=True.
    - Both VMs must reach outcome.kind == "completed"; two failed/exhausted VM
      outcomes NEVER count as behavioral parity.
    - ALL returned values in execution.returned[] (not just index 0) and all
      canonical type_identity / variant_identity fields must match.
    """
    import cli_production_parity as cli_prod
    import test_vm_hosted_vm_emit as hosted

    if not verification_calls:
        return {
            "executed": False,
            "expected_cases": 0,
            "executed_cases": 0,
            "cases_passed": 0,
            "total_cases": 0,
            "all_cases_passed": False,
            "any_budget_exhausted": False,
            "any_both_failed": False,
            "any_semantic_mismatch": False,
            "call_step_budget": call_step_budget,
            "cases": [],
        }

    with tempfile.TemporaryDirectory(prefix="mncs_sh_auth_") as td:
        auth_path = Path(td) / "authoritative.artifact.json"
        auth_path.write_bytes(
            json.dumps(auth_artifact_doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        vm_auth = hosted.VmSessionWithBudget(auth_path)
        vm_self = hosted.VmSessionWithBudget(self_artifact_path)
        cases = []
        any_budget_exhausted = False
        any_both_failed = False
        any_semantic_mismatch = False
        try:
            for idx, args in enumerate(verification_calls):
                r_auth = vm_auth.call_with_budget(
                    module_name, function_name, args, step_budget=call_step_budget,
                )
                r_self = vm_self.call_with_budget(
                    module_name, function_name, args, step_budget=call_step_budget,
                )
                auth_kind = str((r_auth.get("outcome") or {}).get("kind") or "unknown")
                self_kind = str((r_self.get("outcome") or {}).get("kind") or "unknown")
                auth_sigs = None
                self_sigs = None
                mismatch: dict[str, Any] | None = None

                if auth_kind == "budget_exhausted" or self_kind == "budget_exhausted":
                    matched = False
                    case_status = "resource_exhaustion"
                    any_budget_exhausted = True
                    mismatch = {
                        "reason": "vm_budget_exhausted",
                        "authoritative_outcome": r_auth.get("outcome"),
                        "self_hosted_outcome": r_self.get("outcome"),
                    }
                elif auth_kind != "completed" and self_kind != "completed":
                    matched = False
                    case_status = "both_failed"
                    any_both_failed = True
                    mismatch = {
                        "reason": "both_vms_failed_non_completed",
                        "authoritative_outcome": r_auth.get("outcome"),
                        "self_hosted_outcome": r_self.get("outcome"),
                    }
                elif auth_kind != "completed" or self_kind != "completed":
                    matched = False
                    case_status = "outcome_divergence"
                    any_semantic_mismatch = True
                    mismatch = {
                        "reason": "vm_outcome_divergence",
                        "authoritative_outcome": r_auth.get("outcome"),
                        "self_hosted_outcome": r_self.get("outcome"),
                    }
                else:
                    auth_ret = list((r_auth.get("execution") or {}).get("returned") or [])
                    self_ret = list((r_self.get("execution") or {}).get("returned") or [])
                    auth_sigs = [cli_prod._deep_wire_signature(v) for v in auth_ret]
                    self_sigs = [cli_prod._deep_wire_signature(v) for v in self_ret]
                    if len(auth_sigs) == len(self_sigs) and auth_sigs == self_sigs:
                        matched = True
                        case_status = "matched"
                    else:
                        matched = False
                        case_status = "return_mismatch"
                        any_semantic_mismatch = True
                        mismatch = {
                            "reason": "return_count_or_value_or_type_mismatch",
                            "authoritative_return_count": len(auth_sigs),
                            "self_hosted_return_count": len(self_sigs),
                            "authoritative": auth_sigs,
                            "self_hosted": self_sigs,
                        }

                cases.append({
                    "case_index": idx,
                    "case_status": case_status,
                    "authoritative_outcome": auth_kind,
                    "self_hosted_outcome": self_kind,
                    "authoritative_return_count": len(auth_sigs) if auth_sigs is not None else None,
                    "self_hosted_return_count": len(self_sigs) if self_sigs is not None else None,
                    "matched": matched,
                    "mismatch": mismatch,
                })
        finally:
            vm_auth.close()
            vm_self.close()

    passed_count = sum(1 for c in cases if c["matched"])
    return {
        "executed": True,
        "expected_cases": len(verification_calls),
        "executed_cases": len(cases),
        "cases_passed": passed_count,
        "total_cases": len(cases),
        "all_cases_passed": (
            len(cases) == len(verification_calls)
            and len(cases) > 0
            and passed_count == len(cases)
            and not any_budget_exhausted
            and not any_both_failed
            and not any_semantic_mismatch
        ),
        "any_budget_exhausted": any_budget_exhausted,
        "any_both_failed": any_both_failed,
        "any_semantic_mismatch": any_semantic_mismatch,
        "call_step_budget": call_step_budget,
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
    expected_negative: dict[str, Any] | None = None,
    tracked_source_paths: dict[str, str] | None = None,
    step_budget: int = DEFAULT_COMPILE_STEP_BUDGET,
    max_memory_cells: int = DEFAULT_COMPILE_MAX_MEMORY_CELLS,
    workload_profile: str = DEFAULT_COMPILE_WORKLOAD_PROFILE,
    call_step_budget: int = DEFAULT_BEHAVIORAL_CALL_STEP_BUDGET,
    diagnostic_step_budget: int = DEFAULT_DIAGNOSTIC_STEP_BUDGET,
    compiler_artifact_override: Path | None = None,
    development_candidate: bool = False,
) -> dict[str, Any]:
    """Compare an Environment application build against verified Generation 3.

    Never raises for comparison failures; returns a structured v2 receipt with
    explicit evidence_levels and verification_depth cleanly distinguishing:
      - behavioral_matched (PASS — compilation + admission + structural + complete behavioral parity)
      - structural_matched (STRUCTURAL_ONLY — compilation + admission + structural parity, no behavioral cases)
      - matched_negative (PASS — both refused with equivalent category, source identity, and byte span)
      - semantic_disagreement (DISCREPANCY)
      - unsupported_capability (UNSUPPORTED)
      - resource_exhaustion (RESOURCE_EXHAUSTED)
      - provider_failure (ERROR)
      - unavailable_evidence (UNAVAILABLE)
    """
    t0 = time.monotonic()
    checkout = checkout.resolve()
    target_cache = cache_path or (checkout / COMPARISON_CACHE_REL)
    evidence_levels = _empty_evidence_levels()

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
            "verification_depth": "unavailable",
            "evidence_levels": evidence_levels,
            "reused": False,
            "reason": str(exc),
            "compiler_generation_requested": generation,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        }
    except Exception as exc:
        evidence_levels["compilation"] = "failed"
        return {
            "schema_version": COMPARISON_SCHEMA,
            "observed_at": _utcnow(),
            "status": "provider_failure",
            "verdict": "ERROR",
            "verification_depth": "provider_failure",
            "evidence_levels": evidence_levels,
            "reused": False,
            "reason": f"generation resolution failed: {exc}",
            "compiler_generation_requested": generation,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        }

    # 2. Extract target & ordered source closure
    mod_name, fn_name, target_callable, unsupported_reason = extract_target_callable(request)
    sources, target_idx, missing_imports = order_request_sources(request)
    source_digests = [
        {
            "source_id": sid,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "pages_1024": max(1, (len(raw) + 1023) // 1024),
        }
        for sid, _, raw in sources
    ]
    total_pages = sum(s["pages_1024"] for s in source_digests)
    max_mod_pages = max((s["pages_1024"] for s in source_digests), default=0)

    if unsupported_reason is None:
        if total_pages > 4096:
            unsupported_reason = f"closure_pages_{total_pages}_exceeds_4096"
        elif max_mod_pages > 1024:
            unsupported_reason = f"module_pages_{max_mod_pages}_exceeds_1024"

    import native_vm_artifact
    import run_stage2_family_conformance as conf
    import test_native_decl_vm_emit as decl_vm
    import test_vm_hosted_vm_emit as hosted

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
        "authoritative_has_executable_artifact": auth_art_doc is not None,
        "authoritative_diagnostics_sha256": auth_diag_sha,
        "expected_negative_sha256": _canonical_sha256(expected_negative),
        "verification_calls_sha256": _canonical_sha256(verification_calls or []),
        "compile_step_budget": int(step_budget),
        "compile_max_memory_cells": int(max_memory_cells),
        "compile_workload_profile": str(workload_profile),
        "behavioral_call_step_budget": int(call_step_budget),
        "diagnostic_step_budget": int(diagnostic_step_budget),
    }
    cache_key = _canonical_sha256(cache_key_inputs)

    # 3. Check incremental comparison cache (strictly budget-, schema-, and input-bound)
    cache_doc = _load_cache(target_cache)
    cached_entry = cache_doc["entries"].get(cache_key)
    if (
        isinstance(cached_entry, dict)
        and cached_entry.get("schema_version") == COMPARISON_SCHEMA
        and cached_entry.get("cache_key") == cache_key
    ):
        fresh_ok, _ = _entry_sources_still_fresh(cached_entry)
        if fresh_ok:
            reused = dict(cached_entry)
            reused["reused"] = True
            reused["vm_invocations"] = 0
            reused["elapsed_seconds"] = round(time.monotonic() - t0, 4)
            # Re-promote as current if caller re-requested this exact input
            if isinstance(target_callable, str) and target_callable:
                if cache_doc.get("current_by_target", {}).get(target_callable) != cache_key:
                    reused.pop("superseded_by", None)
                    _record_cache_entry(cache_doc, dict(reused))
                    _save_cache(target_cache, cache_doc)
            return reused

    base_receipt: dict[str, Any] = {
        "schema_version": COMPARISON_SCHEMA,
        "observed_at": _utcnow(),
        "cache_key": cache_key,
        "cache_inputs": cache_key_inputs,
        "reused": False,
        "target_callable": target_callable,
        "tracked_source_paths": dict(tracked_source_paths or {}),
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
        "execution_budgets": {
            "compile_step_budget": int(step_budget),
            "compile_max_memory_cells": int(max_memory_cells),
            "compile_workload_profile": str(workload_profile),
            "behavioral_call_step_budget": int(call_step_budget),
            "diagnostic_step_budget": int(diagnostic_step_budget),
        },
        "authoritative_summary": {
            "status": auth_status,
            "artifact_identity": auth_art_id,
            "has_executable_artifact": auth_art_doc is not None,
            "diagnostics_count": len(authoritative_response.get("diagnostics") or []),
        },
        "source_closure": {
            "module_count": len(source_digests),
            "total_pages_1024": total_pages,
            "missing_imports": missing_imports,
            "sources": source_digests,
        },
        "evidence_levels": evidence_levels,
    }

    if unsupported_reason is not None:
        evidence_levels["compilation"] = "unsupported"
        base_receipt.update({
            "status": "unsupported_capability",
            "verdict": "UNSUPPORTED",
            "verification_depth": "unsupported",
            "reason": unsupported_reason,
            "vm_invocations": 0,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        _record_cache_entry(cache_doc, base_receipt)
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # Authoritative claims verified, but no executable VM artifact was provided!
    if auth_status == "verified" and auth_art_doc is None:
        evidence_levels["compilation"] = "unavailable"
        evidence_levels["structural"] = "unavailable"
        base_receipt.update({
            "status": "unavailable_evidence",
            "verdict": "UNAVAILABLE",
            "verification_depth": "unavailable",
            "reason": "authoritative response claimed verified but provided no executable VM artifact",
            "vm_invocations": 0,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        _record_cache_entry(cache_doc, base_receipt)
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
        evidence_levels["compilation"] = "failed"
        base_receipt.update({
            "status": "provider_failure",
            "verdict": "ERROR",
            "verification_depth": "provider_failure",
            "reason": f"self-hosted compiler VM execution crashed: {exc}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        return base_receipt

    vm_outcome = str((vm_res.get("outcome") or {}).get("kind") or "unknown")
    usage = vm_res.get("record", {}).get("usage", {})
    base_receipt["self_hosted_compile"] = {
        "vm_outcome": vm_outcome,
        "steps": usage.get("steps"),
        "max_memory_cells": usage.get("max_memory_cells"),
    }

    if vm_outcome == "budget_exhausted":
        evidence_levels["compilation"] = "resource_exhausted"
        base_receipt.update({
            "status": "resource_exhaustion",
            "verdict": "RESOURCE_EXHAUSTED",
            "verification_depth": "resource_exhausted",
            "reason": f"self-hosted compiler exhausted {vm_res['outcome'].get('dimension', 'budget')}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        _record_cache_entry(cache_doc, base_receipt)
        _save_cache(target_cache, cache_doc)
        return base_receipt

    if vm_outcome != "completed":
        evidence_levels["compilation"] = "failed"
        base_receipt.update({
            "status": "provider_failure",
            "verdict": "ERROR",
            "verification_depth": "provider_failure",
            "reason": f"unexpected self-hosted compiler VM outcome: {vm_res['outcome']}",
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        return base_receipt

    emitted = SEM.decode(vm_res["execution"]["returned"][0])
    emitted_ok = bool(emitted.get("ok"))
    base_receipt["self_hosted_compile"]["emitted_ok"] = emitted_ok
    evidence_levels["compilation"] = "passed" if emitted_ok else "refused"

    # 5. Negative path: authoritative != "verified" -> strict diagnostic parity required!
    if auth_status != "verified":
        if emitted_ok:
            evidence_levels["diagnostic"] = "mismatched"
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "verification_depth": "discrepancy",
                "reason": f"authoritative Stage-0 returned {auth_status!r} but self-hosted compiler emitted ok=True",
                "discrepancy_details": {
                    "kind": "self_hosted_accepted_invalid_input",
                    "authoritative_status": auth_status,
                },
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
            _record_cache_entry(cache_doc, base_receipt)
            _save_cache(target_cache, cache_doc)
            return base_receipt

        emit_detail = BATCH._emit_detail_summary(emitted)
        proj_diag = conf._compiler_project_diagnostic(
            compiler_path, sources, target_idx, step_budget=diagnostic_step_budget,
        )
        vm_invocations += 1
        base_receipt["self_hosted_compile"]["emitted_detail"] = emit_detail
        base_receipt["self_hosted_compile"]["project_diagnostic"] = proj_diag

        if proj_diag.get("vm_outcome") == "budget_exhausted":
            evidence_levels["diagnostic"] = "resource_exhausted"
            base_receipt.update({
                "status": "resource_exhaustion",
                "verdict": "RESOURCE_EXHAUSTED",
                "verification_depth": "resource_exhausted",
                "reason": "self-hosted project diagnostic pass exhausted VM budget during negative comparison",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
            _record_cache_entry(cache_doc, base_receipt)
            _save_cache(target_cache, cache_doc)
            return base_receipt

        if proj_diag.get("vm_outcome") != "completed":
            evidence_levels["diagnostic"] = "unavailable"
            base_receipt.update({
                "status": "provider_failure",
                "verdict": "ERROR",
                "verification_depth": "provider_failure",
                "reason": f"self-hosted project diagnostic pass did not complete: {proj_diag.get('vm_outcome')}",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
            return base_receipt

        exp_neg = expected_negative or extract_expected_negative_diagnostic(
            authoritative_response, sources, target_idx,
        )
        neg_verdict, neg_detail = conf.classify_case_outcome(
            stage0_valid=False,
            vm_crashed=False,
            vm_outcome="completed",
            emitted_ok=False,
            project_diagnostics=proj_diag.get("diagnostics") or [],
            expected_negative=exp_neg,
        )
        base_receipt["diagnostic_comparison"] = {
            "classification": neg_verdict,
            "expected_negative": exp_neg,
            "observed_diagnostics": proj_diag.get("diagnostics") or [],
            "detail": neg_detail,
        }
        if neg_verdict == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE":
            evidence_levels["diagnostic"] = "matched"
            base_receipt.update({
                "status": "matched_negative",
                "verdict": "PASS",
                "verification_depth": "diagnostic_verified",
                "reason": "both authoritative Stage-0 and verified self-hosted compiler refused with matching category, source identity, and byte span",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        elif neg_verdict == "COMPILER_NEGATIVE_EXPECTED_DIAGNOSTIC_MISSING":
            evidence_levels["diagnostic"] = "unavailable"
            base_receipt.update({
                "status": "unavailable_evidence",
                "verdict": "UNAVAILABLE",
                "verification_depth": "unavailable",
                "reason": "authoritative refusal lacked structured diagnostic category, source identity, or byte span required for negative parity",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        else:
            evidence_levels["diagnostic"] = "mismatched"
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "verification_depth": "discrepancy",
                "reason": "negative refusal diagnostic category, source identity, or byte span did not match authoritative Stage-0",
                "discrepancy_details": {
                    "kind": "negative_diagnostic_mismatch",
                    "classification": neg_verdict,
                    "expected": exp_neg,
                    "observed": proj_diag.get("diagnostics") or [],
                },
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        _record_cache_entry(cache_doc, base_receipt)
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # 6. Positive path: authoritative == "verified"
    if not emitted_ok:
        emit_detail = BATCH._emit_detail_summary(emitted)
        proj_diag = conf._compiler_project_diagnostic(
            compiler_path, sources, target_idx, step_budget=diagnostic_step_budget,
        )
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
            "verification_depth": "discrepancy",
            "reason": "self-hosted compiler refused input verified by authoritative Stage-0",
            "discrepancy_details": {
                "kind": "self_hosted_refused_valid_input",
                "refusal_diagnosis": refusal,
            },
            "vm_invocations": vm_invocations,
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        })
        _record_cache_entry(cache_doc, base_receipt)
        _save_cache(target_cache, cache_doc)
        return base_receipt

    # 7. Seal, admit in fresh canonical VM, and compare structural + behavioral evidence
    assert auth_art_doc is not None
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
        evidence_levels["admission"] = "passed" if admitted else "refused"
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
                "verification_depth": "discrepancy",
                "reason": "self-hosted generated artifact failed fresh canonical VM admission",
                "discrepancy_details": {"kind": "self_hosted_admission_refused", "admit": admit},
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
            _record_cache_entry(cache_doc, base_receipt)
            _save_cache(target_cache, cache_doc)
            return base_receipt

        # Structural identity comparison (both directions for shared types + entry signature)
        structural_discrepancies: list[dict[str, Any]] = []
        self_meta = _extract_artifact_metadata(self_art)
        auth_meta = _extract_artifact_metadata(auth_art_doc)

        for rname, r_tid in self_meta["record_types"].items():
            if rname in auth_meta["record_types"] and auth_meta["record_types"][rname] != r_tid:
                structural_discrepancies.append({
                    "kind": "record_type_identity_mismatch",
                    "name": rname,
                    "self_hosted": r_tid,
                    "authoritative": auth_meta["record_types"][rname],
                })
        for fname, f_info in self_meta["finite_types"].items():
            if fname in auth_meta["finite_types"]:
                a_info = auth_meta["finite_types"][fname]
                if a_info["identity"] != f_info["identity"] or a_info["variants"] != f_info["variants"]:
                    structural_discrepancies.append({
                        "kind": "finite_type_identity_mismatch",
                        "name": fname,
                        "self_hosted": f_info,
                        "authoritative": a_info,
                    })
        entry_key = f"{mod_name}::{fn_name}"
        if entry_key not in self_meta["callables"]:
            structural_discrepancies.append({
                "kind": "missing_entry_callable",
                "callable": entry_key,
            })
        elif entry_key in auth_meta["callables"]:
            sp = self_meta["callables"][entry_key].get("parameter_count")
            ap = auth_meta["callables"][entry_key].get("parameter_count")
            sr = self_meta["callables"][entry_key].get("return_count")
            ar = auth_meta["callables"][entry_key].get("return_count")
            if sp is not None and ap is not None and sp != ap:
                structural_discrepancies.append({
                    "kind": "entry_parameter_count_mismatch",
                    "callable": entry_key,
                    "self_hosted": sp,
                    "authoritative": ap,
                })
            if sr is not None and ar is not None and sr != ar:
                structural_discrepancies.append({
                    "kind": "entry_return_count_mismatch",
                    "callable": entry_key,
                    "self_hosted": sr,
                    "authoritative": ar,
                })
        for mod in self_meta["declaring_modules"]:
            if auth_meta["declaring_modules"] and mod not in auth_meta["declaring_modules"]:
                structural_discrepancies.append({
                    "kind": "unexpected_declaring_module",
                    "module": mod,
                    "authoritative_modules": auth_meta["declaring_modules"],
                })

        evidence_levels["structural"] = "matched" if not structural_discrepancies else "mismatched"
        base_receipt["structural_comparison"] = {
            "self_hosted_declaring_modules": self_meta["declaring_modules"],
            "authoritative_declaring_modules": auth_meta["declaring_modules"],
            "self_hosted_record_type_count": len(self_meta["record_types"]),
            "self_hosted_finite_type_count": len(self_meta["finite_types"]),
            "canonical_identities_matched": len(structural_discrepancies) == 0,
            "discrepancies": structural_discrepancies,
        }

        # Behavioral execution comparison (auto-execute 0-arg entry or caller-supplied calls)
        calls_to_run = list(verification_calls or [])
        if not calls_to_run:
            if self_meta["callables"].get(entry_key, {}).get("parameter_count") == 0:
                calls_to_run = [[]]

        behavioral = None
        if calls_to_run and not structural_discrepancies:
            behavioral = _compare_behavioral_calls(
                module_name=mod_name,
                function_name=fn_name,
                auth_artifact_doc=auth_art_doc,
                self_artifact_path=self_art_path,
                verification_calls=calls_to_run,
                call_step_budget=call_step_budget,
            )
            vm_invocations += 2
        base_receipt["behavioral_comparison"] = behavioral

        # Final strict classification
        if structural_discrepancies:
            base_receipt.update({
                "status": "semantic_disagreement",
                "verdict": "DISCREPANCY",
                "verification_depth": "discrepancy",
                "reason": f"{len(structural_discrepancies)} structural identity discrepancies detected",
                "discrepancy_details": structural_discrepancies,
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })
        elif behavioral is not None:
            if behavioral["any_budget_exhausted"]:
                evidence_levels["behavioral"] = "resource_exhausted"
                base_receipt.update({
                    "status": "resource_exhaustion",
                    "verdict": "RESOURCE_EXHAUSTED",
                    "verification_depth": "resource_exhausted",
                    "reason": "behavioral comparison exhausted VM execution budget",
                    "vm_invocations": vm_invocations,
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                })
            elif behavioral["any_both_failed"] and not behavioral["any_semantic_mismatch"]:
                evidence_levels["behavioral"] = "failed"
                base_receipt.update({
                    "status": "provider_failure",
                    "verdict": "ERROR",
                    "verification_depth": "provider_failure",
                    "reason": "both authoritative and self-hosted VMs failed to complete behavioral execution",
                    "vm_invocations": vm_invocations,
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                })
            elif not behavioral["all_cases_passed"]:
                evidence_levels["behavioral"] = "mismatched"
                base_receipt.update({
                    "status": "semantic_disagreement",
                    "verdict": "DISCREPANCY",
                    "verification_depth": "discrepancy",
                    "reason": "behavioral execution returned mismatched values, types, or outcomes",
                    "discrepancy_details": [{"kind": "behavioral_return_mismatch", "behavioral": behavioral}],
                    "vm_invocations": vm_invocations,
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                })
            else:
                evidence_levels["behavioral"] = "matched"
                base_receipt.update({
                    "status": "behavioral_matched",
                    "verdict": "PASS",
                    "verification_depth": "behavioral_verified",
                    "reason": (
                        f"verified self-hosted compiler matched authoritative Stage-0 structurally and "
                        f"behaviorally ({behavioral['cases_passed']}/{behavioral['total_cases']} cases)"
                    ),
                    "vm_invocations": vm_invocations,
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                })
        else:
            # Compilation + fresh VM admission + structural identities matched,
            # but no behavioral cases were available or executed!
            evidence_levels["behavioral"] = "not_run"
            base_receipt.update({
                "status": "structural_matched",
                "verdict": "STRUCTURAL_ONLY",
                "verification_depth": "structural_only",
                "reason": "verified self-hosted compiler matched authoritative Stage-0 structurally; no behavioral cases executed",
                "vm_invocations": vm_invocations,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            })

    _record_cache_entry(cache_doc, base_receipt)
    _save_cache(target_cache, cache_doc)
    return base_receipt
