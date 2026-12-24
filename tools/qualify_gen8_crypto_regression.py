#!/usr/bin/env python3
"""Requalify the previously covered crypto helper after corpus entrypoint selection changed."""
import hashlib
import json
from pathlib import Path
import ecosystem_gen7_expansion as engine

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".build/campaign-artifacts"
ART = ROOT / ".build/artifact-custody/compiler-succession/gen-839a18e71119-from-93a3e0c68825/vm_emit_4096_1024_gen_839a18e71119.artifact.json"
SHA = "3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()

def main():
    assert sha(ART) == SHA
    corpus=json.loads((WORK/"gen8-stage0-corpus.json").read_text())
    proof=json.loads((WORK/"gen8-stage0-corpus.sources.json").read_text())
    assert sha(WORK/"gen8-stage0-corpus.json") == proof["corpus_sha256"]
    item=next(x for x in corpus["targets"] if x["module"]=="mncs.crypto.sig")
    paths=[Path(p) for _,p in item["source_paths"]]
    for p in paths:
        assert sha(p)==proof["source_sha256"][str(p)]
    root=paths[-1]
    assert root.name=="sig.mncs", paths
    src=root.read_text()
    index=engine.nt_bridge.build_workspace_module_index(engine.g6._resolve_ws(ROOT))
    deps,_,missing=engine.nt_bridge.resolve_transitive_closure(src,module_index=index)
    assert not missing
    cases=[]
    for n,seed in ((32,0),(33,1),(48,17),(64,255)):
        v={"sequence":{"values":[{"byte":{"value":(seed+i*7)%256}} for i in range(n)]}}
        cases.append((f"length_{n}",[v]))
    vm=Path(engine.hosted.BATCH.single_emit.VM_BIN).resolve()
    results=engine.g6._stage0_eval_cases("mncs.crypto.sig",src,deps,"take32",cases,vm)
    assert len(results)==4 and all(x["oracle"]["status"]=="returned" for x in results), str(results)[:500]
    item["entrypoint"]={"function":"take32","callable":"mncs:0.2:function:mncs.crypto.sig::take32",
        "input_count":1,"cases":results,"stage0_returned_cases":4}
    subset=WORK/"gen8-crypto-regression-corpus.json"
    subset.write_text(json.dumps({"stage0_oracle_revision":corpus["stage0_oracle_revision"],
        "ecosystem_inventory_sha256":corpus["ecosystem_inventory_sha256"],
        "skipped_candidates":[],"targets":[item]},indent=2)+"\n")
    report=engine.run_gen7_ecosystem_qualification(compiler_artifact=ART,
        generation="gen8_839a18e71119",workers=1,load_stage0_corpus=subset)
    report["regression_provenance"]={"corpus_sha256":sha(subset),
        "source_sha256":{str(p):sha(p) for p in paths},
        "reason":"Revalidate prior entrypoint independently of the newly selected verify_status target."}
    out=ROOT/"evidence/gen8-crypto-helper-regression-20261224.json"
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report["summary"]))
    return 0 if report["summary"]["targets_passed"]==1 else 1

if __name__=="__main__":
    raise SystemExit(main())
