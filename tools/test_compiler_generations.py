#!/usr/bin/env python3
"""Focused unit tests for authoritative compiler-generation selection and provenance verification."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_generations as cg  # noqa: E402


def _fake_admit_ok(expected_id: str):
    def _admit(_path: Path):
        return True, expected_id, {"ok": True, "output": {"artifact_id": expected_id}}
    return _admit


def test_provenance_sidecar_path_never_doubles_artifact() -> None:
    p = Path("/tmp/foo.artifact.json")
    assert cg.provenance_sidecar_path(p) == Path("/tmp/foo.artifact.provenance.json")
    assert cg.legacy_double_provenance_path(p) == Path("/tmp/foo.artifact.artifact.provenance.json")
    assert cg.provenance_sidecar_path(Path("/tmp/bar.json")) == Path("/tmp/bar.artifact.provenance.json")


def test_live_latest_and_historical_generations_verify_cleanly() -> None:
    # Verify all historical/current verified generations on live checkout (skipping slow VM call via mock admit matching real IDs)
    catalog = cg.load_verified_generation_catalog(ROOT)
    assert len(catalog) >= 8, catalog
    assert catalog[-1]["generation"] == "gen8_839a18e71119", catalog[-1]
    for entry in catalog:
        assert entry["digest_verified"] is True, entry
        info = cg.resolve_compiler_generation(
            entry["generation"],
            checkout=ROOT,
            verify_vm_admission=True,
            admit_fn=_fake_admit_ok(entry["artifact_id"]),
        )
        assert info["generation"] == entry["generation"]
        assert info["generation_kind"] == "verified_fixed_point_generation"
        assert info["provenance_verified"] is True
        assert info["origin_manifest_sha256"] == entry["manifest_sha256"]
        assert info["fixed_point_receipt"]["path"] == entry["evidence_artifact"]
        assert info["fixed_point_receipt"]["sha256"] == entry["evidence_sha256"]
        assert info["canonical_vm_admission"] == "PASS"

    # Dynamic `latest` must resolve to the newest verified generation.
    latest = cg.resolve_compiler_generation(
        "latest",
        checkout=ROOT,
        verify_vm_admission=False,
    )
    assert latest["generation"] == catalog[-1]["generation"], latest
    assert latest["provenance_verified"] is True
    assert latest["provenance_path"].endswith("vm_emit_4096_1024_gen_839a18e71119.artifact.provenance.json")

    # Explicit historical selection still resolves gen6, gen5, gen4, gen3, and aliases cleanly
    gen6 = cg.resolve_compiler_generation("gen6_35b9065", checkout=ROOT, verify_vm_admission=False)
    assert gen6["generation"] == "gen6_35b9065"
    assert gen6["provenance_verified"] is True
    gen5 = cg.resolve_compiler_generation("gen5_c0a09e7", checkout=ROOT, verify_vm_admission=False)
    assert gen5["generation"] == "gen5_c0a09e7"
    assert gen5["provenance_verified"] is True
    gen4 = cg.resolve_compiler_generation("gen4_b5b93b4", checkout=ROOT, verify_vm_admission=False)
    assert gen4["generation"] == "gen4_b5b93b4"
    assert gen4["provenance_verified"] is True
    gen3 = cg.resolve_compiler_generation("gen3_17e820c", checkout=ROOT, verify_vm_admission=False)
    assert gen3["generation"] == "gen3_17e820c"
    assert gen3["provenance_verified"] is True
    alias1 = cg.resolve_compiler_generation("frozen_stage2", checkout=ROOT, verify_vm_admission=False)
    assert alias1["generation"] == "frozen_stage1_stage2_821d913"
    alias2 = cg.resolve_compiler_generation("corrected_successor", checkout=ROOT, verify_vm_admission=False)
    assert alias2["generation"] == "corrected_successor_a08ad74"


def _make_synthetic_checkout(tmp: Path) -> tuple[Path, Path, Path, dict]:
    ev_dir = tmp / "evidence"
    ev_dir.mkdir(parents=True)
    src_dir = tmp / "src/compiler"
    src_dir.mkdir(parents=True)
    (src_dir / "vm_emit.mncs").write_bytes(b"// emitter\n")
    cust_dir = tmp / ".build/artifact-custody/genX"
    cust_dir.mkdir(parents=True)

    art_path = cust_dir / "compiler.artifact.json"
    art_bytes = b'{"artifact_id":"sha256:art1","callables":[]}'
    art_path.write_bytes(art_bytes)
    art_sha = hashlib.sha256(art_bytes).hexdigest()

    manifest_sha = "a" * 64
    prov_path = cg.provenance_sidecar_path(art_path)
    prov_doc = {
        "artifact_sha256": art_sha,
        "artifact_id": "sha256:art1",
        "compiler_source_manifest_sha256": manifest_sha,
        "compiler_revision": "deadbeef",
    }
    prov_path.write_text(json.dumps(prov_doc), encoding="utf-8")

    rec_path = ev_dir / "genX.json"
    rec_doc = {
        "stage1_to_stage2_rebuild": "PASS_BYTE_IDENTICAL_FIXED_POINT",
        "sealing_compiler_revision": "deadbeef",
        "frozen_compiler_input": {"manifest_sha256": manifest_sha},
        "existing_generation": {
            "artifact_path": str(art_path),
            "provenance_path": str(prov_path),
            "artifact_id": "sha256:art1",
            "artifact_sha256": art_sha,
        },
    }
    rec_bytes = json.dumps(rec_doc).encode("utf-8")
    rec_path.write_bytes(rec_bytes)
    rec_sha = hashlib.sha256(rec_bytes).hexdigest()

    matrix = {
        "verified_fixed_point_generations": [{
            "generation": "genX",
            "campaign_key": "camp_genX",
            "manifest_sha256": manifest_sha,
            "artifact_id": "sha256:art1",
            "artifact_sha256": art_sha,
            "evidence_artifact": "evidence/genX.json",
            "evidence_sha256": rec_sha,
            "corrections_incorporated": ["fix1"],
        }],
        "camp_genX": {
            "stage1_to_stage2_rebuild": "PASS_BYTE_IDENTICAL_FIXED_POINT",
            "canonical_compiler_promotion_claimed": False,
            "evidence_artifact": "evidence/genX.json",
            "evidence_sha256": rec_sha,
        },
    }
    (ev_dir / "SELF-HOST-MATRIX.json").write_text(json.dumps(matrix), encoding="utf-8")
    return tmp, art_path, prov_path, prov_doc


def _expect_error(fn, substr: str) -> None:
    try:
        fn()
    except cg.GenerationVerificationError as exc:
        assert substr in str(exc), f"expected {substr!r} in {str(exc)!r}"
    else:
        raise AssertionError(f"expected GenerationVerificationError containing {substr!r}")


def test_rejects_missing_inconsistent_stale_and_substituted_provenance() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp, art_path, prov_path, prov_doc = _make_synthetic_checkout(Path(td))

        # Baseline passes
        ok = cg.resolve_compiler_generation(
            "latest", checkout=tmp, custody_root=tmp, admit_fn=_fake_admit_ok("sha256:art1"),
        )
        assert ok["provenance_verified"] is True

        # 1. Missing provenance sidecar rejected
        prov_path.unlink()
        _expect_error(
            lambda: cg.resolve_compiler_generation("latest", checkout=tmp, custody_root=tmp, verify_vm_admission=False),
            "provenance sidecar missing",
        )

        # 2. Substituted provenance (wrong artifact_sha256) rejected
        bad_sha = dict(prov_doc, artifact_sha256="0" * 64)
        prov_path.write_text(json.dumps(bad_sha), encoding="utf-8")
        _expect_error(
            lambda: cg.resolve_compiler_generation("latest", checkout=tmp, custody_root=tmp, verify_vm_admission=False),
            "provenance artifact_sha256 mismatch",
        )

        # 3. Stale manifest SHA in provenance rejected
        stale_manifest = dict(prov_doc, compiler_source_manifest_sha256="b" * 64)
        prov_path.write_text(json.dumps(stale_manifest), encoding="utf-8")
        _expect_error(
            lambda: cg.resolve_compiler_generation("latest", checkout=tmp, custody_root=tmp, verify_vm_admission=False),
            "provenance manifest_sha256 mismatch",
        )

        # 4. Inconsistent artifact_id in provenance rejected
        bad_id = dict(prov_doc, artifact_id="sha256:wrong")
        prov_path.write_text(json.dumps(bad_id), encoding="utf-8")
        _expect_error(
            lambda: cg.resolve_compiler_generation("latest", checkout=tmp, custody_root=tmp, verify_vm_admission=False),
            "provenance artifact_id mismatch",
        )

        # Restore valid provenance, then test tampered receipt digest
        prov_path.write_text(json.dumps(prov_doc), encoding="utf-8")
        (tmp / "evidence/genX.json").write_text('{"tampered": true}', encoding="utf-8")
        _expect_error(
            lambda: cg.resolve_compiler_generation("genX", checkout=tmp, custody_root=tmp, verify_vm_admission=False),
            "receipt digest mismatch",
        )

        # 5. Unverified artifact rejected unless development_candidate=True
        cand_path = tmp / "cand.artifact.json"
        cand_path.write_bytes(b'{"artifact_id":"sha256:cand"}')
        _expect_error(
            lambda: cg.resolve_compiler_generation(
                "latest", checkout=tmp, custody_root=tmp, compiler_artifact_path=cand_path, verify_vm_admission=False,
            ),
            "does not match any verified",
        )
        cand_info = cg.resolve_compiler_generation(
            "latest",
            checkout=tmp,
            custody_root=tmp,
            compiler_artifact_path=cand_path,
            development_candidate=True,
            admit_fn=_fake_admit_ok("sha256:cand"),
        )
        assert cand_info["generation_kind"] == "development_candidate"
        assert cand_info["fixed_point_receipt"] is None


def main() -> int:
    test_provenance_sidecar_path_never_doubles_artifact()
    test_live_latest_and_historical_generations_verify_cleanly()
    test_rejects_missing_inconsistent_stale_and_substituted_provenance()
    print("test_compiler_generations: ALL 3 TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
