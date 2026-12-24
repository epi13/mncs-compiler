#!/usr/bin/env python3
"""Independently verify the retained Gen 8 compiler, receipts and history."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import compiler_generations as cg
import compiler_succession as cs
ROOT=Path(__file__).resolve().parent.parent
E=ROOT/"evidence"
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()
def main():
    q=json.loads((E/"phase3-gen8-production-qualification-20261224.json").read_text())
    assert q["qualification_passed"]
    for rec in q["component_receipts"].values():
        assert sha(ROOT/rec["path"])==rec["sha256"],rec
    catalog=cg.load_verified_generation_catalog(ROOT)
    history=[]
    for entry in catalog:
        assert entry["digest_verified"]
        v=cg.resolve_compiler_generation(entry["generation"],checkout=ROOT,
            verify_vm_admission=entry["generation"]=="gen8_839a18e71119")
        assert v["artifact_sha256"]==entry["artifact_sha256"] and v["provenance_verified"]
        history.append({"generation":entry["generation"],"artifact_sha256":v["artifact_sha256"],
            "receipt_sha256":entry["evidence_sha256"],"provenance_verified":True,
            "vm_admission":v["canonical_vm_admission"]})
    assert history[-1]["generation"]=="gen8_839a18e71119"
    frozen=cs.freeze_compiler_closure(sealing_compiler_revision="b33b101fdb286fb14143aef0f78253d0dac47684")
    assert frozen["manifest_sha256"]==q["compiler_under_test"]["manifest_sha256"]
    m=json.loads((ROOT/"artifacts/gen8/manifest.json").read_text())
    assert sha(ROOT/"artifacts/gen8/compiler.artifact.json.gz")==m["archive_sha256"]
    assert sha(ROOT/"artifacts/gen8/compiler.artifact.provenance.json")==m["provenance_sha256"]
    assert m["artifact_sha256"]==history[-1]["artifact_sha256"]
    out={"schema_version":"mncs.compiler.gen8-integrity/1","observed_at_utc":datetime.now(timezone.utc).isoformat(),
        "passed":True,"compiler_source_manifest_sha256":frozen["manifest_sha256"],
        "component_receipt_digests_verified":len(q["component_receipts"]),
        "archive_verified":True,"retained_generations":history}
    (E/"gen8-integrity-20261224.json").write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps({"passed":True,"retained_generations":len(history)},indent=2))
if __name__=="__main__": main()
