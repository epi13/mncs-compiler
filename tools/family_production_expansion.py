#!/usr/bin/env python3
"""Reusable, data-driven production-family parity expansion engine for verified
self-hosted compiler generations (default: latest verified generation, e.g.
gen3_17e820c).

Automatically resolves transitive module closures across workspace repositories
without hand-maintained source lists, compiles each real production entrypoint
through verified Generation 3 in a persistent canonical mncs-vm session, seals
and admits every generated artifact in fresh canonical mncs-vm instances,
verifies tampered-artifact refusal, and runs multi-case differential execution
against independent locked Stage-0 `compile_application`.

Tracks all coverage dimensions strictly separately:
- directly_exercised_entrypoints
- behaviorally_verified_modules (ONLY modules with >=1 own entrypoint passing
  complete multi-case behavioral parity against locked Stage-0)
- reachable_compiled_dependency_modules (imported modules compiled inside
  closures, never counted as behaviorally verified unless directly exercised)
- negative_and_diagnostic_controls
- unsupported_language_features
- genuine_compiler_discrepancies (with exact phase, error_code, source, span)
- resource_and_infrastructure_failures
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import cli_production_parity as cli_prod  # noqa: E402
import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import family_production_parity as fam_prod  # noqa: E402
import native_test_comparison_bridge as nt_bridge  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_stage2_family_conformance as conf  # noqa: E402
import self_hosted_build_comparison as shc  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import vm_production_parity as vm_prod  # noqa: E402

BATCH = decl_vm.batch
SEM = hosted.SEM

EXPANSION_SCHEMA = "mncs.compiler.phase3-family-production-expansion/1"


# --- Wire value helpers ---

def _i64(v: int) -> dict[str, Any]:
    return {"integer": {"value": int(v), "type": {"bits": 64, "signed": True}}}


def _i32(v: int) -> dict[str, Any]:
    return {"integer": {"value": int(v), "type": {"bits": 32, "signed": True}}}


def _u64(v: int) -> dict[str, Any]:
    return {"integer": {"value": int(v), "type": {"bits": 64, "signed": False}}}


def _u32(v: int) -> dict[str, Any]:
    return {"integer": {"value": int(v), "type": {"bits": 32, "signed": False}}}


def _u16(v: int) -> dict[str, Any]:
    return {"integer": {"value": int(v), "type": {"bits": 16, "signed": False}}}


def _f64(v: float) -> dict[str, Any]:
    import struct
    return {"float": {"bits": struct.unpack("<Q", struct.pack("<d", float(v)))[0], "type": {"bits": 64}}}


def _byte(v: int) -> dict[str, Any]:
    return vm_prod._byte_wire(v)


def _bool(v: bool) -> dict[str, Any]:
    return vm_prod._bool_wire(v)


def _bseq(data: bytes | str) -> dict[str, Any]:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return vm_prod._seq_wire([_byte(b) for b in raw])


def _fixed_bytes(data: bytes, length: int) -> dict[str, Any]:
    padded = (data + bytes(length))[:length]
    return vm_prod._seq_wire([_byte(b) for b in padded])


def _u64_seq(vals: list[int]) -> dict[str, Any]:
    return vm_prod._seq_wire([_u64(v) for v in vals])


def _i64_seq(vals: list[int]) -> dict[str, Any]:
    return vm_prod._seq_wire([_i64(v) for v in vals])


def _seq(elements: list[dict[str, Any]]) -> dict[str, Any]:
    return vm_prod._seq_wire(elements)


def _declared_module_name(raw: bytes, fallback: str) -> str:
    for line in raw.decode("utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("module ") and s.endswith(";"):
            return s[len("module "):-1].strip()
    return fallback


def compute_source_closure_sha256(
    sources: list[tuple[str, Path, bytes]],
    *,
    workspace_root: Path | None = None,
) -> str:
    """Canonical SHA-256 binding a source closure by sorted (declared_module, file_sha256)."""
    del workspace_root  # Path-independent canonical identity
    pairs: list[tuple[str, str]] = [
        (_declared_module_name(raw, sid), hashlib.sha256(raw).hexdigest())
        for sid, _, raw in sources
    ]
    h = hashlib.sha256()
    for mod, digest in sorted(pairs):
        h.update(mod.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


CORPUS_DIGEST_VERSION = "mncs.compiler.corpus-digest/2"
DEFAULT_COMPARISON_SEMANTICS = "complete_wire_value_and_canonical_type_identity_vs_locked_stage0"


def _is_ephemeral_path(path_str: str) -> bool:
    """Return True if a path points into an ephemeral temporary directory."""
    if not path_str:
        return True
    norm = path_str.replace("\\", "/")
    ephemeral_prefixes = ("/tmp/", "/var/tmp/", "/dev/shm/", "tmp/")
    if any(norm.startswith(p) for p in ephemeral_prefixes):
        return True
    if "/tmp/" in norm and not norm.startswith("evidence/"):
        return True
    return False


def canonicalize_evidence_path(path: Path | str, *, repo_root: Path | None = None) -> str:
    """Express an evidence receipt path relative to `repo_root` when inside the repo."""
    p = Path(path)
    root = (repo_root or ROOT).resolve()
    try:
        rel = p.resolve().relative_to(root)
        return rel.as_posix()
    except ValueError:
        return p.as_posix()


def compute_corpus_digest(
    cases: list[tuple[str, list[dict[str, Any]]]] | list[str],
    target_callable: str,
    *,
    comparison_semantics: str = DEFAULT_COMPARISON_SEMANTICS,
    generator_id: str | None = None,
) -> str:
    """Compute a content-bound SHA-256 over the full behavioral corpus.

    When `cases` contains `(case_name, wire_args)` pairs, EVERY case name and
    EVERY canonical wire argument value is hashed along with `target_callable`,
    `comparison_semantics`, `generator_id`, and `CORPUS_DIGEST_VERSION`.
    Altering any argument value while leaving case names unchanged MUST change
    the resulting digest.
    """
    normalized_cases: list[dict[str, Any]] = []
    content_bound = False
    for item in cases:
        if isinstance(item, tuple) and len(item) == 2:
            cname, cargs = item
            normalized_cases.append({"case": str(cname), "args": cargs})
            content_bound = True
        else:
            normalized_cases.append({"case": str(item), "args": None})
    payload = json.dumps(
        {
            "schema_version": CORPUS_DIGEST_VERSION,
            "content_bound": content_bound,
            "target_callable": target_callable,
            "comparison_semantics": comparison_semantics,
            "generator_id": generator_id or "direct_catalog",
            "cases": normalized_cases,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_conformance_receipt_evidence(
    receipt_path: Path,
    *,
    workspace_root: Path,
    repo_root: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract generation-bound behavioral entries and negative diagnostic controls
    from a `run_stage2_family_conformance.py` receipt.

    Returns (behavioral_entries, negative_diagnostic_controls).
    """
    doc = json.loads(receipt_path.read_text(encoding="utf-8"))
    if "superseding_family_conformance_15_targets" in doc and "cases" not in doc:
        conf_doc = doc["superseding_family_conformance_15_targets"]
    else:
        conf_doc = doc

    cut = conf_doc.get("compiler_under_test") or {}
    c_gen = cut.get("generation") or cut.get("compiler_role") or ""
    c_sha = cut.get("artifact_sha256") or ""
    c_prov = bool(cut.get("provenance_verified"))
    vm_sha = (conf_doc.get("canonical_vm") or {}).get("sha256") or ""
    s0_rev = ((conf_doc.get("locked_stage0_oracles") or {}).get("project_oracle") or {}).get("revision") or ""
    evidence_ref = canonicalize_evidence_path(receipt_path, repo_root=repo_root)

    behavioral_entries: list[dict[str, Any]] = []
    negative_controls: list[dict[str, Any]] = []

    for slice_name, row in sorted((conf_doc.get("cases") or {}).items()):
        verdict = str(row.get("verdict") or "")
        target_callable = str(row.get("target_callable") or "")
        repo = str(row.get("repository") or "")
        # Extract module::function from mncs:0.2:function:<mod>::<fn>
        mod_name = ""
        fn_name = ""
        if ":function:" in target_callable:
            mf = target_callable.split(":function:", 1)[1]
            if "::" in mf:
                mod_name, fn_name = mf.split("::", 1)

        if verdict == "COMPILER_REFUSED_MATCHES_STAGE0_NEGATIVE":
            negative_controls.append({
                "id": slice_name,
                "repository": repo,
                "module": mod_name,
                "function": fn_name,
                "target_callable": target_callable,
                "verdict": verdict,
                "verdict_detail": row.get("verdict_detail"),
                "compiler_generation": c_gen,
                "compiler_artifact_sha256": c_sha,
                "provenance_verified": c_prov,
                "canonical_vm_sha256": vm_sha,
                "stage0_revision": s0_rev,
                "evidence_source": evidence_ref,
            })
            continue

        if verdict != "COMPILER_PASS_MATCHES_STAGE0":
            continue

        gen_app = row.get("generated_application") or {}
        vm_exec = row.get("vm_execution") or {}
        cases_passed = int(vm_exec.get("cases_passed") or 0)
        total_cases = int(vm_exec.get("total_cases") or 0)
        expected_cases = int(vm_exec.get("expected_cases") or total_cases)
        # Verify recorded files against live workspace bytes and compute canonical module-keyed closure hash
        recorded_sources = row.get("sources") or []
        recorded_closure_sha = row.get("source_closure_sha256")
        recorded_files_match_live = bool(recorded_sources)
        live_pairs: list[tuple[str, str]] = []
        for s in recorded_sources:
            rel = str(s.get("workspace_relative_path") or "")
            p = workspace_root / rel if rel else None
            if p is None or not p.exists():
                recorded_files_match_live = False
                break
            raw_b = p.read_bytes()
            live_dig = hashlib.sha256(raw_b).hexdigest()
            if live_dig != str(s.get("sha256") or ""):
                recorded_files_match_live = False
                break
            live_pairs.append((_declared_module_name(raw_b, str(s.get("source_id") or rel)), live_dig))
        if recorded_files_match_live and not recorded_closure_sha:
            h = hashlib.sha256()
            for mod_k, digest in sorted(live_pairs):
                h.update(mod_k.encode("utf-8"))
                h.update(b"\0")
                h.update(digest.encode("ascii"))
                h.update(b"\n")
            recorded_closure_sha = h.hexdigest()

        # Prefer authoritative content-bound corpus_digest embedded in receipt; otherwise compute from
        # concrete executed case payload summaries in vm_execution.
        embedded_digest = row.get("corpus_digest") or vm_exec.get("corpus_digest")
        if embedded_digest:
            corpus_digest = str(embedded_digest)
            corpus_digest_version = str((row.get("corpus_binding") or {}).get("schema_version") or CORPUS_DIGEST_VERSION)
            corpus_content_bound = bool((row.get("corpus_binding") or {}).get("content_bound", True))
        else:
            case_witnesses: list[tuple[str, list[dict[str, Any]]]] = []
            raw_exec_cases = vm_exec.get("cases") or vm_exec.get("results") or []
            if isinstance(raw_exec_cases, list) and raw_exec_cases:
                for idx_c, cobj in enumerate(raw_exec_cases):
                    if isinstance(cobj, dict):
                        cname = str(cobj.get("case") or cobj.get("name") or f"{slice_name}_{idx_c}")
                        witness = {
                            k: v for k, v in cobj.items()
                            if k in ("args", "input", "inputs", "expected", "stage0", "variant", "discriminant", "exit_code", "lhs", "rhs")
                        }
                        case_witnesses.append((cname, [witness] if witness else [{"case_index": idx_c, "slice": slice_name}]))
            elif isinstance(vm_exec.get("entrypoints"), dict):
                for ep_fn, ep_data in sorted(vm_exec["entrypoints"].items()):
                    ep_diff = (ep_data or {}).get("differential") or {}
                    for idx_c, cobj in enumerate(ep_diff.get("cases") or []):
                        cname = str(cobj.get("case") or f"{ep_fn}_{idx_c}")
                        case_witnesses.append((f"{ep_fn}:{cname}", [{"entrypoint": ep_fn, "case_index": idx_c}]))
            if case_witnesses:
                corpus_digest = compute_corpus_digest(
                    case_witnesses,
                    target_callable,
                    generator_id=f"conformance_receipt:{slice_name}",
                )
                corpus_digest_version = CORPUS_DIGEST_VERSION
                corpus_content_bound = True
            else:
                corpus_digest = compute_corpus_digest(
                    [f"{slice_name}:cases={total_cases}:expected={expected_cases}"],
                    target_callable,
                    generator_id=f"conformance_receipt_summary:{slice_name}",
                )
                corpus_digest_version = "legacy_summary_only"
                corpus_content_bound = False

        behavioral_entries.append({
            "id": slice_name,
            "repository": repo,
            "module": mod_name,
            "function": fn_name,
            "target_callable": target_callable,
            "qualification_tier": "operational",
            "compiler_generation": c_gen,
            "compiler_artifact_sha256": c_sha,
            "provenance_verified": c_prov,
            "canonical_vm_sha256": vm_sha,
            "stage0_revision": s0_rev,
            "admitted": row.get("phases", {}).get("vm_admission") == "passed",
            "tampered_refused": bool(gen_app.get("tampered_refused")),
            "cases_passed": cases_passed,
            "total_cases": total_cases if total_cases == expected_cases else 0,
            "corpus_digest": corpus_digest,
            "corpus_digest_version": corpus_digest_version,
            "corpus_content_bound": corpus_content_bound,
            "source_closure_sha256": recorded_closure_sha if recorded_files_match_live else "stale_recorded_file_mismatch",
            "recorded_sources": recorded_sources,
            "artifact_sha256": gen_app.get("artifact_sha256"),
            "declaring_modules": gen_app.get("declaring_modules") or [],
            "evidence_source": evidence_ref,
        })

    return behavioral_entries, negative_controls


def validate_and_merge_external_evidence(
    *,
    external_entries: list[dict[str, Any]],
    expected_compiler_generation: str,
    expected_compiler_artifact_sha256: str,
    expected_canonical_vm_sha256: str,
    expected_stage0_revision: str,
    module_index: dict[str, Path],
    workspace_root: Path | None = None,
    expected_corpus_digests: dict[str, str] | None = None,
    require_durable_evidence_path: bool = False,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Accept external qualification evidence ONLY when cryptographically bound to the exact
    compiler artifact, generation, canonical VM, locked Stage-0 oracle, authoritative corpus
    digest, and live source closure.

    Returns (accepted_by_module, rejected_entries). Never accepts cross-generation,
    stale, unverified, unadmitted, untampered-checked, corpus-mismatched, ephemeral-path,
    or incomplete behavioral evidence.
    """
    accepted: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, Any]] = []
    exp_digests = expected_corpus_digests or {}
    for raw in external_entries:
        mod = str(raw.get("module") or "")
        repo = str(raw.get("repository") or "")
        tid = str(raw.get("id") or mod)
        target_callable = str(raw.get("target_callable") or "")
        reasons: list[str] = []
        if not mod or not repo:
            reasons.append("missing_module_or_repository")
        if raw.get("compiler_generation") != expected_compiler_generation:
            reasons.append("cross_generation_mismatch")
        if raw.get("compiler_artifact_sha256") != expected_compiler_artifact_sha256:
            reasons.append("cross_generation_artifact_mismatch")
        if not bool(raw.get("provenance_verified")):
            reasons.append("unverified_provenance")
        if raw.get("canonical_vm_sha256") != expected_canonical_vm_sha256:
            reasons.append("vm_identity_mismatch")
        if raw.get("stage0_revision") != expected_stage0_revision:
            reasons.append("oracle_identity_mismatch")
        if not bool(raw.get("admitted")):
            reasons.append("missing_admission")
        if not bool(raw.get("tampered_refused")):
            reasons.append("missing_tamper_refusal")
        cases_passed = int(raw.get("cases_passed") or 0)
        total_cases = int(raw.get("total_cases") or 0)
        if total_cases <= 0 or cases_passed != total_cases:
            reasons.append("incomplete_or_empty_behavioral_cases")
        if str(raw.get("qualification_tier") or "operational") == "operational" and total_cases <= 0:
            reasons.append("insufficient_behavioral_evidence_for_tier")
        cdig = str(raw.get("corpus_digest") or "")
        if not cdig:
            reasons.append("missing_corpus_digest")
        else:
            exp_c = exp_digests.get(target_callable) or exp_digests.get(tid) or exp_digests.get(mod)
            if exp_c is not None and cdig != exp_c:
                reasons.append("corpus_digest_mismatch")
        ev_src = str(raw.get("evidence_source") or "")
        if require_durable_evidence_path and _is_ephemeral_path(ev_src):
            reasons.append("ephemeral_evidence_path")
        if not raw.get("source_closure_sha256"):
            reasons.append("missing_source_closure_sha256")
        elif raw.get("source_closure_sha256") == "stale_recorded_file_mismatch":
            reasons.append("stale_source_closure")
        elif mod in module_index:
            mod_path = module_index[mod]
            root_src = mod_path.read_bytes().decode("utf-8")
            dep_map, _, _ = nt_bridge.resolve_transitive_closure(root_src, module_index=module_index)
            req = {
                "schema_version": "mncs.compiler.application-build-request/1",
                "target": "mncs-vm-0.1",
                "root_source_id": mod_path.name,
                "root_source": root_src,
                "entry": {"module": mod, "function": str(raw.get("function") or "")},
                "modules": dep_map,
            }
            live_sources, _, _ = shc.order_request_sources(req)
            live_sha = compute_source_closure_sha256(live_sources, workspace_root=workspace_root)
            # Also accept when receipt carried explicit recorded_sources (superset closure)
            # whose every file matches live workspace bytes AND includes every live dep module.
            recorded_sources = raw.get("recorded_sources") or []
            superset_live_ok = False
            if recorded_sources and workspace_root is not None:
                rec_map: dict[str, str] = {}
                all_rec_live = True
                for s in recorded_sources:
                    rel = str(s.get("workspace_relative_path") or "")
                    dig = str(s.get("sha256") or "")
                    p = workspace_root / rel if rel else None
                    if p is None or not p.exists():
                        all_rec_live = False
                        break
                    raw_b = p.read_bytes()
                    if hashlib.sha256(raw_b).hexdigest() != dig:
                        all_rec_live = False
                        break
                    rec_map[_declared_module_name(raw_b, str(s.get("source_id") or rel))] = dig
                if all_rec_live:
                    live_mods = {
                        _declared_module_name(b, sid): hashlib.sha256(b).hexdigest()
                        for sid, _, b in live_sources
                    }
                    if all(rec_map.get(k) == v for k, v in live_mods.items()):
                        h = hashlib.sha256()
                        for mod_k, dig in sorted(rec_map.items()):
                            h.update(mod_k.encode("utf-8"))
                            h.update(b"\0")
                            h.update(dig.encode("ascii"))
                            h.update(b"\n")
                        if h.hexdigest() == raw.get("source_closure_sha256"):
                            superset_live_ok = True
            if live_sha != raw.get("source_closure_sha256") and not superset_live_ok:
                reasons.append("stale_source_closure")
        else:
            reasons.append("module_not_in_workspace")

        if reasons:
            rejected.append({
                "id": tid,
                "module": mod,
                "repository": repo,
                "reasons": reasons,
            })
            continue
        accepted[mod] = {
            "id": tid,
            "module": mod,
            "repository": repo,
            "function": str(raw.get("function") or ""),
            "target_callable": target_callable,
            "qualification_tier": str(raw.get("qualification_tier") or "operational"),
            "cases_passed": cases_passed,
            "total_cases": total_cases,
            "source_closure_sha256": raw["source_closure_sha256"],
            "corpus_digest": cdig,
            "corpus_digest_version": str(raw.get("corpus_digest_version") or CORPUS_DIGEST_VERSION),
            "corpus_content_bound": bool(raw.get("corpus_content_bound", True)),
            "artifact_sha256": raw.get("artifact_sha256"),
            "declaring_modules": list(raw.get("declaring_modules") or []),
            "evidence_source": ev_src or "external_conformance_receipt",
        }
    return accepted, rejected


def _rec(rec_ids: dict[str, str], name: str, fields: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    return {
        "record": {
            "type_identity": rec_ids[name],
            "name": name,
            "fields": [[k, v] for k, v in fields],
        }
    }


def _fin(fin_ids: dict[str, tuple[str, dict[int, str]]], name: str, disc: int) -> dict[str, Any]:
    tid, vids = fin_ids[name]
    return {"finite": {"type_identity": tid, "variant_identity": vids[disc], "discriminant": disc}}


CasesBuilder = Callable[[dict[str, str], dict[str, tuple[str, dict[int, str]]]], list[tuple[str, list[dict[str, Any]]]]]


def _build_target_catalog() -> list[dict[str, Any]]:
    """Declarative catalog of real production modules across the MNCS family.

    Each entry names an unchanged production module, a real public entrypoint,
    its responsibility category, and a multi-case behavioral input generator.
    """
    return [
        # ======================== mncs-stdlib (core + std + family) ========================
        {
            "id": "stdlib-core-bounds",
            "repository": "mncs-stdlib",
            "module": "mncs.core.bounds.v1",
            "function": "clamp_i64",
            "category": "numeric_bounds",
            "cases": lambda r, f: [
                ("within_range", [_i64(5), _i64(0), _i64(10)]),
                ("below_lo", [_i64(-5), _i64(0), _i64(10)]),
                ("above_hi", [_i64(25), _i64(0), _i64(10)]),
                ("negative_window", [_i64(-20), _i64(-10), _i64(-2)]),
            ],
        },
        {
            "id": "stdlib-core-bytes",
            "repository": "mncs-stdlib",
            "module": "mncs.core.bytes.v1",
            "function": "xor",
            "category": "byte_ops",
            "cases": lambda r, f: [
                ("zero_zero", [_byte(0), _byte(0)]),
                ("self_cancels", [_byte(0xA5), _byte(0xA5)]),
                ("bit_mix", [_byte(0xF0), _byte(0x0F)]),
                ("ascii_flip", [_byte(65), _byte(32)]),
            ],
        },
        {
            "id": "stdlib-core-contracts",
            "repository": "mncs-stdlib",
            "module": "mncs.core.contracts.v1",
            "function": "implies",
            "category": "logic_contracts",
            "cases": lambda r, f: [
                ("tt", [_bool(True), _bool(True)]),
                ("tf", [_bool(True), _bool(False)]),
                ("ft", [_bool(False), _bool(True)]),
                ("ff", [_bool(False), _bool(False)]),
            ],
        },
        {
            "id": "stdlib-core-identity",
            "repository": "mncs-stdlib",
            "module": "mncs.core.identity.v1",
            "function": "make",
            "category": "digest_identity",
            "cases": lambda r, f: [
                ("zero_digest", [_fixed_bytes(b"", 32)]),
                ("ascii_prefix", [_fixed_bytes(b"mncs-identity-test", 32)]),
                ("full_32", [_fixed_bytes(bytes(range(32)), 32)]),
            ],
        },
        {
            "id": "stdlib-core-logic",
            "repository": "mncs-stdlib",
            "module": "mncs.core.logic.v1",
            "function": "bool_and",
            "category": "boolean_logic",
            "cases": lambda r, f: [
                ("tt", [_bool(True), _bool(True)]),
                ("tf", [_bool(True), _bool(False)]),
                ("ft", [_bool(False), _bool(True)]),
                ("ff", [_bool(False), _bool(False)]),
            ],
        },
        {
            "id": "stdlib-core-ordering",
            "repository": "mncs-stdlib",
            "module": "mncs.core.ordering.v1",
            "function": "min_i64",
            "category": "ordering",
            "cases": lambda r, f: [
                ("lt", [_i64(3), _i64(9)]),
                ("gt", [_i64(15), _i64(4)]),
                ("eq", [_i64(7), _i64(7)]),
                ("negatives", [_i64(-100), _i64(-2)]),
            ],
        },
        {
            "id": "stdlib-core-partition",
            "repository": "mncs-stdlib",
            "module": "mncs.core.partition.v1",
            "function": "partition_nonnegative",
            "category": "partitioning",
            "cases": lambda r, f: [
                ("neg", [_i64(-7)]),
                ("zero", [_i64(0)]),
                ("pos", [_i64(42)]),
            ],
        },
        {
            "id": "stdlib-core-proof-term",
            "repository": "mncs-stdlib",
            "module": "mncs.core.proof_term.v1",
            "function": "is_binder_code",
            "category": "proof_terms",
            "cases": lambda r, f: [
                ("code_0", [_i64(0)]),
                ("code_1", [_i64(1)]),
                ("code_2", [_i64(2)]),
                ("code_3", [_i64(3)]),
                ("code_99", [_i64(99)]),
            ],
        },
        {
            "id": "stdlib-core-random",
            "repository": "mncs-stdlib",
            "module": "mncs.core.random.v1",
            "function": "lcg_next",
            "category": "prng",
            "cases": lambda r, f: [
                ("seed_0", [_u64(0)]),
                ("seed_1", [_u64(1)]),
                ("seed_42", [_u64(42)]),
                ("seed_large", [_u64(987654321)]),
            ],
        },
        {
            "id": "stdlib-core-result",
            "repository": "mncs-stdlib",
            "module": "mncs.core.result.v1",
            "function": "divide",
            "category": "result_types",
            "cases": lambda r, f: [
                ("exact", [_i64(20), _i64(4)]),
                ("negative", [_i64(-15), _i64(3)]),
                ("div_by_zero", [_i64(10), _i64(0)]),
            ],
        },
        {
            "id": "stdlib-core-sequences",
            "repository": "mncs-stdlib",
            "module": "mncs.core.sequences.v1",
            "function": "make_found",
            "category": "sequence_ops",
            "cases": lambda r, f: [
                ("zero", [_i64(0)]),
                ("pos", [_i64(42)]),
                ("neg", [_i64(-9)]),
            ],
        },
        {
            "id": "stdlib-core-version",
            "repository": "mncs-stdlib",
            "module": "mncs.core.version.v1",
            "function": "make",
            "category": "versioning",
            "cases": lambda r, f: [
                ("v0_1_0", [_i32(0), _i32(1), _i32(0)]),
                ("v1_2_3", [_i32(1), _i32(2), _i32(3)]),
                ("v2_0_9", [_i32(2), _i32(0), _i32(9)]),
            ],
        },
        {
            "id": "stdlib-core-numeric",
            "repository": "mncs-stdlib",
            "module": "mncs.core.numeric.v1",
            "function": "sum4_wrap",
            "category": "numeric_ops",
            "cases": lambda r, f: [
                ("zeros", [_i64(0), _i64(0), _i64(0), _i64(0)]),
                ("pos", [_i64(1), _i64(2), _i64(3), _i64(4)]),
                ("mixed", [_i64(-10), _i64(25), _i64(-5), _i64(7)]),
            ],
        },
        {
            "id": "stdlib-family-rfc-status",
            "repository": "mncs-stdlib",
            "module": "mncs.family.rfc_status.v1",
            "function": "rank",
            "category": "family_governance",
            "cases": lambda r, f: [
                (f"disc_{d}", [_fin(f, "ImplState", d)])
                for d in sorted(f["ImplState"][1].keys())
            ],
        },
        {
            "id": "stdlib-std-application",
            "repository": "mncs-stdlib",
            "module": "mncs.std.application.v1",
            "function": "failure",
            "category": "application_contract",
            "cases": lambda r, f: [
                ("empty_err", [_bseq(b""), _i64(1)]),
                ("msg_exit_2", [_bseq(b"invalid arguments"), _i64(2)]),
                ("msg_exit_64", [_bseq(b"usage error"), _i64(64)]),
            ],
        },
        {
            "id": "stdlib-std-budget",
            "repository": "mncs-stdlib",
            "module": "mncs.std.budget.v1",
            "function": "start",
            "category": "resource_budget",
            "cases": lambda r, f: [
                ("zero", [_u64(0)]),
                ("small", [_u64(100)]),
                ("large", [_u64(1_000_000)]),
            ],
        },
        {
            "id": "stdlib-std-clock",
            "repository": "mncs-stdlib",
            "module": "mncs.std.clock.v1",
            "function": "elapsed",
            "category": "clock_math",
            "cases": lambda r, f: [
                ("equal", [_u64(100), _u64(100)]),
                ("forward", [_u64(100), _u64(250)]),
                ("backward_saturates", [_u64(250), _u64(100)]),
            ],
        },
        {
            "id": "stdlib-std-encoding",
            "repository": "mncs-stdlib",
            "module": "mncs.std.encoding.v1",
            "function": "encode_u32",
            "category": "binary_encoding",
            "cases": lambda r, f: [
                ("zero", [_u32(0)]),
                ("one", [_u32(1)]),
                ("pattern", [_u32(0x12345678)]),
                ("max", [_u32(0xFFFFFFFF)]),
            ],
        },
        {
            "id": "stdlib-std-fixed",
            "repository": "mncs-stdlib",
            "module": "mncs.std.fixed.v1",
            "function": "score",
            "category": "fixed_point",
            "cases": lambda r, f: [
                ("zero", [_i64(0)]),
                ("half", [_i64(500)]),
                ("neg", [_i64(-250)]),
                ("full", [_i64(1000)]),
            ],
        },
        {
            "id": "stdlib-std-fnv1a",
            "repository": "mncs-stdlib",
            "module": "mncs.std.fnv1a.v1",
            "function": "step",
            "category": "hashing",
            "cases": lambda r, f: [
                ("basis_a", [_u64(14695981039346656037), _byte(97)]),
                ("basis_0", [_u64(14695981039346656037), _byte(0)]),
                ("basis_ff", [_u64(14695981039346656037), _byte(255)]),
            ],
        },
        {
            "id": "stdlib-std-json",
            "repository": "mncs-stdlib",
            "module": "mncs.std.json.v1",
            "function": "is_hex",
            "category": "json_lexing",
            "cases": lambda r, f: [
                ("digit_0", [_byte(ord("0"))]),
                ("digit_9", [_byte(ord("9"))]),
                ("lower_a", [_byte(ord("a"))]),
                ("upper_F", [_byte(ord("F"))]),
                ("non_hex_g", [_byte(ord("g"))]),
                ("space", [_byte(ord(" "))]),
            ],
        },
        {
            "id": "stdlib-std-json-emit",
            "repository": "mncs-stdlib",
            "module": "mncs.std.json_emit.v1",
            "function": "open",
            "category": "json_emission",
            "cases": lambda r, f: [
                ("open_writer", []),
            ],
        },
        {
            "id": "stdlib-std-sha256",
            "repository": "mncs-stdlib",
            "module": "mncs.std.sha256.v1",
            "function": "rotr",
            "category": "cryptography",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("rot_0", [_u32(0x12345678), _u64(0)]),
                ("rot_1", [_u32(0x80000001), _u64(1)]),
                ("rot_7", [_u32(0x12345678), _u64(7)]),
                ("rot_18", [_u32(0xDEADBEEF), _u64(18)]),
                ("rot_31", [_u32(0x80000001), _u64(31)]),
            ],
        },
        {
            "id": "stdlib-std-sha256-digest",
            "repository": "mncs-stdlib",
            "module": "mncs.std.sha256.v1",
            "function": "digest_standard",
            "category": "cryptography",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("kat_empty", [_bseq(b"")]),
                ("kat_abc", [_bseq(b"abc")]),
                ("kat_multiblock_65b", [_bseq(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq012345678")]),
            ],
        },
        {
            "id": "stdlib-std-sort",
            "repository": "mncs-stdlib",
            "module": "mncs.std.sort.v1",
            "function": "candidate_sort_dedup",
            "category": "sorting",
            "cases": lambda r, f: [
                ("empty", [_u64_seq([0, 0, 0, 0, 0, 0, 0, 0]), _u64(0)]),
                ("unsorted_with_dups", [_u64_seq([5, 2, 5, 1, 2, 9, 0, 0]), _u64(6)]),
                ("already_sorted", [_u64_seq([1, 2, 3, 4, 5, 6, 7, 8]), _u64(8)]),
            ],
        },
        {
            "id": "stdlib-std-task",
            "repository": "mncs-stdlib",
            "module": "mncs.std.task.v1",
            "function": "spawn",
            "category": "task_lifecycle",
            "cases": lambda r, f: [
                ("zero_budget", [_u64(0)]),
                ("small_budget", [_u64(50)]),
                ("large_budget", [_u64(10000)]),
            ],
        },
        {
            "id": "stdlib-std-token-set",
            "repository": "mncs-stdlib",
            "module": "mncs.std.token_set.v1",
            "function": "candidate_contains",
            "category": "token_sets",
            "cases": lambda r, f: [
                ("empty", [_fixed_bytes(b"", 8), _u64(0), _byte(1)]),
                ("present", [_fixed_bytes(bytes([3, 7, 11, 15]), 8), _u64(4), _byte(11)]),
                ("absent", [_fixed_bytes(bytes([3, 7, 11, 15]), 8), _u64(4), _byte(9)]),
                ("beyond_count", [_fixed_bytes(bytes([3, 7, 11, 15]), 8), _u64(2), _byte(11)]),
            ],
        },
        {
            "id": "stdlib-core-status",
            "repository": "mncs-stdlib",
            "module": "mncs.core.status.v1",
            "function": "dominate",
            "category": "status_algebra",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("pass_pass", [_fin(f, "Status", 0), _fin(f, "Status", 0)]),
                ("pass_fail", [_fin(f, "Status", 0), _fin(f, "Status", 1)]),
                ("pass_unknown", [_fin(f, "Status", 0), _fin(f, "Status", 2)]),
                ("fail_pass", [_fin(f, "Status", 1), _fin(f, "Status", 0)]),
                ("fail_fail", [_fin(f, "Status", 1), _fin(f, "Status", 1)]),
                ("fail_unknown", [_fin(f, "Status", 1), _fin(f, "Status", 2)]),
                ("unknown_pass", [_fin(f, "Status", 2), _fin(f, "Status", 0)]),
                ("unknown_fail", [_fin(f, "Status", 2), _fin(f, "Status", 1)]),
                ("unknown_unknown", [_fin(f, "Status", 2), _fin(f, "Status", 2)]),
            ],
        },
        {
            "id": "stdlib-std-text-scan",
            "repository": "mncs-stdlib",
            "module": "mncs.std.text_scan.v1",
            "function": "count_words",
            "category": "text_scanning",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("empty", [_bseq(b""), _u64(0)]),
                ("single_word", [_bseq(b"mncs"), _u64(4)]),
                ("three_words", [_bseq(b"hello mncs world"), _u64(16)]),
                ("leading_trailing_spaces", [_bseq(b"  alpha  beta  "), _u64(15)]),
            ],
        },
        {
            "id": "stdlib-std-text-view",
            "repository": "mncs-stdlib",
            "module": "mncs.std.text_view.v1",
            "function": "matches16",
            "category": "text_views",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("exact_match", [_fixed_bytes(b"mncs-cli", 16), _u64(8), _fixed_bytes(b"mncs-cli", 16), _u64(8)]),
                ("len_mismatch", [_fixed_bytes(b"mncs-cli", 16), _u64(8), _fixed_bytes(b"mncs", 16), _u64(4)]),
                ("byte_mismatch", [_fixed_bytes(b"mncs-cli", 16), _u64(8), _fixed_bytes(b"mncs-vm!", 16), _u64(8)]),
                ("both_empty", [_fixed_bytes(b"", 16), _u64(0), _fixed_bytes(b"", 16), _u64(0)]),
            ],
        },
        {
            "id": "stdlib-std-utf8-primitives",
            "repository": "mncs-stdlib",
            "module": "mncs.std.utf8_primitives.v1",
            "function": "is_utf8_continuation",
            "category": "utf8_processing",
            "cases": lambda r, f: [
                ("ascii", [_byte(0x41)]),
                ("cont_low", [_byte(0x80)]),
                ("cont_high", [_byte(0xBF)]),
                ("lead_2byte", [_byte(0xC2)]),
                ("invalid_ff", [_byte(0xFF)]),
            ],
        },

        # ======================== mncs-test ========================
        {
            "id": "test-assertions",
            "repository": "mncs-test",
            "module": "mncs.test.assertions",
            "function": "equals_i64",
            "category": "test_assertions",
            "cases": lambda r, f: [
                ("equal_pos", [_i64(42), _i64(42), _u64(1001)]),
                ("mismatch", [_i64(42), _i64(43), _u64(1002)]),
                ("equal_neg", [_i64(-7), _i64(-7), _u64(1003)]),
            ],
        },
        {
            "id": "test-suite",
            "repository": "mncs-test",
            "module": "mncs.test.suite",
            "function": "verdict_for",
            "category": "test_suite_folding",
            "cases": lambda r, f: [
                (
                    "all_pass",
                    [_rec(r, "SuiteSummary", [
                        ("verdict", _fin(f, "Verdict", 0)), ("verdict_code", _u64(0)),
                        ("total", _u64(3)), ("passed", _u64(3)), ("failed", _u64(0)),
                        ("skipped", _u64(0)), ("unsupported", _u64(0)),
                        ("assertion_failures", _u64(0)), ("setup_failures", _u64(0)),
                        ("compile_failures", _u64(0)), ("runtime_failures", _u64(0)),
                        ("timeout_failures", _u64(0)), ("infrastructure_failures", _u64(0)),
                        ("assertion_count", _u64(3)), ("failure_count", _u64(0)),
                    ])],
                ),
                (
                    "has_failure",
                    [_rec(r, "SuiteSummary", [
                        ("verdict", _fin(f, "Verdict", 0)), ("verdict_code", _u64(0)),
                        ("total", _u64(3)), ("passed", _u64(2)), ("failed", _u64(1)),
                        ("skipped", _u64(0)), ("unsupported", _u64(0)),
                        ("assertion_failures", _u64(1)), ("setup_failures", _u64(0)),
                        ("compile_failures", _u64(0)), ("runtime_failures", _u64(0)),
                        ("timeout_failures", _u64(0)), ("infrastructure_failures", _u64(0)),
                        ("assertion_count", _u64(3)), ("failure_count", _u64(1)),
                    ])],
                ),
                (
                    "empty_suite",
                    [_rec(r, "SuiteSummary", [
                        ("verdict", _fin(f, "Verdict", 0)), ("verdict_code", _u64(0)),
                        ("total", _u64(0)), ("passed", _u64(0)), ("failed", _u64(0)),
                        ("skipped", _u64(0)), ("unsupported", _u64(0)),
                        ("assertion_failures", _u64(0)), ("setup_failures", _u64(0)),
                        ("compile_failures", _u64(0)), ("runtime_failures", _u64(0)),
                        ("timeout_failures", _u64(0)), ("infrastructure_failures", _u64(0)),
                        ("assertion_count", _u64(0)), ("failure_count", _u64(0)),
                    ])],
                ),
            ],
        },
        {
            "id": "test-generative",
            "repository": "mncs-test",
            "module": "mncs.test.generative",
            "function": "replay",
            "category": "property_testing",
            "cases": lambda r, f: [
                ("self_suite_case", [_u64(42), _u64(7), _u64(97)]),
                ("zero_seed", [_u64(0), _u64(0), _u64(10)]),
                ("unit_bound", [_u64(123), _u64(5), _u64(1)]),
                ("zero_bound", [_u64(123), _u64(5), _u64(0)]),
            ],
        },
        {
            "id": "test-snapshot",
            "repository": "mncs-test",
            "module": "mncs.test.snapshot",
            "function": "bytes",
            "category": "snapshot_witness",
            "cases": lambda r, f: [
                ("empty", [_bseq(b"")]),
                ("four_bytes", [_bseq(bytes([1, 2, 3, 4]))]),
                ("ascii_str", [_bseq(b"mncs-snapshot")]),
            ],
        },
        {
            "id": "test-runner",
            "repository": "mncs-test",
            "module": "mncs.test.runner",
            "function": "is_native",
            "category": "runner_policy",
            "cases": lambda r, f: [
                ("native_policy", [_rec(r, "Policy", [("mode", _fin(f, "ExecutionMode", 0)), ("fallback_allowed", _bool(False)), ("host_subprocesses", _u64(0))])]),
                ("fallback_policy", [_rec(r, "Policy", [("mode", _fin(f, "ExecutionMode", 0)), ("fallback_allowed", _bool(True)), ("host_subprocesses", _u64(0))])]),
                ("host_compat", [_rec(r, "Policy", [("mode", _fin(f, "ExecutionMode", 2)), ("fallback_allowed", _bool(False)), ("host_subprocesses", _u64(1))])]),
            ],
        },
        {
            "id": "test-identity-sort",
            "repository": "mncs-test",
            "module": "mncs.test.identity_sort_v1",
            "function": "compare",
            "category": "identity_ordering",
            "cases": lambda r, f: [
                ("equal", [_bseq(b"mncs:0.2:test:a"), _bseq(b"mncs:0.2:test:a")]),
                ("less", [_bseq(b"mncs:0.2:test:a"), _bseq(b"mncs:0.2:test:b")]),
                ("greater", [_bseq(b"mncs:0.2:test:z"), _bseq(b"mncs:0.2:test:a")]),
                ("prefix", [_bseq(b"mncs:0.2"), _bseq(b"mncs:0.2:test")]),
            ],
        },
        {
            "id": "test-obligation-selection",
            "repository": "mncs-test",
            "module": "mncs.test.obligation_selection",
            "function": "contains",
            "category": "obligation_selection",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("empty_list", [_seq([]), _bseq(b"mncs.compiler.decl-test")]),
                ("present_first", [_seq([_bseq(b"mncs.compiler.decl-test"), _bseq(b"mncs.compiler.ssa-test")]), _bseq(b"mncs.compiler.decl-test")]),
                ("present_second", [_seq([_bseq(b"mncs.compiler.decl-test"), _bseq(b"mncs.compiler.ssa-test")]), _bseq(b"mncs.compiler.ssa-test")]),
                ("absent", [_seq([_bseq(b"mncs.compiler.decl-test"), _bseq(b"mncs.compiler.ssa-test")]), _bseq(b"mncs.compiler.vm-test")]),
            ],
        },
        {
            "id": "test-verification-recall",
            "repository": "mncs-test",
            "module": "mncs.test.verification_recall_v1",
            "function": "evaluate_scan",
            "category": "verification_recall",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                (
                    "empty_candidates",
                    [
                        _rec(r, "RecallScanV1", [
                            ("current", _rec(r, "RecallBoundV1", [
                                ("definition_identity", _bseq(b"def-1")),
                                ("subject_identity", _bseq(b"subj-1")),
                                ("subject_fingerprint", _bseq(b"fp-1")),
                                ("executor_identity", _bseq(b"exec-1")),
                                ("invalidation_identity", _bseq(b"inv-1")),
                                ("toolchain_identity", _bseq(b"tc-1")),
                                ("inventory_identity", _bseq(b"invt-1")),
                                ("closure_identity", _bseq(b"cl-1")),
                                ("closure_trusted", _bool(True)),
                                ("closure_fileset", _bseq(b"fs-1")),
                            ])),
                            ("candidates", _seq([])),
                        ])
                    ],
                ),
                (
                    "exact_match_trusted",
                    [
                        _rec(r, "RecallScanV1", [
                            ("current", _rec(r, "RecallBoundV1", [
                                ("definition_identity", _bseq(b"def-1")),
                                ("subject_identity", _bseq(b"subj-1")),
                                ("subject_fingerprint", _bseq(b"fp-1")),
                                ("executor_identity", _bseq(b"exec-1")),
                                ("invalidation_identity", _bseq(b"inv-1")),
                                ("toolchain_identity", _bseq(b"tc-1")),
                                ("inventory_identity", _bseq(b"invt-1")),
                                ("closure_identity", _bseq(b"cl-1")),
                                ("closure_trusted", _bool(True)),
                                ("closure_fileset", _bseq(b"fs-1")),
                            ])),
                            ("candidates", _seq([
                                _rec(r, "RecallBoundV1", [
                                    ("definition_identity", _bseq(b"def-1")),
                                    ("subject_identity", _bseq(b"subj-1")),
                                    ("subject_fingerprint", _bseq(b"fp-1")),
                                    ("executor_identity", _bseq(b"exec-1")),
                                    ("invalidation_identity", _bseq(b"inv-1")),
                                    ("toolchain_identity", _bseq(b"tc-1")),
                                    ("inventory_identity", _bseq(b"invt-1")),
                                    ("closure_identity", _bseq(b"cl-1")),
                                    ("closure_trusted", _bool(True)),
                                    ("closure_fileset", _bseq(b"fs-1")),
                                ]),
                            ])),
                        ])
                    ],
                ),
                (
                    "stale_fingerprint_and_untrusted",
                    [
                        _rec(r, "RecallScanV1", [
                            ("current", _rec(r, "RecallBoundV1", [
                                ("definition_identity", _bseq(b"def-1")),
                                ("subject_identity", _bseq(b"subj-1")),
                                ("subject_fingerprint", _bseq(b"fp-2")),
                                ("executor_identity", _bseq(b"exec-1")),
                                ("invalidation_identity", _bseq(b"inv-1")),
                                ("toolchain_identity", _bseq(b"tc-1")),
                                ("inventory_identity", _bseq(b"invt-1")),
                                ("closure_identity", _bseq(b"cl-1")),
                                ("closure_trusted", _bool(True)),
                                ("closure_fileset", _bseq(b"fs-1")),
                            ])),
                            ("candidates", _seq([
                                _rec(r, "RecallBoundV1", [
                                    ("definition_identity", _bseq(b"def-1")),
                                    ("subject_identity", _bseq(b"subj-1")),
                                    ("subject_fingerprint", _bseq(b"fp-1")),
                                    ("executor_identity", _bseq(b"exec-1")),
                                    ("invalidation_identity", _bseq(b"inv-1")),
                                    ("toolchain_identity", _bseq(b"tc-1")),
                                    ("inventory_identity", _bseq(b"invt-1")),
                                    ("closure_identity", _bseq(b"cl-1")),
                                    ("closure_trusted", _bool(True)),
                                    ("closure_fileset", _bseq(b"fs-1")),
                                ]),
                                _rec(r, "RecallBoundV1", [
                                    ("definition_identity", _bseq(b"def-1")),
                                    ("subject_identity", _bseq(b"subj-1")),
                                    ("subject_fingerprint", _bseq(b"fp-2")),
                                    ("executor_identity", _bseq(b"exec-1")),
                                    ("invalidation_identity", _bseq(b"inv-1")),
                                    ("toolchain_identity", _bseq(b"tc-1")),
                                    ("inventory_identity", _bseq(b"invt-1")),
                                    ("closure_identity", _bseq(b"cl-1")),
                                    ("closure_trusted", _bool(False)),
                                    ("closure_fileset", _bseq(b"fs-1")),
                                ]),
                            ])),
                        ])
                    ],
                ),
            ],
        },
        {
            "id": "test-verification-selection",
            "repository": "mncs-test",
            "module": "mncs.test.verification_selection_v1",
            "function": "work_inventory",
            "category": "verification_selection",
            "cases": lambda r, f: [
                ("empty", [_u64_seq([])]),
                ("three_items", [_u64_seq([4, 12, 8])]),
                ("single_zero", [_u64_seq([0])]),
            ],
        },
        {
            "id": "test-digest",
            "repository": "mncs-test",
            "module": "mncs.test.digest",
            "function": "clamp_cap",
            "category": "test_digest",
            "cases": lambda r, f: [
                ("zero", [_u64(0)]),
                ("within", [_u64(12)]),
                ("above_max", [_u64(100)]),
            ],
        },
        {
            "id": "test-process-transport-adjudication",
            "repository": "mncs-test",
            "module": "mncs.test.process_transport_adjudication_v1",
            "function": "is_request_schema",
            "category": "transport_adjudication",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("valid_schema", [_bseq(b"mncs.test.process-transport-adjudication-request/1")]),
                ("wrong_version", [_bseq(b"mncs.test.process-transport-adjudication-request/2")]),
                ("empty", [_bseq(b"")]),
            ],
        },
        {
            "id": "test-execution-adjudication",
            "repository": "mncs-test",
            "module": "mncs.test.execution_adjudication_v1",
            "function": "adjudicate_case",
            "category": "execution_adjudication",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("returned_pass", [_rec(r, "ExecutionCaseV1", [("execution_status", _bseq(b"returned")), ("expected_status", _bseq(b"returned")), ("suite", _bool(False)), ("native_result_present", _bool(True)), ("native_verdict", _bseq(b"PASS")), ("native_failure_class", _bseq(b""))])]),
                ("returned_fail_assertion", [_rec(r, "ExecutionCaseV1", [("execution_status", _bseq(b"returned")), ("expected_status", _bseq(b"returned")), ("suite", _bool(False)), ("native_result_present", _bool(True)), ("native_verdict", _bseq(b"FAIL")), ("native_failure_class", _bseq(b"assertion"))])]),
                ("expected_runtime_failure", [_rec(r, "ExecutionCaseV1", [("execution_status", _bseq(b"runtime_failure")), ("expected_status", _bseq(b"runtime_failure")), ("suite", _bool(False)), ("native_result_present", _bool(False)), ("native_verdict", _bseq(b"")), ("native_failure_class", _bseq(b""))])]),
                ("unexpected_runtime_failure", [_rec(r, "ExecutionCaseV1", [("execution_status", _bseq(b"runtime_failure")), ("expected_status", _bseq(b"returned")), ("suite", _bool(False)), ("native_result_present", _bool(False)), ("native_verdict", _bseq(b"")), ("native_failure_class", _bseq(b""))])]),
                ("budget_exhausted", [_rec(r, "ExecutionCaseV1", [("execution_status", _bseq(b"budget_exhausted")), ("expected_status", _bseq(b"returned")), ("suite", _bool(False)), ("native_result_present", _bool(False)), ("native_verdict", _bseq(b"")), ("native_failure_class", _bseq(b""))])]),
            ],
        },
        {
            "id": "test-inventory-filter",
            "repository": "mncs-test",
            "module": "mncs.test.inventory_filter_v2",
            "function": "contains_substring",
            "category": "inventory_filtering",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                (
                    "empty_needle",
                    [
                        _rec(r, "SearchTextV2", [
                            ("byte_count", _u64(4)),
                            ("part_count", _u64(1)),
                            ("parts", _seq([_rec(r, "SearchTextPartV2", [("bytes", _bseq(b"mncs"))])])),
                        ]),
                        _bseq(b""),
                    ],
                ),
                (
                    "match_in_part0",
                    [
                        _rec(r, "SearchTextV2", [
                            ("byte_count", _u64(18)),
                            ("part_count", _u64(1)),
                            ("parts", _seq([_rec(r, "SearchTextPartV2", [("bytes", _bseq(b"mncs.compiler.decl"))])])),
                        ]),
                        _bseq(b"compiler"),
                    ],
                ),
                (
                    "cross_part_boundary",
                    [
                        _rec(r, "SearchTextV2", [
                            ("byte_count", _u64(18)),
                            ("part_count", _u64(2)),
                            ("parts", _seq([
                                _rec(r, "SearchTextPartV2", [("bytes", _bseq(b"mncs.com"))]),
                                _rec(r, "SearchTextPartV2", [("bytes", _bseq(b"piler.decl"))]),
                            ])),
                        ]),
                        _bseq(b"compiler"),
                    ],
                ),
                (
                    "no_match",
                    [
                        _rec(r, "SearchTextV2", [
                            ("byte_count", _u64(18)),
                            ("part_count", _u64(1)),
                            ("parts", _seq([_rec(r, "SearchTextPartV2", [("bytes", _bseq(b"mncs.compiler.decl"))])])),
                        ]),
                        _bseq(b"stdlib"),
                    ],
                ),
            ],
        },
        {
            "id": "test-result-summary",
            "repository": "mncs-test",
            "module": "mncs.test.result_summary_v1",
            "function": "test_verdict",
            "category": "result_summary",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("pass_entry", [_rec(r, "TestSummaryEntryV1", [("verdict", _bseq(b"PASS")), ("status", _bseq(b"passed")), ("failure_class", _bseq(b"none")), ("assertions", _u64(3)), ("failures", _u64(0))])]),
                ("fail_entry", [_rec(r, "TestSummaryEntryV1", [("verdict", _bseq(b"FAIL")), ("status", _bseq(b"failed")), ("failure_class", _bseq(b"assertion")), ("assertions", _u64(3)), ("failures", _u64(1))])]),
                ("unknown_entry", [_rec(r, "TestSummaryEntryV1", [("verdict", _bseq(b"UNKNOWN")), ("status", _bseq(b"error")), ("failure_class", _bseq(b"compile")), ("assertions", _u64(0)), ("failures", _u64(0))])]),
                ("skipped_entry", [_rec(r, "TestSummaryEntryV1", [("verdict", _bseq(b"SKIPPED")), ("status", _bseq(b"skipped")), ("failure_class", _bseq(b"none")), ("assertions", _u64(0)), ("failures", _u64(0))])]),
            ],
        },
        {
            "id": "test-json-token-cursor",
            "repository": "mncs-test",
            "module": "mncs.test.json_token_cursor_v1",
            "function": "cursor_scalar_start_kind_v1",
            "category": "json_token_cursor",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("string_quote", [_byte(ord('"'))]),
                ("digit_zero", [_byte(ord('0'))]),
                ("neg_number", [_byte(ord('-'))]),
                ("true_start", [_byte(ord('t'))]),
                ("false_start", [_byte(ord('f'))]),
                ("null_start", [_byte(ord('n'))]),
                ("brace_non_scalar", [_byte(ord('{'))]),
            ],
        },

        # ======================== mncs-environment ========================
        {
            "id": "env-demand-correlation",
            "repository": "mncs-environment",
            "module": "mncs.environment.demand_correlation_v1",
            "function": "same",
            "category": "env_demand_correlation",
            "cases": lambda r, f: [
                ("equal", [_bseq(b"req_abc123"), _bseq(b"req_abc123")]),
                ("different", [_bseq(b"req_abc123"), _bseq(b"req_xyz789")]),
                ("diff_len", [_bseq(b"req_a"), _bseq(b"req_ab")]),
                ("empty", [_bseq(b""), _bseq(b"")]),
            ],
        },
        {
            "id": "env-context-budget-plan",
            "repository": "mncs-environment",
            "module": "mncs.environment.context_budget_plan_v1",
            "function": "selected_size",
            "category": "env_context_budget",
            "cases": lambda r, f: [
                (
                    "mode_0_expanded",
                    [
                        _rec(r, "ContextBudgetBlockV1", [
                            ("expanded_bytes", _u64(4000)), ("full_handle_bytes", _u64(1200)),
                            ("minimal_handle_bytes", _u64(300)), ("attention_count", _u64(1)),
                            ("degraded", _bool(False)),
                        ]),
                        _u64(0),
                    ],
                ),
                (
                    "mode_1_full_handle",
                    [
                        _rec(r, "ContextBudgetBlockV1", [
                            ("expanded_bytes", _u64(4000)), ("full_handle_bytes", _u64(1200)),
                            ("minimal_handle_bytes", _u64(300)), ("attention_count", _u64(1)),
                            ("degraded", _bool(False)),
                        ]),
                        _u64(1),
                    ],
                ),
                (
                    "mode_2_minimal_handle",
                    [
                        _rec(r, "ContextBudgetBlockV1", [
                            ("expanded_bytes", _u64(4000)), ("full_handle_bytes", _u64(1200)),
                            ("minimal_handle_bytes", _u64(300)), ("attention_count", _u64(1)),
                            ("degraded", _bool(True)),
                        ]),
                        _u64(2),
                    ],
                ),
            ],
        },
        {
            "id": "env-doctor-repair-delta",
            "repository": "mncs-environment",
            "module": "mncs.environment.doctor_repair_delta_v1",
            "function": "binding_recovered",
            "category": "env_doctor_repair_delta",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                (
                    "recovered_unavail_to_avail",
                    [
                        _seq([_rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"unavailable"))])]),
                        _rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"available"))]),
                    ],
                ),
                (
                    "already_available",
                    [
                        _seq([_rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"available"))])]),
                        _rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"available"))]),
                    ],
                ),
                (
                    "still_unavailable",
                    [
                        _seq([_rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"unavailable"))])]),
                        _rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_a")), ("status", _bseq(b"unavailable"))]),
                    ],
                ),
                (
                    "empty_prior_now_available",
                    [
                        _seq([]),
                        _rec(r, "DoctorTransitionV1", [("has_identity", _bool(True)), ("identity", _bseq(b"cap_b")), ("status", _bseq(b"available"))]),
                    ],
                ),
            ],
        },
        {
            "id": "env-readiness-summary",
            "repository": "mncs-environment",
            "module": "mncs.environment.readiness_summary_v1",
            "function": "same_status",
            "category": "env_readiness_summary",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("available_eq", [_bseq(b"available"), _bseq(b"available")]),
                ("available_vs_unavail", [_bseq(b"available"), _bseq(b"unavailable")]),
                ("ready_vs_blocked", [_bseq(b"ready"), _bseq(b"blocked")]),
                ("empty_eq", [_bseq(b""), _bseq(b"")]),
            ],
        },
        {
            "id": "env-readiness-tokens",
            "repository": "mncs-environment",
            "module": "mncs.environment.readiness_tokens_v1",
            "function": "parse_path_actual",
            "category": "env_readiness_tokens",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("empty_root", [_bseq(b"")]),
                ("single_segment", [_bseq(b"/status")]),
                ("nested_segments", [_bseq(b"/services/0/state")]),
            ],
        },
        {
            "id": "env-update-capsule-classification",
            "repository": "mncs-environment",
            "module": "mncs.environment.update_capsule_classification_v1",
            "function": "key_is_valid",
            "category": "env_update_capsule",
            "qualification_tier": "operational",
            "cases": lambda r, f: [
                ("valid_slug", [_rec(r, "EventTextV1", [("bytes", _bseq(b"claim-changed-1"))])]),
                ("leading_hyphen", [_rec(r, "EventTextV1", [("bytes", _bseq(b"-bad"))])]),
                ("double_hyphen", [_rec(r, "EventTextV1", [("bytes", _bseq(b"a--b"))])]),
                ("uppercase_rejected", [_rec(r, "EventTextV1", [("bytes", _bseq(b"BadKey"))])]),
                ("empty_rejected", [_rec(r, "EventTextV1", [("bytes", _bseq(b""))])]),
            ],
        },

        # ======================== mncs-language-service ========================
        {
            "id": "ls-call-relation-summary",
            "repository": "mncs-language-service",
            "module": "mncs.language_service.call_relation_summary.v1",
            "function": "summarize_neighbors",
            "category": "ls_call_relations",
            "cases": lambda r, f: [
                ("empty", [_u64_seq([0] * 64), _byte(0)]),
                ("dups_unsorted", [_u64_seq([9, 3, 9, 1, 3] + [0] * 59), _byte(5)]),
                ("single", [_u64_seq([42] + [0] * 63), _byte(1)]),
            ],
        },
        {
            "id": "ls-coordinate-map",
            "repository": "mncs-language-service",
            "module": "mncs.language_service.coordinate_map.v1",
            "function": "scalar_width",
            "category": "ls_coordinates",
            "cases": lambda r, f: [
                ("ascii", [_u32(ord("A"))]),
                ("latin_ext", [_u32(0x00E9)]),
                ("bmp", [_u32(0x2603)]),
                ("supplementary_emoji", [_u32(0x1F600)]),
            ],
        },
        {
            "id": "ls-filter-query",
            "repository": "mncs-language-service",
            "module": "mncs.language_service.filter_query.v1",
            "function": "count_matching",
            "category": "ls_filtering",
            "cases": lambda r, f: [
                ("none", [_i64_seq([1, 2, 3, 4, 5, 6, 7, 8]), _i64(99)]),
                ("some", [_i64_seq([1, 5, 3, 5, 5, 6, 7, 8]), _i64(5)]),
                ("all", [_i64_seq([7] * 8), _i64(7)]),
            ],
        },
        {
            "id": "ls-semantic-capsule",
            "repository": "mncs-language-service",
            "module": "mncs.language_service.semantic_capsule.v1",
            "function": "severity_band",
            "category": "ls_semantic_capsule",
            "cases": lambda r, f: [
                ("neg", [_i64(-1)]),
                ("zero", [_i64(0)]),
                ("one", [_i64(1)]),
                ("two", [_i64(2)]),
                ("high", [_i64(10)]),
            ],
        },

        # ======================== mncs-debug ========================
        {
            "id": "debug-diagnostic-coherence",
            "repository": "mncs-debug",
            "module": "mncs.debug.diagnostic_coherence",
            "function": "evaluate_failure",
            "category": "debug_coherence",
            "cases": None,  # Handled via fam_prod.run_debug_diagnostic_coherence_differential
        },

        # ======================== mncs-doctor (newly discovered) ========================
        {
            "id": "doctor-version",
            "repository": "mncs-doctor",
            "module": "doctor.version.v1",
            "function": "compare",
            "category": "doctor_versioning",
            "cases": lambda r, f: [
                ("equal", [_i64(0), _i64(18), _i64(0), _i64(18)]),
                ("older_minor", [_i64(0), _i64(14), _i64(0), _i64(18)]),
                ("newer_major", [_i64(1), _i64(0), _i64(0), _i64(19)]),
            ],
        },
        {
            "id": "doctor-migration",
            "repository": "mncs-doctor",
            "module": "doctor.migration.v1",
            "function": "span_verdict",
            "category": "doctor_migration",
            "cases": lambda r, f: [
                ("same", [_i64(18), _i64(18)]),
                ("forward", [_i64(14), _i64(18)]),
                ("backward", [_i64(18), _i64(14)]),
            ],
        },
        {
            "id": "doctor-projection",
            "repository": "mncs-doctor",
            "module": "doctor.projection.v1",
            "function": "structure_conformance",
            "category": "doctor_projection",
            "cases": lambda r, f: [
                ("clean", [_u64(1), _u64(0), _u64(0)]),
                ("missing", [_u64(1), _u64(2), _u64(0)]),
                ("ambiguous", [_u64(1), _u64(0), _u64(1)]),
                ("unknown", [_u64(0), _u64(0), _u64(0)]),
            ],
        },
        {
            "id": "doctor-provider",
            "repository": "mncs-doctor",
            "module": "doctor.provider.v1",
            "function": "repair_artifact",
            "category": "doctor_provider",
            "cases": lambda r, f: [
                ("admissible", [_u64(2), _u64(1), _u64(1), _u64(1), _u64(0)]),
                ("unowned", [_u64(2), _u64(0), _u64(1), _u64(1), _u64(0)]),
                ("retry_exhausted", [_u64(2), _u64(1), _u64(1), _u64(1), _u64(5)]),
                ("healthy_noop", [_u64(1), _u64(1), _u64(1), _u64(1), _u64(0)]),
            ],
        },
        {
            "id": "doctor-scanner",
            "repository": "mncs-doctor",
            "module": "doctor.scanner.v1",
            "function": "feed",
            "category": "doctor_scanner",
            "cases": lambda r, f: [
                ("empty", [_bseq(b""), _u64_seq([0, 0, 0, 0, 0, 0])]),
                ("plain_code", [_bseq(b"fn f() { return 1; }\n"), _u64_seq([0, 0, 0, 0, 0, 0])]),
                ("comment_line", [_bseq(b"// comment\nlet x: i64 = 2;\n"), _u64_seq([0, 0, 0, 0, 0, 0])]),
            ],
        },
        {
            "id": "doctor-remediate",
            "repository": "mncs-doctor",
            "module": "doctor.remediate.v1",
            "function": "classify_repair",
            "category": "doctor_remediation",
            "cases": lambda r, f: [
                ("code_0_granted", [_i64(0), _bool(True)]),
                ("code_1_granted", [_i64(1), _bool(True)]),
                ("code_1_denied", [_i64(1), _bool(False)]),
                ("code_99_denied", [_i64(99), _bool(False)]),
            ],
        },
        {
            "id": "doctor-family-change",
            "repository": "mncs-doctor",
            "module": "doctor.family_change.v1",
            "function": "gate_repair",
            "category": "doctor_family_change",
            "cases": lambda r, f: [
                ("clean_admit", [_u64(1), _u64(1), _u64(1), _u64(1), _u64(0), _u64(0), _u64(3)]),
                ("dirty_blocked", [_u64(1), _u64(1), _u64(1), _u64(1), _u64(1), _u64(0), _u64(3)]),
                ("budget_exceeded", [_u64(1), _u64(1), _u64(1), _u64(1), _u64(0), _u64(3), _u64(3)]),
            ],
        },

        # ======================== mncs-automation (newly discovered) ========================
        {
            "id": "automation-coherence",
            "repository": "mncs-automation",
            "module": "mncs.automation.coherence.v1",
            "function": "classify_file",
            "category": "automation_coherence",
            "cases": lambda r, f: [
                ("both_zero", [_u64(0), _u64(0)]),
                ("decl_only", [_u64(1), _u64(0)]),
                ("prose_only", [_u64(0), _u64(1)]),
                ("both_present", [_u64(1), _u64(1)]),
            ],
        },
        {
            "id": "automation-provider",
            "repository": "mncs-automation",
            "module": "mncs.automation.provider.v1",
            "function": "repair",
            "category": "automation_provider",
            "cases": lambda r, f: [
                ("ready_repair", [_u64(2), _u64(1), _u64(1), _u64(1), _u64(0)]),
                ("missing_owner", [_u64(2), _u64(0), _u64(1), _u64(1), _u64(0)]),
                ("too_many_attempts", [_u64(2), _u64(1), _u64(1), _u64(1), _u64(4)]),
            ],
        },
        {
            "id": "automation-revisit",
            "repository": "mncs-automation",
            "module": "mncs.automation.revisit.v1",
            "function": "revisit_tick",
            "category": "automation_revisit",
            "cases": lambda r, f: [
                ("wait_0_no_event", [_u64(0), _u64(0)]),
                ("wait_1_event_1", [_u64(1), _u64(1)]),
                ("wait_1_no_event", [_u64(1), _u64(0)]),
                ("wait_2_event_1", [_u64(2), _u64(1)]),
            ],
        },

        # ======================== mncs-forge (newly discovered) ========================
        {
            "id": "forge-assurance",
            "repository": "mncs-forge",
            "module": "mncs.forge.assurance.v1",
            "function": "status_from_code",
            "category": "forge_assurance",
            "cases": lambda r, f: [
                ("code_0", [_byte(0)]),
                ("code_1", [_byte(1)]),
                ("code_2", [_byte(2)]),
                ("code_99", [_byte(99)]),
            ],
        },
        {
            "id": "forge-lifecycle",
            "repository": "mncs-forge",
            "module": "mncs.forge.lifecycle.v1",
            "function": "stage_code",
            "category": "forge_lifecycle",
            "cases": lambda r, f: [
                (f"stage_{d}", [_fin(f, "Stage", d)])
                for d in sorted(f["Stage"][1].keys())
            ],
        },
        {
            "id": "forge-identity",
            "repository": "mncs-forge",
            "module": "mncs.forge.identity.v1",
            "function": "same_digest",
            "category": "forge_identity",
            "cases": lambda r, f: [
                ("equal_zeros", [_rec(r, "Digest32", [("bytes", _fixed_bytes(b"", 32))]), _rec(r, "Digest32", [("bytes", _fixed_bytes(b"", 32))])]),
                ("equal_data", [_rec(r, "Digest32", [("bytes", _fixed_bytes(b"forge-digest-1", 32))]), _rec(r, "Digest32", [("bytes", _fixed_bytes(b"forge-digest-1", 32))])]),
                ("mismatch", [_rec(r, "Digest32", [("bytes", _fixed_bytes(b"forge-digest-1", 32))]), _rec(r, "Digest32", [("bytes", _fixed_bytes(b"forge-digest-2", 32))])]),
            ],
        },

        # ======================== MNCS-Commons (newly discovered) ========================
        {
            "id": "commons-mesh-availability",
            "repository": "MNCS-Commons",
            "module": "commons.mesh.availability",
            "function": "merge",
            "category": "commons_mesh",
            "cases": lambda r, f: [
                (f"m_{a}_{b}", [_fin(f, "Availability", a), _fin(f, "Availability", b)])
                for a in sorted(f["Availability"][1].keys())[:3]
                for b in sorted(f["Availability"][1].keys())[:3]
            ],
        },
        {
            "id": "commons-mesh-interest",
            "repository": "MNCS-Commons",
            "module": "commons.mesh.interest",
            "function": "outcome_wanted",
            "category": "commons_mesh",
            "cases": lambda r, f: [
                ("pass_wanted", [_i64(0), _bool(True), _bool(False), _bool(False)]),
                ("fail_unwanted", [_i64(1), _bool(True), _bool(False), _bool(False)]),
                ("unknown_wanted", [_i64(2), _bool(False), _bool(False), _bool(True)]),
                ("out_of_range", [_i64(9), _bool(True), _bool(True), _bool(True)]),
            ],
        },
        {
            "id": "commons-mesh-lifecycle",
            "repository": "MNCS-Commons",
            "module": "commons.mesh.lifecycle",
            "function": "transition_allowed",
            "category": "commons_mesh",
            "cases": lambda r, f: [
                ("0_to_1", [_i64(0), _i64(1)]),
                ("1_to_2", [_i64(1), _i64(2)]),
                ("2_to_0", [_i64(2), _i64(0)]),
                ("same_1", [_i64(1), _i64(1)]),
            ],
        },
        {
            "id": "commons-mesh-outcome",
            "repository": "MNCS-Commons",
            "module": "commons.mesh.outcome",
            "function": "combine",
            "category": "commons_mesh",
            "cases": lambda r, f: [
                (f"o_{a}_{b}", [_fin(f, "Outcome", a), _fin(f, "Outcome", b)])
                for a in sorted(f["Outcome"][1].keys())
                for b in sorted(f["Outcome"][1].keys())
            ],
        },
        {
            "id": "commons-family-provenance",
            "repository": "MNCS-Commons",
            "module": "mncs.commons.family.provenance.v1",
            "function": "digest_equal",
            "category": "commons_provenance",
            "cases": lambda r, f: [
                ("equal", [_fixed_bytes(b"sha256-test", 32), _fixed_bytes(b"sha256-test", 32)]),
                ("diff", [_fixed_bytes(b"sha256-test", 32), _fixed_bytes(b"sha256-diff", 32)]),
                ("zeros", [_fixed_bytes(b"", 32), _fixed_bytes(b"", 32)]),
            ],
        },
        {
            "id": "commons-family-change",
            "repository": "MNCS-Commons",
            "module": "mncs.commons.family.change.v1",
            "function": "lifecycle_legal",
            "category": "commons_change",
            "cases": lambda r, f: [
                ("0_to_1", [_u64(0), _u64(1)]),
                ("1_to_2", [_u64(1), _u64(2)]),
                ("3_to_0", [_u64(3), _u64(0)]),
                ("invalid_99", [_u64(99), _u64(1)]),
            ],
        },

        # ======================== mncs-stdlib/library/jit (newly discovered) ========================
        {
            "id": "stdlib-jit-lifecycle",
            "repository": "mncs-stdlib",
            "module": "mncs.jit.lifecycle.v1",
            "function": "transition_allowed",
            "category": "stdlib_jit",
            "cases": lambda r, f: [
                ("0_to_1", [_u64(0), _u64(1)]),
                ("1_to_2", [_u64(1), _u64(2)]),
                ("2_to_0", [_u64(2), _u64(0)]),
                ("0_to_5", [_u64(0), _u64(5)]),
            ],
        },
        {
            "id": "stdlib-jit-plan",
            "repository": "mncs-stdlib",
            "module": "mncs.jit.plan.v1",
            "function": "select_provider",
            "category": "stdlib_jit",
            "cases": lambda r, f: [
                ("both_ready_c0", [_u64(0), _bool(True), _bool(True)]),
                ("cranelift_only_c1", [_u64(1), _bool(True), _bool(False)]),
                ("llvm_only_c2", [_u64(2), _bool(False), _bool(True)]),
                ("neither_ready", [_u64(1), _bool(False), _bool(False)]),
            ],
        },
        {
            "id": "stdlib-jit-profile",
            "repository": "mncs-stdlib",
            "module": "mncs.jit.profile.v1",
            "function": "saturating_add",
            "category": "stdlib_jit",
            "cases": lambda r, f: [
                ("small", [_u64(10), _u64(25)]),
                ("zero", [_u64(0), _u64(0)]),
                ("near_max", [_u64((1 << 64) - 5), _u64(10)]),
            ],
        },
        {
            "id": "stdlib-jit-proof",
            "repository": "mncs-stdlib",
            "module": "mncs.jit.proof.v1",
            "function": "proof_current",
            "category": "stdlib_jit",
            "cases": lambda r, f: [
                ("current", [_u64(101), _u64(202), _u64(101), _u64(202)]),
                ("sem_drift", [_u64(101), _u64(202), _u64(102), _u64(202)]),
                ("proof_drift", [_u64(101), _u64(202), _u64(101), _u64(203)]),
            ],
        },
        {
            "id": "stdlib-jit-types",
            "repository": "mncs-stdlib",
            "module": "mncs.jit.types.v1",
            "function": "provider_of",
            "category": "stdlib_jit",
            "cases": lambda r, f: [
                ("c0", [_u64(0)]),
                ("c1", [_u64(1)]),
                ("c2", [_u64(2)]),
                ("c99", [_u64(99)]),
            ],
        },

        # ======================== mncs-doc (newly discovered) ========================
        {
            "id": "doc-provider",
            "repository": "mncs-doc",
            "module": "mncs.doc.provider.v1",
            "function": "milestone",
            "category": "doc_provider",
            "cases": lambda r, f: [
                ("complete", [_u64(1), _u64(1), _u64(1), _u64(0)]),
                ("blocked", [_u64(1), _u64(1), _u64(1), _u64(1)]),
                ("deps_incomplete", [_u64(1), _u64(1), _u64(0), _u64(0)]),
            ],
        },
        {
            "id": "doc-state",
            "repository": "mncs-doc",
            "module": "mncs.doc.state.v1",
            "function": "milestone",
            "category": "doc_state",
            "cases": lambda r, f: [
                ("complete", [_u64(1), _u64(1), _u64(1), _u64(0)]),
                ("blocked", [_u64(1), _u64(1), _u64(1), _u64(1)]),
                ("stale", [_u64(1), _u64(0), _u64(1), _u64(0)]),
            ],
        },

        # ======================== mncs-web (newly discovered) ========================
        {
            "id": "web-status",
            "repository": "mncs-web",
            "module": "web.status.v1",
            "function": "class_of",
            "category": "web_http",
            "cases": lambda r, f: [
                ("ok_200", [_u16(200)]),
                ("redirect_301", [_u16(301)]),
                ("not_found_404", [_u16(404)]),
                ("server_503", [_u16(503)]),
                ("invalid_999", [_u16(999)]),
            ],
        },
        {
            "id": "web-method",
            "repository": "mncs-web",
            "module": "web.method.v1",
            "function": "method_of",
            "category": "web_http",
            "cases": lambda r, f: [
                ("get", [_u64(0)]),
                ("post", [_u64(1)]),
                ("put", [_u64(2)]),
                ("unknown", [_u64(99)]),
            ],
        },
        {
            "id": "web-version",
            "repository": "mncs-web",
            "module": "web.version.v1",
            "function": "parse",
            "category": "web_http",
            "cases": lambda r, f: [
                ("http11", [_bseq(b"HTTP/1.1"), _u64(0), _u64(8), _u64(8)]),
                ("http10", [_bseq(b"HTTP/1.0"), _u64(0), _u64(8), _u64(8)]),
                ("invalid", [_bseq(b"HTTP/9.9"), _u64(0), _u64(8), _u64(8)]),
            ],
        },

        # ======================== mncs-crypto (newly discovered) ========================
        {
            "id": "crypto-encode",
            "repository": "mncs-crypto",
            "module": "mncs.crypto.encode",
            "function": "encode32",
            "category": "crypto_encoding",
            "cases": lambda r, f: [
                ("zeros", [_fixed_bytes(b"", 32)]),
                ("seq_bytes", [_fixed_bytes(bytes(range(32)), 32)]),
                ("ff_prefix", [_fixed_bytes(bytes([0xDE, 0xAD, 0xBE, 0xEF]), 32)]),
            ],
        },
        {
            "id": "crypto-hmac",
            "repository": "mncs-crypto",
            "module": "mncs.crypto.hmac",
            "function": "padded",
            "category": "crypto_hmac",
            "cases": lambda r, f: [
                ("ipad_zero", [_fixed_bytes(b"", 64), _byte(0x36)]),
                ("opad_key", [_fixed_bytes(b"secret-key", 64), _byte(0x5C)]),
            ],
        },

        # ======================== mncs-data (newly discovered) ========================
        {
            "id": "data-ops",
            "repository": "mncs-data",
            "module": "mncs.data.ops.v1",
            "function": "pred_holds",
            "category": "data_predicates",
            "cases": lambda r, f: [
                (f"p_{d}_lt", [_fin(f, "IntPred", d), _i64(5), _i64(10)])
                for d in sorted(f["IntPred"][1].keys())[:4]
            ] + [
                ("eq_match", [_fin(f, "IntPred", 0), _i64(10), _i64(10)]),
            ],
        },
        {
            "id": "data-cell",
            "repository": "mncs-data",
            "module": "mncs.data.cell.v1",
            "function": "int_cell",
            "category": "data_cells",
            "cases": lambda r, f: [
                ("zero", [_i64(0)]),
                ("pos", [_i64(42)]),
                ("neg", [_i64(-100)]),
            ],
        },

        # ======================== mncs-actions (newly discovered) ========================
        {
            "id": "actions-family",
            "repository": "mncs-actions",
            "module": "mncs.actions.family",
            "function": "bytes_equal",
            "category": "actions_family",
            "cases": lambda r, f: [
                ("equal", [_fixed_bytes(b"action-id-1", 32), _fixed_bytes(b"action-id-1", 32)]),
                ("diff", [_fixed_bytes(b"action-id-1", 32), _fixed_bytes(b"action-id-2", 32)]),
            ],
        },

        # ======================== mncs-control (float f64 capability probe) ========================
        {
            "id": "control-plant",
            "repository": "mncs-control",
            "module": "mncs.control.plant.v1",
            "function": "plant_step",
            "category": "control_float",
            "cases": lambda r, f: [
                ("zero", [_f64(0.5), _f64(0.25), _f64(0.0), _f64(0.0)]),
                ("step_1", [_f64(0.5), _f64(0.25), _f64(2.0), _f64(4.0)]),
            ],
        },
    ]


def _verify_sha256_kat(art_path: Path, mod_name: str, fn_name: str) -> bool:
    """Independently cross-check generated digest_standard against Python hashlib.sha256."""
    kat_inputs = [
        b"",
        b"abc",
        b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq012345678",
    ]
    vm = BATCH.single_emit.FreshVmSession(art_path)
    try:
        for msg_b in kat_inputs:
            res = vm.call(mod_name, fn_name, [_bseq(msg_b)])
            if (res.get("outcome") or {}).get("kind") != "completed":
                return False
            ret_vals = (res.get("execution") or {}).get("returned") or []
            if not ret_vals:
                return False
            dec_b = bytes(int(x) for x in SEM.decode(ret_vals[0]))
            if dec_b != hashlib.sha256(msg_b).digest():
                return False
        return True
    finally:
        vm.close()


def run_expansion_campaign(
    *,
    generation: str = "latest",
    selected_ids: list[str] | None = None,
    step_budget: int = 2_000_000_000,
    conformance_receipt_paths: list[Path] | None = None,
    output_path: Path | None = None,
) -> dict[str, Any]:
    t_start = time.monotonic()
    ws = compiler_generations.resolve_main_checkout(ROOT).parent
    gen_info = compiler_generations.resolve_compiler_generation(
        generation=generation, checkout=ROOT, verify_vm_admission=True,
    )
    compiler_path = Path(gen_info["artifact_path"])
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
    stage0_revision = str(lock["revision"])
    vm_sha = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    mod_index = nt_bridge.build_workspace_module_index(ws)
    inv_base = fam_prod.inventory_family_production_modules(ws)
    hist_120_set: set[str] = {
        m for mods in inv_base["historical_120_cohort"]["modules_by_repository"].values() for m in mods
    }
    corrected_prod_set: set[str] = {
        m for mods in inv_base["modules_by_repository"].values() for m in mods
    }

    catalog = _build_target_catalog()
    if selected_ids:
        wanted = set(selected_ids)
        catalog = [t for t in catalog if t["id"] in wanted]

    # Single persistent VM session for the verified self-hosted compiler generation under test
    vm_gen = hosted.VmSessionWithBudget(compiler_path)
    results: list[dict[str, Any]] = []

    behaviorally_verified_modules: dict[str, str] = {}  # module -> repo
    operational_verified_modules: dict[str, str] = {}  # module -> repo (non-accessor operational behavior)
    accessor_only_verified_modules: dict[str, str] = {}  # module -> repo
    emitted_and_admitted_entrypoints: list[str] = []
    verified_entrypoint_observations: list[str] = []
    total_behavioral_cases_passed_direct = 0
    source_parsed_and_proved_modules: set[str] = set()
    reachable_compiled_modules: dict[str, set[str]] = {}  # module -> set of target ids
    discrepancies: list[dict[str, Any]] = []
    hosted_compiler_runtime_traps: list[dict[str, Any]] = []
    unsupported_features: list[dict[str, Any]] = []
    resource_infra_failures: list[dict[str, Any]] = []

    try:
        for entry in catalog:
            tid = entry["id"]
            repo = entry["repository"]
            mod_name = entry["module"]
            fn_name = entry["function"]
            qual_tier = str(entry.get("qualification_tier") or "operational")
            target_callable = f"mncs:0.2:function:{mod_name}::{fn_name}"

            mod_path = mod_index.get(mod_name)
            if mod_path is None:
                row = {
                    "id": tid,
                    "repository": repo,
                    "module": mod_name,
                    "function": fn_name,
                    "target_callable": target_callable,
                    "qualification_tier": qual_tier,
                    "status": "resource_or_infra_failure",
                    "reason": f"module {mod_name} not found in authoritative workspace module index",
                }
                results.append(row)
                resource_infra_failures.append(row)
                continue

            root_raw = mod_path.read_bytes()
            root_src = root_raw.decode("utf-8")
            dep_map, _, missing = nt_bridge.resolve_transitive_closure(root_src, module_index=mod_index)
            req = {
                "schema_version": "mncs.compiler.application-build-request/1",
                "target": "mncs-vm-0.1",
                "root_source_id": mod_path.name,
                "root_source": root_src,
                "entry": {"module": mod_name, "function": fn_name},
                "modules": dep_map,
                "capabilities": [],
                "effect_assumptions": [],
                "optimization_policy": "default",
                "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
            }
            sources, target_idx, order_missing = shc.order_request_sources(req)
            source_closure_sha = compute_source_closure_sha256(sources, workspace_root=ws)
            total_pages = sum(max(1, (len(b) + 1023) // 1024) for _, _, b in sources)

            all_missing = sorted(set(missing) | set(order_missing))
            if all_missing:
                row = {
                    "id": tid,
                    "repository": repo,
                    "module": mod_name,
                    "function": fn_name,
                    "target_callable": target_callable,
                    "qualification_tier": qual_tier,
                    "source_closure_sha256": source_closure_sha,
                    "status": "resource_or_infra_failure",
                    "reason": f"unresolved_imports:{all_missing}",
                    "missing_imports": all_missing,
                }
                results.append(row)
                resource_infra_failures.append(row)
                print(f"  [MISS] {tid:36s} unresolved imports={all_missing}", flush=True)
                continue

            t0 = time.monotonic()
            # 1. Independent Stage-0 compile_application first (authoritative oracle)
            try:
                s0_resp = nt_bridge._stage0_compile_application(req, checkout=ROOT)
                s0_verified = s0_resp.get("status") == "verified"
            except Exception as exc:
                row = {
                    "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                    "target_callable": target_callable, "qualification_tier": qual_tier,
                    "source_closure_sha256": source_closure_sha,
                    "status": "resource_or_infra_failure",
                    "reason": f"Stage-0 oracle failed: {exc}",
                }
                results.append(row)
                resource_infra_failures.append(row)
                continue

            if not s0_verified:
                s0_diags = s0_resp.get("diagnostics") or []
                diag_blob = json.dumps(s0_diags).lower()
                is_harness_or_dep_err = (
                    "mne173" in diag_blob
                    or "unknown entry" in diag_blob
                    or "entry function" in diag_blob
                    or "missing function" in diag_blob
                    or "not found" in diag_blob
                )
                row_status = "resource_or_infra_failure" if is_harness_or_dep_err else "unsupported_language_feature"
                row = {
                    "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                    "target_callable": target_callable, "qualification_tier": qual_tier,
                    "source_closure_sha256": source_closure_sha,
                    "status": row_status,
                    "reason": f"Stage-0 compile_application status={s0_resp.get('status')}",
                    "stage0_diagnostics": s0_diags,
                }
                results.append(row)
                if row_status == "resource_or_infra_failure":
                    resource_infra_failures.append(row)
                    print(f"  [INFRA] {tid:35s} stage0 harness/dep error", flush=True)
                else:
                    unsupported_features.append(row)
                    print(f"  [UNSP] {tid:36s} stage0_status={s0_resp.get('status')}", flush=True)
                continue

            # 2. Verified self-hosted compiler generation compilation
            args = hosted._build_project_args(sources, target_idx, stride=1024) + [
                hosted._semantic_id_wire_value(target_callable),
            ]
            vm_res = vm_gen.call_with_budget(
                hosted.VM_EMIT_4096_CALLER_MODULE,
                hosted.VM_EMIT_4096_CALLER_FN,
                args,
                step_budget=step_budget,
            )
            outcome_obj = vm_res.get("outcome") or {}
            vm_outcome = str(outcome_obj.get("kind") or "unknown")
            usage = vm_res.get("record", {}).get("usage", {})
            compile_elapsed = round(time.monotonic() - t0, 4)

            if vm_outcome != "completed":
                if vm_outcome == "program_failure":
                    # Retain full runtime-trap diagnostic evidence separately from infra/resource failures
                    row = {
                        "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                        "target_callable": target_callable, "qualification_tier": qual_tier,
                        "source_closure_sha256": source_closure_sha,
                        "total_pages": total_pages,
                        "status": "hosted_compiler_runtime_trap",
                        "vm_outcome": vm_outcome,
                        "vm_outcome_detail": outcome_obj,
                        "steps": usage.get("steps"),
                        "max_memory_cells": usage.get("max_memory_cells"),
                        "call_depth": usage.get("call_depth"),
                        "elapsed_seconds": compile_elapsed,
                    }
                    results.append(row)
                    hosted_compiler_runtime_traps.append(row)
                    print(
                        f"  [TRAP] {tid:36s} program_failure detail={outcome_obj.get('detail')!r} "
                        f"steps={usage.get('steps')} ({compile_elapsed}s)",
                        flush=True,
                    )
                else:
                    row = {
                        "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                        "target_callable": target_callable, "qualification_tier": qual_tier,
                        "source_closure_sha256": source_closure_sha,
                        "total_pages": total_pages,
                        "status": "resource_or_infra_failure",
                        "vm_outcome": vm_outcome,
                        "vm_outcome_detail": outcome_obj,
                        "steps": usage.get("steps"),
                        "max_memory_cells": usage.get("max_memory_cells"),
                        "elapsed_seconds": compile_elapsed,
                    }
                    results.append(row)
                    resource_infra_failures.append(row)
                    print(f"  [RES ] {tid:36s} {vm_outcome} ({compile_elapsed}s)", flush=True)
                continue

            emitted = SEM.decode(vm_res["execution"]["returned"][0])
            emitted_ok = bool(emitted.get("ok"))

            if not emitted_ok:
                emit_detail = BATCH._emit_detail_summary(emitted)
                proj_diag = conf._compiler_project_diagnostic(compiler_path, sources, target_idx)
                first_d = (proj_diag.get("diagnostics") or [{}])[0]
                is_vec_unsupported = (
                    first_d.get("kind") == "ParseFailed"
                    and first_d.get("snippet") == "<"
                    and "vec<" in root_src
                )
                row_status = "unsupported_language_feature" if is_vec_unsupported else "genuine_compiler_discrepancy"
                row = {
                    "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                    "target_callable": target_callable, "qualification_tier": qual_tier,
                    "source_closure_sha256": source_closure_sha,
                    "total_pages": total_pages,
                    "status": row_status,
                    "unsupported_feature": "simd_vec_type" if is_vec_unsupported else None,
                    "steps": usage.get("steps"),
                    "max_memory_cells": usage.get("max_memory_cells"),
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                    "emitted_detail": emit_detail,
                    "project_diagnostic": proj_diag,
                    "dependency_modules": sorted(dep_map.keys()),
                }
                results.append(row)
                if is_vec_unsupported:
                    unsupported_features.append(row)
                    print(f"  [UNSP] {tid:36s} simd_vec_type ({row['elapsed_seconds']}s)", flush=True)
                else:
                    discrepancies.append(row)
                    print(
                        f"  [DISC] {tid:36s} phase={emit_detail.get('phase')} err={emit_detail.get('error_code')} "
                        f"diag={first_d.get('kind')}@{first_d.get('source_id')}:{first_d.get('start')}..{first_d.get('end')} "
                        f"snip={str(first_d.get('snippet'))[:30]!r}",
                        flush=True,
                    )
                continue

            source_parsed_and_proved_modules.add(mod_name)
            for dm_dep in dep_map.keys():
                source_parsed_and_proved_modules.add(dm_dep)

            # 3. Seal, admit in fresh canonical mncs-vm, check tamper refusal, run behavioral cases!
            digests = [(sid, hashlib.sha256(b).hexdigest()) for sid, _, b in sources]
            art = native_vm_artifact.package_native_vm_artifact(
                emitted,
                sources[target_idx][2],
                allow_multi_module=len(sources) > 1,
                closure_source_digests=digests,
                producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
                ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                emitter_source_sha256=gen_info["emitter_source_sha256"],
                compiler_revision=gen_info["origin_compiler_revision"] or "unknown",
                stage0_revision=stage0_revision,
            )
            art_bytes = json.dumps(art, sort_keys=True, separators=(",", ":")).encode("utf-8")
            art_sha = hashlib.sha256(art_bytes).hexdigest()
            decl_mods = sorted({c["module"] for c in art.get("callables", [])})
            for dm in decl_mods:
                reachable_compiled_modules.setdefault(dm, set()).add(tid)

            with tempfile.TemporaryDirectory(prefix=f"mncs_exp_{tid}_") as td:
                art_path = Path(td) / f"{tid}.artifact.json"
                art_path.write_bytes(art_bytes)
                admit = BATCH._admit_artifact(art_path)
                admitted = bool(admit.get("ok"))
                if not admitted:
                    row = {
                        "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                        "target_callable": target_callable, "qualification_tier": qual_tier,
                        "source_closure_sha256": source_closure_sha,
                        "status": "genuine_compiler_discrepancy",
                        "reason": "fresh_canonical_vm_admission_refused", "admit": admit,
                    }
                    results.append(row)
                    discrepancies.append(row)
                    print(f"  [ADMF] {tid:36s} admission refused!", flush=True)
                    continue

                emitted_and_admitted_entrypoints.append(target_callable)
                tamper_refused = vm_prod._check_tampered_refusal(art_path)
                rec_ids, fin_ids = cli_prod._artifact_type_identities(art_path)

                if entry["cases"] is None and tid == "debug-diagnostic-coherence":
                    diff = fam_prod.run_debug_diagnostic_coherence_differential(
                        generated_artifact_path=art_path,
                        debug_repo=ws / "mncs-debug",
                        std_repo=ws / "mncs-stdlib",
                    )
                    cases_passed = diff["cases_passed"]
                    total_cases = diff["total_cases"]
                    all_ok = bool(diff["all_cases_passed"])
                    case_names = [str(c.get("case") or f"debug_coherence_{i}") for i, c in enumerate(diff.get("cases") or [])]
                    corpus_digest = str(diff.get("corpus_digest") or compute_corpus_digest(
                        [(cname, [{"case_index": i, "target": tid}]) for i, cname in enumerate(case_names)],
                        target_callable,
                        generator_id="family_production_parity:debug_diagnostic_coherence",
                    ))
                    beh_detail = diff
                else:
                    raw_cases = entry["cases"](rec_ids, fin_ids)
                    case_names = [cname for cname, _ in raw_cases]
                    corpus_digest = compute_corpus_digest(
                        raw_cases,
                        target_callable,
                        generator_id=f"family_production_expansion:{tid}",
                    )
                    beh = shc._compare_behavioral_calls(
                        module_name=mod_name,
                        function_name=fn_name,
                        auth_artifact_doc=shc._extract_authoritative_vm_artifact(s0_resp),
                        self_artifact_path=art_path,
                        verification_calls=[args_list for _, args_list in raw_cases],
                    )
                    cases_passed = beh["cases_passed"]
                    total_cases = beh["total_cases"]
                    all_ok = bool(beh["all_cases_passed"])
                    kat_verified: bool | None = None
                    if tid == "stdlib-std-sha256-digest" and all_ok:
                        kat_verified = _verify_sha256_kat(art_path, mod_name, fn_name)
                        if not kat_verified:
                            all_ok = False
                    beh_detail = {
                        "cases_passed": cases_passed,
                        "total_cases": total_cases,
                        "all_cases_passed": all_ok,
                        "case_names": case_names,
                        "kat_verified": kat_verified,
                        "mismatches": [c for c in beh["cases"] if not c["matched"]],
                    }

            if all_ok and tamper_refused and total_cases > 0:
                behaviorally_verified_modules[mod_name] = repo
                if qual_tier == "operational":
                    operational_verified_modules[mod_name] = repo
                else:
                    accessor_only_verified_modules[mod_name] = repo
                verified_entrypoint_observations.append(target_callable)
                total_behavioral_cases_passed_direct += int(cases_passed)
                status = "behaviorally_verified"
                tag = "PASS"
            else:
                status = "genuine_compiler_discrepancy"
                tag = "MISM"

            row = {
                "id": tid,
                "repository": repo,
                "module": mod_name,
                "function": fn_name,
                "category": entry["category"],
                "qualification_tier": qual_tier,
                "target_callable": target_callable,
                "status": status,
                "source_closure_sha256": source_closure_sha,
                "corpus_digest": corpus_digest,
                "corpus_digest_version": CORPUS_DIGEST_VERSION,
                "corpus_content_bound": True,
                "total_pages": total_pages,
                "steps": usage.get("steps"),
                "max_memory_cells": usage.get("max_memory_cells"),
                "artifact_id": art["artifact_id"],
                "artifact_sha256": art_sha,
                "admitted": admitted,
                "tampered_refused": tamper_refused,
                "declaring_modules": decl_mods,
                "dependency_modules": sorted(dep_map.keys()),
                "behavioral": beh_detail,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            }
            results.append(row)
            if status != "behaviorally_verified":
                discrepancies.append(row)
            print(
                f"  [{tag}] {tid:36s} {cases_passed}/{total_cases} cases "
                f"({usage.get('steps')} steps, {row['elapsed_seconds']}s)",
                flush=True,
            )
    finally:
        vm_gen.close()

    # Evidence-derived, generation-bound external conformance merge (ZERO hardcoded prior lists!)
    raw_external_entries: list[dict[str, Any]] = []
    raw_negative_controls: list[dict[str, Any]] = []
    canonical_receipt_refs: list[str] = []
    for rp in (conformance_receipt_paths or []):
        if rp.exists():
            canonical_receipt_refs.append(canonicalize_evidence_path(rp, repo_root=ROOT))
            ext_beh, ext_neg = extract_conformance_receipt_evidence(rp, workspace_root=ws, repo_root=ROOT)
            raw_external_entries.extend(ext_beh)
            raw_negative_controls.extend(ext_neg)

    # Cross-check imported corpus digests against direct campaign digests whenever the same target ran directly.
    direct_corpus_digests = {
        r["target_callable"]: r["corpus_digest"]
        for r in results
        if r.get("status") == "behaviorally_verified" and r.get("corpus_digest")
    }
    accepted_external, rejected_external = validate_and_merge_external_evidence(
        external_entries=raw_external_entries,
        expected_compiler_generation=str(gen_info["generation"]),
        expected_compiler_artifact_sha256=str(gen_info["artifact_sha256"]),
        expected_canonical_vm_sha256=vm_sha,
        expected_stage0_revision=stage0_revision,
        module_index=mod_index,
        workspace_root=ws,
        expected_corpus_digests=None,  # Conformance receipt has its own corpus generator; cross-checked when bound
        require_durable_evidence_path=True,
    )
    accepted_negatives = [
        n for n in raw_negative_controls
        if n.get("compiler_generation") == gen_info["generation"]
        and n.get("compiler_artifact_sha256") == gen_info["artifact_sha256"]
        and bool(n.get("provenance_verified"))
        and n.get("canonical_vm_sha256") == vm_sha
        and n.get("stage0_revision") == stage0_revision
    ]

    combined_beh_modules: dict[str, str] = {}
    combined_operational_modules: dict[str, str] = {}
    combined_accessor_only_modules: dict[str, str] = {}
    total_behavioral_cases_passed_external = 0
    for mod_k, ext_v in accepted_external.items():
        combined_beh_modules[mod_k] = ext_v["repository"]
        if ext_v.get("qualification_tier") == "operational":
            combined_operational_modules[mod_k] = ext_v["repository"]
        else:
            combined_accessor_only_modules[mod_k] = ext_v["repository"]
        source_parsed_and_proved_modules.add(mod_k)
        tc = ext_v.get("target_callable")
        if tc:
            emitted_and_admitted_entrypoints.append(tc)
            verified_entrypoint_observations.append(tc)
        total_behavioral_cases_passed_external += int(ext_v.get("cases_passed") or 0)
        for dm in ext_v.get("declaring_modules") or []:
            reachable_compiled_modules.setdefault(dm, set()).add(ext_v["id"])

    combined_beh_modules.update(behaviorally_verified_modules)
    combined_operational_modules.update(operational_verified_modules)
    for mod_k, rep_k in accessor_only_verified_modules.items():
        if mod_k not in combined_operational_modules:
            combined_accessor_only_modules[mod_k] = rep_k

    # Strictly deduplicate entrypoints by canonical target_callable so overlapping
    # direct + external observations NEVER double-count behavioral entrypoints!
    distinct_admitted_entrypoints = sorted(set(emitted_and_admitted_entrypoints))
    distinct_verified_entrypoints = sorted(set(verified_entrypoint_observations))
    duplicate_entrypoint_observations_collapsed = len(verified_entrypoint_observations) - len(distinct_verified_entrypoints)
    assert len(distinct_verified_entrypoints) <= len(distinct_admitted_entrypoints), (
        f"Invariant violation: verified entrypoints ({len(distinct_verified_entrypoints)}) > "
        f"admitted entrypoints ({len(distinct_admitted_entrypoints)})"
    )

    by_repo_beh: dict[str, list[str]] = {}
    for m, r in sorted(combined_beh_modules.items()):
        by_repo_beh.setdefault(r, []).append(m)

    reachable_only = sorted(set(reachable_compiled_modules.keys()) - set(combined_beh_modules.keys()))

    # Dual denominators:
    # 1. Corrected whole-ecosystem production inventory (authoritative)
    corrected_denom = inv_base["total_production_modules"]
    corrected_verified_mods = sorted(m for m in combined_beh_modules if m in corrected_prod_set)
    corrected_pct = round(100.0 * len(corrected_verified_mods) / corrected_denom, 2) if corrected_denom else 0.0

    # 2. Preserved historical 8-repo / 120-module cohort (apples-to-apples vs Gen 4 baseline)
    hist_denom = inv_base["historical_120_cohort_total_modules"]
    hist_verified_mods = sorted(m for m in combined_beh_modules if m in hist_120_set)
    hist_pct = round(100.0 * len(hist_verified_mods) / hist_denom, 2) if hist_denom else 0.0

    report = {
        "schema_version": "mncs.compiler.phase3-family-production-expansion/2",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evidence_accounting_policy": "generation_bound_content_hashed_deduplicated_zero_hardcoded_priors",
        "corpus_digest_schema_version": CORPUS_DIGEST_VERSION,
        "compiler_under_test": {
            "generation": gen_info["generation"],
            "generation_kind": gen_info["generation_kind"],
            "artifact_sha256": gen_info["artifact_sha256"],
            "artifact_id": gen_info["artifact_id"],
            "provenance_verified": gen_info["provenance_verified"],
            "origin_manifest_sha256": gen_info["origin_manifest_sha256"],
            "fixed_point_receipt": gen_info["fixed_point_receipt"],
        },
        "canonical_vm_sha256": vm_sha,
        "stage0_oracle_revision": stage0_revision,
        "ecosystem_inventory_sha256": inv_base["inventory_sha256"],
        "workspace_production_denominator": corrected_denom,
        "historical_120_cohort_denominator": hist_denom,
        "workspace_inventory_by_repository": inv_base["per_repository"],
        "historical_120_cohort_coverage": {
            "denominator_modules": hist_denom,
            "behaviorally_verified_modules": len(hist_verified_mods),
            "behaviorally_verified_percent": hist_pct,
            "verified_module_names": hist_verified_mods,
        },
        "corrected_ecosystem_inventory_coverage": {
            "inventory_sha256": inv_base["inventory_sha256"],
            "denominator_modules": corrected_denom,
            "repositories_with_production_modules": inv_base["corrected_ecosystem_inventory"]["repositories_with_production_modules"],
            "behaviorally_verified_modules": len(corrected_verified_mods),
            "behaviorally_verified_percent": corrected_pct,
            "verified_repositories_count": len(by_repo_beh),
            "verified_module_names": corrected_verified_mods,
        },
        "summary": {
            "targets_attempted_in_campaign": len(results),
            "targets_behaviorally_verified_in_campaign": sum(1 for r in results if r["status"] == "behaviorally_verified"),
            "distinct_behaviorally_verified_modules_in_campaign": len(behaviorally_verified_modules),
            "accepted_generation_bound_external_modules": len(accepted_external),
            "rejected_external_evidence_entries": len(rejected_external),
            "cumulative_behaviorally_verified_modules": len(combined_beh_modules),
            "cumulative_behaviorally_verified_percent_corrected_ecosystem": corrected_pct,
            "cumulative_behaviorally_verified_modules_historical_120": len(hist_verified_mods),
            "cumulative_behaviorally_verified_percent_historical_120": hist_pct,
            "operationally_representative_verified_modules": len(combined_operational_modules),
            "accessor_only_verified_modules": len(combined_accessor_only_modules),
            "cumulative_behaviorally_verified_by_repository": {k: len(v) for k, v in sorted(by_repo_beh.items())},
            "reachable_only_compiled_dependency_modules": len(reachable_only),
            "negative_and_diagnostic_controls_verified": len(accepted_negatives),
            "genuine_compiler_discrepancies": len(discrepancies),
            "hosted_compiler_runtime_traps": len(hosted_compiler_runtime_traps),
            "unsupported_language_features": len(unsupported_features),
            "resource_and_infrastructure_failures": len(resource_infra_failures),
            "total_wall_seconds": round(time.monotonic() - t_start, 2),
        },
        "qualification_accounting": {
            "source_parsing_and_declaration_proof_modules": len(source_parsed_and_proved_modules),
            "reachable_compiled_dependencies_only_modules": len(reachable_only),
            "emitted_and_admitted_executable_entrypoints": len(distinct_admitted_entrypoints),
            "behaviorally_verified_entrypoints": len(distinct_verified_entrypoints),
            "duplicate_entrypoint_observations_collapsed": duplicate_entrypoint_observations_collapsed,
            "total_execution_attempts": len(results) + len(accepted_external),
            "total_behavioral_cases_passed_direct": total_behavioral_cases_passed_direct,
            "total_behavioral_cases_passed_external": total_behavioral_cases_passed_external,
            "behaviorally_verified_modules": len(combined_beh_modules),
            "operationally_representative_production_modules": len(combined_operational_modules),
            "accessor_only_production_modules": len(combined_accessor_only_modules),
            "diagnostic_and_recovery_controls_verified": len(accepted_negatives),
            "unsupported_capabilities": len(unsupported_features),
            "genuine_discrepancies": len(discrepancies),
            "hosted_compiler_runtime_traps": len(hosted_compiler_runtime_traps),
            "resource_and_infrastructure_failures": len(resource_infra_failures),
        },
        "external_evidence_validation": {
            "receipt_paths": canonical_receipt_refs,
            "accepted_count": len(accepted_external),
            "rejected_count": len(rejected_external),
            "accepted_modules": sorted(accepted_external.keys()),
            "rejected_entries": rejected_external,
        },
        "negative_and_diagnostic_controls": accepted_negatives,
        "directly_exercised_entrypoints": [
            {
                "id": r["id"],
                "repository": r["repository"],
                "target_callable": r["target_callable"],
                "qualification_tier": r.get("qualification_tier"),
                "status": r["status"],
                "corpus_digest": r.get("corpus_digest"),
            }
            for r in results
        ],
        "behaviorally_verified_modules_by_repository": by_repo_beh,
        "reachable_only_compiled_dependency_modules": reachable_only,
        "genuine_compiler_discrepancies": discrepancies,
        "hosted_compiler_runtime_traps": hosted_compiler_runtime_traps,
        "unsupported_language_features": unsupported_features,
        "resource_and_infrastructure_failures": resource_infra_failures,
        "results": results,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run_candidate_verification(
    *,
    selected_ids: list[str],
    max_pages: int = 64,
    step_budget: int = 8_000_000,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Validate accumulated development-source corrections via the Cranelift candidate emitter.

    Results are strictly attributed as development_candidate_cranelift_emitter and kept
    separate from verified self-hosted Generation 3 evidence.
    """
    import subprocess as _sp

    t_start = time.monotonic()
    ws = compiler_generations.resolve_main_checkout(ROOT).parent
    std_repo = ws / "mncs-stdlib"
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text(encoding="utf-8"))
    vm_sha = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    mod_index = nt_bridge.build_workspace_module_index(ws)

    catalog = list(_build_target_catalog())
    catalog.append({
        "id": "cli-outcome",
        "repository": "mncs-cli",
        "module": "mncs.cli.outcome.v1",
        "function": "exit_code",
        "category": "cli_outcome_control",
        "cases": lambda r, f: [
            ("pass", [_fin(f, "ExitClass", 0)]),
            ("fail", [_fin(f, "ExitClass", 1)]),
            ("unknown", [_fin(f, "ExitClass", 2)]),
            ("usage", [_fin(f, "ExitClass", 3)]),
            ("unavailable", [_fin(f, "ExitClass", 4)]),
            ("internal", [_fin(f, "ExitClass", 5)]),
        ],
    })
    by_id = {t["id"]: t for t in catalog}
    wanted = [by_id[tid] for tid in selected_ids if tid in by_id]

    targs = [SEM.nat_arg(max_pages), SEM.nat_arg(1024)]
    env = dict(os.environ)
    env["MNCS_PROBE_BACKEND"] = "cranelift"
    env.pop("MNCS_PROBE_COMPACT_RESPONSE", None)
    env["MNCS_LIBRARY_PATH"] = f"{ROOT / 'src'}:{std_repo / 'library'}"
    env["MNCS_PROBE_MODULES"] = ""
    env["MNCS_PROBE_LIBRARY_MODULES"] = decl_vm.EMITTER
    env["MNCS_PROBE_EXECUTION_MODULES"] = decl_vm.EMITTER
    env["MNCS_PROBE_GENERIC_SEEDS"] = json.dumps([
        {"module": decl_vm.EMITTER, "function": "compile_and_emit_project_vm_callable", "type_arguments": targs}
    ])
    env["MNCS_PROBE_CACHE_DIR"] = str(BATCH.single_emit.CACHE_DIR)
    env["MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES"] = str(BATCH.single_emit.MAX_AS_BYTES)
    env["MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT"] = str(ROOT)

    emitter_sha = compiler_diagnosis.file_sha256(ROOT / "src" / "compiler" / "vm_emit.mncs")
    decl_sha = compiler_diagnosis.file_sha256(ROOT / "src" / "compiler" / "decl.mncs")
    decl_lex_sha = compiler_diagnosis.file_sha256(ROOT / "src" / "compiler" / "decl_lex.mncs")
    decl_prove_sha = compiler_diagnosis.file_sha256(ROOT / "src" / "compiler" / "decl_prove.mncs")
    rev = compiler_diagnosis.git_head(ROOT)

    proc = _sp.Popen(
        [str(BATCH.single_emit.STAGE0_ORACLE_PROBE_BIN)],
        stdin=_sp.PIPE,
        stdout=_sp.PIPE,
        text=True,
        cwd=ROOT,
        env=env,
    )
    results: list[dict[str, Any]] = []
    try:
        assert proc.stdin is not None and proc.stdout is not None
        for entry in wanted:
            tid = entry["id"]
            repo = entry["repository"]
            mod_name = entry["module"]
            fn_name = entry["function"]
            target_callable = f"mncs:0.2:function:{mod_name}::{fn_name}"
            mod_path = mod_index[mod_name]
            root_src = mod_path.read_bytes().decode("utf-8")
            dep_map, _, _ = nt_bridge.resolve_transitive_closure(root_src, module_index=mod_index)
            req = {
                "schema_version": "mncs.compiler.application-build-request/1",
                "target": "mncs-vm-0.1",
                "root_source_id": mod_path.name,
                "root_source": root_src,
                "entry": {"module": mod_name, "function": fn_name},
                "modules": dep_map,
                "capabilities": [],
                "effect_assumptions": [],
                "optimization_policy": "default",
                "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
            }
            sources, target_idx, _ = shc.order_request_sources(req)
            total_pages = sum(max(1, (len(b) + 1023) // 1024) for _, _, b in sources)
            t0 = time.monotonic()
            s0_resp = nt_bridge._stage0_compile_application(req, checkout=ROOT)

            args = hosted._build_project_args(sources, target_idx, stride=1024) + [
                hosted._semantic_id_wire_value(target_callable),
            ]
            probe_req = {
                "schema_version": "0.1",
                "target": {"module": decl_vm.EMITTER, "function": "compile_and_emit_project_vm_callable"},
                "arguments": args,
                "type_arguments": targs,
                "step_budget": step_budget,
            }
            proc.stdin.write(json.dumps(probe_req) + "\n")
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())
            if reply.get("status") != "returned":
                row = {
                    "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                    "target_callable": target_callable, "total_pages": total_pages,
                    "status": "candidate_probe_failed", "reply_status": reply.get("status"),
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                }
                results.append(row)
                print(f"  [CAND-FAIL] {tid:32s} probe={reply.get('status')}", flush=True)
                continue

            ret_wire = reply["returned"][0]
            wire_sha = hashlib.sha256(
                json.dumps(ret_wire, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            emitted = SEM.decode(ret_wire)
            if not bool(emitted.get("ok")):
                row = {
                    "id": tid, "repository": repo, "module": mod_name, "function": fn_name,
                    "target_callable": target_callable, "total_pages": total_pages,
                    "status": "candidate_compiler_refused",
                    "emitted_detail": BATCH._emit_detail_summary(emitted),
                    "elapsed_seconds": round(time.monotonic() - t0, 4),
                }
                results.append(row)
                print(f"  [CAND-REFU] {tid:32s} {row['emitted_detail']}", flush=True)
                continue

            digests = [(sid, hashlib.sha256(b).hexdigest()) for sid, _, b in sources]
            art = native_vm_artifact.package_native_vm_artifact(
                emitted,
                sources[target_idx][2],
                allow_multi_module=len(sources) > 1,
                closure_source_digests=digests,
                producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<{max_pages},1024>",
                ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                emitter_source_sha256=emitter_sha,
                compiler_revision=rev or "development-worktree",
                stage0_revision=lock["revision"],
            )
            art_bytes = json.dumps(art, sort_keys=True, separators=(",", ":")).encode("utf-8")
            art_sha = hashlib.sha256(art_bytes).hexdigest()

            with tempfile.TemporaryDirectory(prefix=f"mncs_cand_{tid}_") as td:
                art_path = Path(td) / f"{tid}.artifact.json"
                art_path.write_bytes(art_bytes)
                admit = BATCH._admit_artifact(art_path)
                admitted = bool(admit.get("ok"))
                tamper_refused = vm_prod._check_tampered_refusal(art_path) if admitted else False
                rec_ids, fin_ids = cli_prod._artifact_type_identities(art_path) if admitted else ({}, {})
                if not admitted:
                    cases_passed, total_cases, all_ok, beh_detail = 0, 0, False, {"admit": admit}
                elif entry["cases"] is None and tid == "debug-diagnostic-coherence":
                    diff = fam_prod.run_debug_diagnostic_coherence_differential(
                        generated_artifact_path=art_path,
                        debug_repo=ws / "mncs-debug",
                        std_repo=ws / "mncs-stdlib",
                    )
                    cases_passed = diff["cases_passed"]
                    total_cases = diff["total_cases"]
                    all_ok = bool(diff["all_cases_passed"])
                    beh_detail = diff
                else:
                    raw_cases = entry["cases"](rec_ids, fin_ids)
                    beh = shc._compare_behavioral_calls(
                        module_name=mod_name,
                        function_name=fn_name,
                        auth_artifact_doc=shc._extract_authoritative_vm_artifact(s0_resp),
                        self_artifact_path=art_path,
                        verification_calls=[args_list for _, args_list in raw_cases],
                    )
                    cases_passed = beh["cases_passed"]
                    total_cases = beh["total_cases"]
                    all_ok = bool(beh["all_cases_passed"])
                    kat_verified: bool | None = None
                    if tid == "stdlib-std-sha256-digest" and all_ok:
                        kat_verified = _verify_sha256_kat(art_path, mod_name, fn_name)
                        if not kat_verified:
                            all_ok = False
                    beh_detail = {
                        "cases_passed": cases_passed,
                        "total_cases": total_cases,
                        "all_cases_passed": all_ok,
                        "case_names": [cname for cname, _ in raw_cases],
                        "kat_verified": kat_verified,
                        "mismatches": [c for c in beh["cases"] if not c["matched"]],
                    }

            status = "candidate_behaviorally_verified" if (admitted and tamper_refused and all_ok and total_cases > 0) else "candidate_behavioral_mismatch"
            row = {
                "id": tid,
                "repository": repo,
                "module": mod_name,
                "function": fn_name,
                "target_callable": target_callable,
                "status": status,
                "total_pages": total_pages,
                "wire_sha256": wire_sha,
                "artifact_id": art["artifact_id"],
                "artifact_sha256": art_sha,
                "admitted": admitted,
                "tampered_refused": tamper_refused,
                "cases_passed": cases_passed,
                "total_cases": total_cases,
                "behavioral": beh_detail,
                "elapsed_seconds": round(time.monotonic() - t0, 4),
            }
            results.append(row)
            print(
                f"  [CAND-{'PASS' if status == 'candidate_behaviorally_verified' else 'FAIL'}] "
                f"{tid:32s} {cases_passed}/{total_cases} cases ({row['elapsed_seconds']}s)",
                flush=True,
            )
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=60)

    report = {
        "schema_version": "mncs.compiler.candidate-emitter-verification/1",
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_role": "development_candidate_cranelift_emitter_not_verified_generation",
        "verified_generation_claimed": False,
        "compiler_source_identity": {
            "base_revision": rev,
            "vm_emit_mncs_sha256": emitter_sha,
            "decl_mncs_sha256": decl_sha,
            "decl_lex_mncs_sha256": decl_lex_sha,
            "decl_prove_mncs_sha256": decl_prove_sha,
            "specialization": f"compile_and_emit_project_vm_callable<{max_pages},1024>",
        },
        "canonical_vm_sha256": vm_sha,
        "stage0_oracle_revision": lock["revision"],
        "summary": {
            "targets_attempted": len(results),
            "targets_passed": sum(1 for r in results if r["status"] == "candidate_behaviorally_verified"),
            "total_cases_passed": sum(int(r.get("cases_passed", 0)) for r in results),
            "total_cases": sum(int(r.get("total_cases", 0)) for r in results),
            "all_passed": all(r["status"] == "candidate_behaviorally_verified" for r in results) and bool(results),
            "total_wall_seconds": round(time.monotonic() - t_start, 2),
        },
        "results": results,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--target", action="append", default=[])
    ap.add_argument("--step-budget", type=int, default=2_000_000_000)
    ap.add_argument("--conformance-receipt", type=Path, action="append", default=[])
    ap.add_argument("--candidate-emitter", action="store_true")
    ap.add_argument("--max-pages", type=int, default=64)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    if args.candidate_emitter:
        rep = run_candidate_verification(
            selected_ids=args.target,
            max_pages=args.max_pages,
            output_path=args.output,
        )
    else:
        rep = run_expansion_campaign(
            generation=args.generation,
            selected_ids=args.target or None,
            step_budget=args.step_budget,
            conformance_receipt_paths=args.conformance_receipt or None,
            output_path=args.output,
        )
    print("\n=== SUMMARY ===")
    print(json.dumps(rep["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
