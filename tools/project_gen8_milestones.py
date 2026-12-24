#!/usr/bin/env python3
"""Project verified Gen 8 receipts into the semantic roadmap inputs."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".mncs/project-state.json"
EVIDENCE = ROOT / ".mncs/project-evidence.json"
FP = ROOT / "evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json"
QUAL = ROOT / "evidence/phase3-gen8-production-qualification-20261224.json"

def identity(value):
    return "sha256:" + hashlib.sha256(json.dumps(value,sort_keys=True,
        separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    fp, qual = json.loads(FP.read_text()), json.loads(QUAL.read_text())
    assert fp["status"] == "passed" and fp["layer_comparison"]["fixed_point_reached"]
    assert qual["generation"] == "gen8_839a18e71119"
    assert qual["qualification_passed"] is True
    state, evidence = json.loads(STATE.read_text()), json.loads(EVIDENCE.read_text())
    definitions = [
        ("gen8-fixed-point","Generation 8 compiler fixed point verified",[],FP,fp["schema_version"]),
        ("gen8-qualification","Generation 8 production qualification verified",
         ["mncs-compiler:gen8-fixed-point"],QUAL,qual["schema_version"])]
    ids = {"mncs-compiler:"+d[0] for d in definitions}
    state["milestones"] = [x for x in state["milestones"] if x["id"] not in ids]
    for key,title,deps,path,contract in definitions:
        state["milestones"].append({"id":"mncs-compiler:"+key,"title":title,
            "subject_slot":"intent","evidence":key,"dependencies":deps,"blockers":[]})
    subject = identity(state)
    for key,title,deps,path,contract in definitions:
        proof = {"schema_version":"mncs.semantic-evidence/1",
            "producer":"mncs-compiler:compiler-succession" if path == FP else "mncs-compiler:production-qualification",
            "subject_identity":subject,"verdict":"pass",
            "validation":{"contract":contract,"identity":"sha256:"+sha(path),"native_receipt":sha(path)}}
        proof["receipt_identity"] = identity(proof)
        evidence[key] = proof
    STATE.write_text(json.dumps(state,indent=2)+"\n")
    EVIDENCE.write_text(json.dumps(evidence,indent=2)+"\n")
    print("Projected verified Gen 8 receipts into roadmap inputs",subject)

if __name__ == "__main__":
    main()
