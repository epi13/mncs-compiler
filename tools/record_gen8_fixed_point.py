#!/usr/bin/env python3
"""Record Gen 8 only after independently checking the VM fixed-point receipt."""
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
import compiler_generations as cg

ROOT = Path(__file__).resolve().parent.parent
GEN = "gen8_839a18e71119"
MANIFEST = "839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e"
ART_SHA = "3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"
BUILD = ROOT / "evidence/stage2-gen8-839a18e71119-build-20261224.json"
FP = ROOT / ".build/campaign-artifacts/gen8-fixed-point.json"
RECEIPT = ROOT / "evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json"
MATRIX = ROOT / "evidence/SELF-HOST-MATRIX.json"
KEY = "stage2_gen8_839a18e71119_fixed_point_20261224"

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()

def project_rel(path):
    path = Path(path)
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        # Environment receipts use the host path while Control exposes the same checkout at /workspace.
        parts = path.parts
        matches = [i for i, part in enumerate(parts) if part == "mncs-compiler"]
        if not matches:
            raise
        return str(Path(*parts[matches[-1] + 1:]))

def main():
    build = json.loads(BUILD.read_text())
    fp = json.loads(FP.read_text())
    assert fp["status"] == "passed" and fp["stage1_to_stage2_rebuild"] == "PASS_BYTE_IDENTICAL_FIXED_POINT"
    assert all(fp["layer_comparison"][k] for k in ("wire_results_equal","return_digest_equal",
        "artifact_id_equal","sealed_length_equal","sealed_bytes_equal","inventory_equal","fixed_point_reached"))
    f = build["frozen_compiler_input"]
    assert f["manifest_sha256"] == MANIFEST
    old, new = fp["existing_generation"], fp["rebuilt_generation"]
    assert old["artifact_sha256"] == new["artifact_sha256"] == ART_SHA
    assert old["artifact_id"] == new["artifact_id"]
    a, b = Path(old["artifact_path"]), Path(new["artifact_path"])
    assert sha(a) == sha(b) == ART_SHA
    ok, aid, detail = cg._admit_with_canonical_vm(a)
    assert ok and aid == old["artifact_id"], detail
    ok, aid, detail = cg._admit_with_canonical_vm(b)
    assert ok and aid == new["artifact_id"], detail
    matrix_bytes = MATRIX.read_bytes()
    m = json.loads(matrix_bytes)
    assert KEY not in m and not any(x["generation"] == GEN for x in m["verified_fixed_point_generations"])
    parent = m["verified_fixed_point_generations"][-1]
    assert parent["generation"] == "gen7_e16b2a4"
    assert build["parent_compiler"]["artifact_sha256"] == parent["artifact_sha256"]
    prev = m[parent["campaign_key"]]
    bvm = build["build_result"]["generation_vm"]
    fvm = new["generation_vm"]
    pvm = prev["rebuilt_generation"]["generation_vm"]
    assert fvm["producer_artifact_sha256"] == ART_SHA
    def reduction(a,b):
        return round((1-b/a)*100, 3)
    perf = {"same_manifest_step_reduction_pct":reduction(bvm["steps"],fvm["steps"]),
        "same_manifest_wall_reduction_pct":reduction(bvm["execution_wall_seconds"],fvm["execution_wall_seconds"]),
        "same_manifest_cell_delta_pct":round((fvm["max_memory_cells"]/bvm["max_memory_cells"]-1)*100,3),
        "vs_gen7_self_rebuild_step_reduction_pct":reduction(pvm["steps"],fvm["steps"]),
        "vs_gen7_self_rebuild_wall_reduction_pct":reduction(pvm["execution_wall_seconds"],fvm["execution_wall_seconds"]),
        "comparison_note":"Same-manifest compares Gen 7 and Gen 8 producers on the Gen 8 closure. Gen 7 self-rebuild used its own earlier closure."}
    shutil.copyfile(FP, RECEIPT)
    receipt_sha = sha(RECEIPT)
    corrections = list(prev["incorporated_corrections"]) + [
        "ssa_chunked_instruction_walks_8192_value_envelope",
        "artifact_codec_bounded_expansion_9000000_nodes",
        "native_c11_gen8_fixed_point"]
    m[KEY] = {"kind":"stage2-gen8-fixed-point","observed_at":datetime.now(timezone.utc).isoformat(),
        "generation":GEN,"parent_generation":parent["generation"],
        "parent_artifact_sha256":parent["artifact_sha256"],
        "sealing_compiler_revision":f["sealing_compiler_revision"],
        "driver_compiler_revision":f["driver_compiler_revision"],
        "compiler_source_manifest_sha256":MANIFEST,"module_count":f["module_count"],
        "total_pages":f["total_pages"],"specialization":"<4096,1024>",
        "artifact_rel":project_rel(a),"artifact_id":old["artifact_id"],"artifact_sha256":ART_SHA,
        "build1_receipt":str(BUILD.relative_to(ROOT)),"build1_receipt_sha256":sha(BUILD),
        "build1_from_parent":bvm,"rebuilt_generation":new,
        "self_rebuild_performance_vs_parent":perf,"layer_comparison":fp["layer_comparison"],
        "incorporated_corrections":corrections,"environment_session_id":"ses_ab6d78451164d572",
        "stage1_claimed":True,"stage2_claimed":True,
        "stage1_to_stage2_rebuild":"PASS_BYTE_IDENTICAL_FIXED_POINT",
        "canonical_compiler_promotion_claimed":False,
        "evidence_artifact":str(RECEIPT.relative_to(ROOT)),"evidence_sha256":receipt_sha}
    m["verified_fixed_point_generations"].append({"generation":GEN,"campaign_key":KEY,
        "manifest_sha256":MANIFEST,"artifact_id":old["artifact_id"],"artifact_sha256":ART_SHA,
        "evidence_artifact":str(RECEIPT.relative_to(ROOT)),"evidence_sha256":receipt_sha,
        "corrections_incorporated":corrections})
    MATRIX.write_text(json.dumps(m,indent=2)+"\n")
    try:
        verified = cg.resolve_compiler_generation(GEN, checkout=ROOT, verify_vm_admission=True)
        assert verified["artifact_sha256"] == ART_SHA
    except BaseException:
        MATRIX.write_bytes(matrix_bytes)
        raise
    print(json.dumps(perf,indent=2))

if __name__ == "__main__":
    main()
