#!/usr/bin/env python3
"""Authoritative MNCS compiler-generation selection and provenance verification.

Single source of truth used by:
- tools/compiler_succession.py
- tools/compiler_diagnosis.py
- tools/run_stage2_family_conformance.py (CLI and Python run_campaign API)
- tools/application_build_provider.py (opt-in self-hosted comparison mode)
- MNCS Environment compiler-provider selection

Resolves `latest` dynamically from evidence/SELF-HOST-MATRIX.json, preserves
explicit historical selection, distinguishes development candidates from
verified fixed-point generations, and rejects missing, inconsistent, stale,
or substituted receipts, artifacts, or provenance sidecars.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MATRIX_REL_PATH = Path("evidence/SELF-HOST-MATRIX.json")

GENERATION_ALIASES: dict[str, str] = {
    "frozen_stage2": "frozen_stage1_stage2_821d913",
    "corrected_successor": "corrected_successor_a08ad74",
}

HISTORICAL_ARTIFACT_REL_FALLBACKS: dict[str, str] = {
    "frozen_stage1_stage2_821d913": (
        ".build/artifact-custody/hosted-project-emission-20261129/"
        "vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json"
    ),
    "corrected_successor_a08ad74": (
        ".build/artifact-custody/hosted-project-emission-20261129/"
        "successor-24e9dd7de563/vm_emit_4096_1024_successor_from_stage2.artifact.json"
    ),
    "gen3_17e820c": (
        ".build/artifact-custody/compiler-succession/"
        "gen-1f63ce432553-from-707a6f582027/vm_emit_4096_1024_gen_1f63ce432553.artifact.json"
    ),
}


class GenerationVerificationError(RuntimeError):
    """Raised when a requested compiler generation fails strict verification."""


def file_sha256(path: Path) -> str:
    if not path.is_file():
        return ""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def provenance_sidecar_path(artifact_path: Path) -> Path:
    """Return canonical `<stem>.artifact.provenance.json` sidecar path without doubling `.artifact`."""
    name = artifact_path.name
    if name.endswith(".artifact.json"):
        return artifact_path.with_name(name[: -len(".json")] + ".provenance.json")
    if name.endswith(".json"):
        return artifact_path.with_name(name[: -len(".json")] + ".artifact.provenance.json")
    return artifact_path.with_name(name + ".artifact.provenance.json")


def legacy_double_provenance_path(artifact_path: Path) -> Path:
    """Legacy buggy path produced by `Path('x.artifact.json').with_suffix('.artifact.provenance.json')`."""
    return artifact_path.with_suffix(".artifact.provenance.json")


def resolve_provenance_path(
    artifact_path: Path,
    explicit_provenance_path: Path | None = None,
) -> Path | None:
    """Resolve an existing provenance sidecar, preferring canonical `.artifact.provenance.json`."""
    if explicit_provenance_path is not None:
        return explicit_provenance_path.resolve() if explicit_provenance_path.is_file() else None
    canonical = provenance_sidecar_path(artifact_path)
    if canonical.is_file():
        return canonical.resolve()
    legacy = legacy_double_provenance_path(artifact_path)
    if legacy != canonical and legacy.is_file():
        return legacy.resolve()
    return None


def resolve_main_checkout(checkout: Path) -> Path:
    """Resolve the shared main mncs-compiler checkout (for custody lookup from linked worktrees)."""
    resolved = checkout.resolve()
    if (resolved / ".build/artifact-custody").is_dir():
        return resolved
    # Linked worktrees sit under <ws>/.worktrees/<campaign>/mncs-compiler
    for parent in resolved.parents:
        cand = parent / "mncs-compiler"
        if cand.is_dir() and (cand / ".build/artifact-custody").is_dir():
            return cand.resolve()
    return resolved


def load_verified_generation_catalog(checkout: Path = ROOT) -> list[dict[str, Any]]:
    """Load and digest-verify all verified fixed-point generations from SELF-HOST-MATRIX.json."""
    matrix_path = checkout / MATRIX_REL_PATH
    if not matrix_path.is_file():
        return []
    data = json.loads(matrix_path.read_text(encoding="utf-8"))
    out: list[dict[str, Any]] = []
    for ref in data.get("verified_fixed_point_generations", []):
        if not isinstance(ref, dict):
            continue
        gen_name = str(ref.get("generation") or "")
        ck = ref.get("campaign_key")
        c_entry = data.get(ck, {}) if isinstance(ck, str) else {}
        r_path = ref.get("evidence_artifact") or c_entry.get("evidence_artifact")
        r_exp_sha = ref.get("evidence_sha256") or c_entry.get("evidence_sha256")
        r_full = (checkout / r_path).resolve() if isinstance(r_path, str) and r_path else None
        r_present = bool(r_full and r_full.is_file())
        r_actual = file_sha256(r_full) if r_present and r_full else ""
        r_verified = bool(r_present and isinstance(r_exp_sha, str) and r_exp_sha and r_actual == r_exp_sha)
        out.append({
            "generation": gen_name,
            "campaign_key": ck,
            "manifest_sha256": ref.get("manifest_sha256"),
            "artifact_id": ref.get("artifact_id"),
            "artifact_sha256": ref.get("artifact_sha256"),
            "artifact_rel": c_entry.get("artifact_rel"),
            "stage1_to_stage2_rebuild": (
                str(c_entry.get("stage1_to_stage2_rebuild") or "UNKNOWN")
                if r_verified else (
                    "UNVERIFIED_RECEIPT_MISSING" if not r_present else "UNVERIFIED_RECEIPT_DIGEST_MISMATCH"
                )
            ),
            "evidence_artifact": r_path,
            "evidence_sha256": r_actual,
            "expected_sha256": r_exp_sha,
            "present": r_present,
            "digest_verified": r_verified,
            "corrections_incorporated": list(ref.get("corrections_incorporated") or []),
            "canonical_compiler_promotion_claimed": bool(
                c_entry.get("canonical_compiler_promotion_claimed", False)
            ),
        })
    return out


def _extract_receipt_artifact_record(
    receipt: dict[str, Any],
    expected_sha256: str,
) -> dict[str, Any]:
    """Find the artifact sub-record inside any generation's fixed-point receipt."""
    candidates: list[dict[str, Any]] = []
    for key in (
        "existing_generation",
        "rebuilt_generation",
        "existing_successor",
        "rebuilt_successor",
        "rebuilt_successor_artifact",
        "successor_compiler",
        "stage2_compiler_artifact",
    ):
        val = receipt.get(key)
        if isinstance(val, dict) and val.get("artifact_sha256"):
            candidates.append(val)
    for rec in candidates:
        if rec.get("artifact_sha256") == expected_sha256:
            return rec
    if candidates:
        raise GenerationVerificationError(
            f"receipt artifact_sha256 values {[c.get('artifact_sha256') for c in candidates]} "
            f"do not match expected {expected_sha256}"
        )
    raise GenerationVerificationError("fixed-point receipt contains no artifact_sha256 record")


def _extract_receipt_manifest_sha(receipt: dict[str, Any]) -> str | None:
    for path in (
        ("frozen_compiler_input", "manifest_sha256"),
        ("frozen_manifest", "compiler_source_manifest_sha256"),
        ("frozen_rebuild_input", "compiler_source_manifest_sha256"),
    ):
        cur: Any = receipt
        for key in path:
            cur = cur.get(key) if isinstance(cur, dict) else None
        if isinstance(cur, str) and cur:
            return cur
    return None


def _extract_receipt_origin_revision(receipt: dict[str, Any]) -> str | None:
    for key in ("sealing_compiler_revision", "compiler_revision"):
        val = receipt.get(key)
        if isinstance(val, str) and val:
            return val
    fci = receipt.get("frozen_compiler_input")
    if isinstance(fci, dict) and isinstance(fci.get("sealing_compiler_revision"), str):
        return fci["sealing_compiler_revision"]
    return None


def _extract_receipt_emitter_sha(receipt: dict[str, Any]) -> str | None:
    if isinstance(receipt.get("emitter_source_sha256"), str):
        return receipt["emitter_source_sha256"]
    fm = receipt.get("frozen_manifest")
    if isinstance(fm, dict) and isinstance(fm.get("emitter_source_sha256"), str):
        return fm["emitter_source_sha256"]
    fci = receipt.get("frozen_compiler_input")
    if isinstance(fci, dict):
        for row in fci.get("closure_sources", []):
            if isinstance(row, dict) and str(row.get("source_id", "")).endswith("vm_emit.mncs"):
                return row.get("sha256")
    return None


def _admit_with_canonical_vm(artifact_path: Path) -> tuple[bool, str | None, dict[str, Any]]:
    import sys
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    import test_native_decl_vm_emit as decl_vm
    admit = decl_vm.batch._admit_artifact(artifact_path)
    ok = bool(admit.get("ok"))
    aid = admit.get("output", {}).get("artifact_id") if ok else None
    return ok, aid, admit


def resolve_compiler_generation(
    generation: str = "latest",
    *,
    checkout: Path = ROOT,
    custody_root: Path | None = None,
    compiler_artifact_path: Path | None = None,
    compiler_provenance_path: Path | None = None,
    expected_artifact_sha256: str | None = None,
    compiler_role: str | None = None,
    development_candidate: bool = False,
    verify_vm_admission: bool = True,
    admit_fn: Any = None,
) -> dict[str, Any]:
    """Resolve and strictly verify a compiler generation or explicit development candidate.

    When `development_candidate=False` and a named/latest verified generation is
    selected (or an explicit artifact matches a verified generation), every
    provenance invariant is enforced:
    - matrix entry and receipt digest verification,
    - artifact SHA-256 and artifact_id agreement across matrix, receipt, provenance, and disk,
    - frozen source manifest SHA-256 agreement,
    - canonical VM admission (when verify_vm_admission=True).
    """
    checkout = checkout.resolve()
    main_root = custody_root.resolve() if custody_root is not None else resolve_main_checkout(checkout)
    admit_checker = admit_fn or _admit_with_canonical_vm

    if development_candidate:
        if compiler_artifact_path is None:
            raise GenerationVerificationError("development_candidate requires explicit compiler_artifact_path")
        art_path = compiler_artifact_path.resolve()
        if not art_path.is_file():
            raise GenerationVerificationError(f"development candidate artifact missing: {art_path}")
        actual_sha = file_sha256(art_path)
        if expected_artifact_sha256 is not None and actual_sha != expected_artifact_sha256:
            raise GenerationVerificationError(
                f"development candidate SHA-256 mismatch: actual={actual_sha} expected={expected_artifact_sha256}"
            )
        prov_path = resolve_provenance_path(art_path, compiler_provenance_path)
        prov_data = None
        if compiler_provenance_path is not None and prov_path is None:
            raise GenerationVerificationError(f"explicit provenance file missing: {compiler_provenance_path}")
        if prov_path is not None:
            prov_data = json.loads(prov_path.read_text(encoding="utf-8"))
            if prov_data.get("artifact_sha256") != actual_sha:
                raise GenerationVerificationError(
                    f"candidate provenance SHA-256 mismatch: {prov_data.get('artifact_sha256')} != {actual_sha}"
                )
        artifact_id = prov_data.get("artifact_id") if isinstance(prov_data, dict) else None
        vm_admission_status = "SKIPPED"
        if verify_vm_admission:
            ok, admitted_id, admit_detail = admit_checker(art_path)
            if not ok:
                raise GenerationVerificationError(f"development candidate failed VM admission: {admit_detail}")
            if artifact_id is not None and admitted_id != artifact_id:
                raise GenerationVerificationError(
                    f"development candidate artifact_id mismatch: admitted={admitted_id} prov={artifact_id}"
                )
            artifact_id = admitted_id
            vm_admission_status = "PASS"
        return {
            "generation": "development_candidate",
            "generation_kind": "development_candidate",
            "compiler_role": compiler_role or "development_candidate_unverified_fixed_point",
            "artifact_path": str(art_path),
            "provenance_path": str(prov_path) if prov_path else None,
            "provenance_verified": prov_data is not None,
            "artifact_id": artifact_id,
            "artifact_sha256": actual_sha,
            "origin_compiler_revision": (prov_data or {}).get("compiler_revision"),
            "origin_manifest_sha256": (prov_data or {}).get("compiler_source_manifest_sha256"),
            "emitter_source_sha256": file_sha256(checkout / "src/compiler/vm_emit.mncs"),
            "fixed_point_receipt": None,
            "canonical_vm_admission": vm_admission_status,
            "corrections_incorporated": [],
            "canonical_compiler_promotion_claimed": False,
        }

    catalog = load_verified_generation_catalog(checkout)
    if not catalog:
        raise GenerationVerificationError(
            f"no verified_fixed_point_generations found in {checkout / MATRIX_REL_PATH}"
        )

    # Select target catalog entry
    selected_entry: dict[str, Any] | None = None
    if compiler_artifact_path is not None:
        # Match explicit artifact path against verified catalog by SHA-256 or requested generation
        art_path_candidate = compiler_artifact_path.resolve()
        if not art_path_candidate.is_file():
            raise GenerationVerificationError(f"compiler artifact missing: {art_path_candidate}")
        disk_sha = file_sha256(art_path_candidate)
        if expected_artifact_sha256 is not None and disk_sha != expected_artifact_sha256:
            raise GenerationVerificationError(
                f"compiler artifact SHA-256 mismatch: actual={disk_sha} expected={expected_artifact_sha256}"
            )
        for entry in catalog:
            if entry.get("artifact_sha256") == disk_sha:
                selected_entry = entry
                break
        if selected_entry is None:
            raise GenerationVerificationError(
                f"artifact {art_path_candidate} (sha256={disk_sha}) does not match any verified "
                f"fixed-point generation in {MATRIX_REL_PATH}; pass development_candidate=True "
                "explicitly for unverified development artifacts"
            )
    else:
        if generation == "latest":
            verified_entries = [e for e in catalog if e.get("digest_verified")]
            if not verified_entries:
                raise GenerationVerificationError(
                    "no digest-verified fixed-point generation available for 'latest'"
                )
            selected_entry = verified_entries[-1]
        else:
            canonical_name = GENERATION_ALIASES.get(generation, generation)
            for entry in catalog:
                if entry.get("generation") == canonical_name:
                    selected_entry = entry
                    break
            if selected_entry is None:
                available = [e.get("generation") for e in catalog]
                raise GenerationVerificationError(
                    f"unknown compiler generation {generation!r}; available: {available}"
                )

    # 1. Enforce receipt presence and digest verification
    if not selected_entry["present"]:
        raise GenerationVerificationError(
            f"fixed-point receipt missing for {selected_entry['generation']}: "
            f"{selected_entry['evidence_artifact']}"
        )
    if not selected_entry["digest_verified"]:
        raise GenerationVerificationError(
            f"fixed-point receipt digest mismatch for {selected_entry['generation']}: "
            f"actual={selected_entry['evidence_sha256']} expected={selected_entry['expected_sha256']}"
        )
    if selected_entry["stage1_to_stage2_rebuild"] != "PASS_BYTE_IDENTICAL_FIXED_POINT":
        raise GenerationVerificationError(
            f"generation {selected_entry['generation']} rebuild status is "
            f"{selected_entry['stage1_to_stage2_rebuild']!r}, not PASS_BYTE_IDENTICAL_FIXED_POINT"
        )

    receipt_rel = str(selected_entry["evidence_artifact"])
    receipt_path = (checkout / receipt_rel).resolve()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    gen_name = selected_entry["generation"]
    expected_sha = str(selected_entry["artifact_sha256"])
    if expected_artifact_sha256 is not None and expected_artifact_sha256 != expected_sha:
        raise GenerationVerificationError(
            f"expected_artifact_sha256 {expected_artifact_sha256} disagrees with matrix "
            f"SHA-256 {expected_sha} for generation {gen_name}"
        )

    # 2. Verify receipt artifact record agrees with matrix
    rec_art = _extract_receipt_artifact_record(receipt, expected_sha)
    expected_id = str(selected_entry["artifact_id"])
    if rec_art.get("artifact_id") and rec_art["artifact_id"] != expected_id:
        raise GenerationVerificationError(
            f"receipt artifact_id {rec_art['artifact_id']} disagrees with matrix {expected_id}"
        )
    expected_manifest_sha = str(selected_entry["manifest_sha256"] or "")
    rec_manifest_sha = _extract_receipt_manifest_sha(receipt)
    if rec_manifest_sha and expected_manifest_sha and rec_manifest_sha != expected_manifest_sha:
        raise GenerationVerificationError(
            f"receipt manifest_sha256 {rec_manifest_sha} disagrees with matrix {expected_manifest_sha}"
        )
    origin_manifest_sha = expected_manifest_sha or rec_manifest_sha

    # 3. Resolve artifact path and verify on-disk digest
    if compiler_artifact_path is not None:
        art_path = compiler_artifact_path.resolve()
    else:
        art_path = None
        if isinstance(rec_art.get("artifact_path"), str) and Path(rec_art["artifact_path"]).is_file():
            art_path = Path(rec_art["artifact_path"]).resolve()
        else:
            rel = selected_entry.get("artifact_rel") or HISTORICAL_ARTIFACT_REL_FALLBACKS.get(gen_name)
            if isinstance(rel, str):
                rel_path = Path(rel)
                if (not rel_path.is_absolute() and ".." not in rel_path.parts
                        and rel_path.parts[:2] == (".build", "artifact-custody")):
                    cand = (main_root / rel_path).resolve()
                    if cand.is_relative_to((main_root / ".build/artifact-custody").resolve()) and cand.is_file():
                        art_path = cand
        if art_path is None or not art_path.is_file():
            raise GenerationVerificationError(
                f"custodied artifact missing for verified generation {gen_name}"
            )

    actual_sha = file_sha256(art_path)
    if actual_sha != expected_sha:
        raise GenerationVerificationError(
            f"artifact SHA-256 mismatch for {gen_name}: actual={actual_sha} expected={expected_sha}"
        )

    # 4. Require and strictly verify provenance sidecar
    if compiler_provenance_path is not None:
        prov_path = compiler_provenance_path.resolve()
        if not prov_path.is_file():
            raise GenerationVerificationError(
                f"requested provenance sidecar missing for {gen_name}: {prov_path}"
            )
    else:
        prov_path = resolve_provenance_path(art_path)
        if prov_path is None and isinstance(rec_art.get("provenance_path"), str):
            rec_prov = Path(rec_art["provenance_path"])
            if rec_prov.is_file():
                prov_path = rec_prov.resolve()
        if prov_path is None:
            raise GenerationVerificationError(
                f"provenance sidecar missing for verified generation {gen_name} "
                f"(expected {provenance_sidecar_path(art_path)})"
            )

    try:
        prov_data = json.loads(prov_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GenerationVerificationError(
            f"provenance sidecar unreadable or invalid JSON for {gen_name}: {prov_path}"
        ) from exc
    if not isinstance(prov_data, dict):
        raise GenerationVerificationError(f"provenance sidecar must be a JSON object: {prov_path}")

    if prov_data.get("artifact_sha256") != actual_sha:
        raise GenerationVerificationError(
            f"provenance artifact_sha256 mismatch for {gen_name}: "
            f"prov={prov_data.get('artifact_sha256')} actual={actual_sha}"
        )
    if prov_data.get("artifact_id") != expected_id:
        raise GenerationVerificationError(
            f"provenance artifact_id mismatch for {gen_name}: "
            f"prov={prov_data.get('artifact_id')} expected={expected_id}"
        )
    prov_manifest_sha = prov_data.get("compiler_source_manifest_sha256")
    if origin_manifest_sha and prov_manifest_sha != origin_manifest_sha:
        raise GenerationVerificationError(
            f"provenance manifest_sha256 mismatch for {gen_name}: "
            f"prov={prov_manifest_sha} expected={origin_manifest_sha}"
        )
    origin_manifest_sha = origin_manifest_sha or prov_manifest_sha
    if not origin_manifest_sha:
        raise GenerationVerificationError(f"missing origin_manifest_sha256 for {gen_name}")

    # 5. Canonical VM admission check
    vm_admission_status = "SKIPPED"
    if verify_vm_admission:
        ok, admitted_id, admit_detail = admit_checker(art_path)
        if not ok:
            raise GenerationVerificationError(
                f"verified generation {gen_name} failed canonical VM admission: {admit_detail}"
            )
        if admitted_id != expected_id:
            raise GenerationVerificationError(
                f"canonical VM admitted artifact_id {admitted_id} != expected {expected_id}"
            )
        vm_admission_status = "PASS"

    origin_rev = (
        prov_data.get("sealing_compiler_revision")
        or prov_data.get("compiler_revision")
        or _extract_receipt_origin_revision(receipt)
    )
    emitter_sha = _extract_receipt_emitter_sha(receipt) or file_sha256(checkout / "src/compiler/vm_emit.mncs")
    role = compiler_role
    if not role or role == "frozen_stage2_4096_1024":
        role = f"{gen_name}_fixed_point_4096_1024"

    return {
        "generation": gen_name,
        "generation_kind": "verified_fixed_point_generation",
        "compiler_role": role,
        "artifact_path": str(art_path),
        "provenance_path": str(prov_path),
        "provenance_verified": True,
        "artifact_id": expected_id,
        "artifact_sha256": actual_sha,
        "origin_compiler_revision": origin_rev,
        "origin_manifest_sha256": origin_manifest_sha,
        "emitter_source_sha256": emitter_sha,
        "fixed_point_receipt": {
            "path": receipt_rel,
            "sha256": selected_entry["evidence_sha256"],
        },
        "canonical_vm_admission": vm_admission_status,
        "corrections_incorporated": selected_entry["corrections_incorporated"],
        "canonical_compiler_promotion_claimed": selected_entry["canonical_compiler_promotion_claimed"],
    }
