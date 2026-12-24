#!/usr/bin/env python3
"""Bounded sequence-replacement SSA regression with Stage-0 and VM parity."""
import copy
import json
import os
import tempfile
from pathlib import Path
import test_ssa_sequence_replace as old
from test_ssa_sequence_length import Probe, call, decode, field, wire_linked, run_batch, vm_to_wire, TYPE_ARGS, STEP_BUDGET

ROOT=Path(__file__).resolve().parent.parent
def main():
    os.environ.setdefault("RUST_MIN_STACK","16777216")
    prove=Probe(old.PROVE_MODULE,["prove_unit"],backend="reference_interpreter",timeout_seconds=180)
    decl=Probe(old.DECL_MODULE,["local_nominal_type_identities"],backend="reference_interpreter",timeout_seconds=180)
    flow=Probe(old.FLOW_MODULE,["lower_unit"],backend="reference_interpreter",timeout_seconds=180)
    ssa=Probe(old.SSA_MODULE,["lower_value_ssa","verify_function"],backend="cranelift",
        backend_roots=["lower_value_ssa","verify_function"],timeout_seconds=420)
    rows=[]; calls=[]; expectations=[]
    try:
        for name,src,expected,oracle_expected in old.SMALL_CASES:
            args=old.paged_args(src.encode())
            proof=call(prove,old.PROVE_MODULE,"prove_unit",args)["returned"][0]
            assert decode(proof)["ok"]
            nom=call(decl,old.DECL_MODULE,"local_nominal_type_identities",[*args,field(proof,"unit")])["returned"][0]
            cfg=call(flow,old.FLOW_MODULE,"lower_unit",args)["returned"][0]
            oracle=ssa.send({"ssa":src})["ssa"]
            count=sum(1 for fn in oracle["functions"] for b in fn["blocks"] for i in b["instructions"] if "SequenceReplace" in i["kind"])
            assert count==oracle_expected,(name,count,oracle_expected)
            lowered=call(ssa,old.SSA_MODULE,"lower_value_ssa",[*args,cfg,nom])["returned"][0]
            d=decode(lowered)
            assert d["valid"] and d["unsupported_block_count"]==0 and d["function_count"]==d["verified_function_count"]
            fns=wire_linked(field(lowered,"functions")); n=0; bad=None
            for fn in fns:
                assert call(ssa,old.SSA_MODULE,"verify_function",[*args,fn])["returned"][0]=={"boolean":{"value":True}}
                for blk in wire_linked(field(fn,"blocks")):
                    for ins in wire_linked(field(blk,"instructions")):
                        if field(ins,"kind")["integer"]["value"]==19:
                            assert field(ins,"operator")["integer"]["value"]==10 and field(ins,"argc")["integer"]["value"]==3
                            n+=1
                if bad is None:
                    candidate=copy.deepcopy(fn)
                    for blk in wire_linked(field(candidate,"blocks")):
                        for ins in wire_linked(field(blk,"instructions")):
                            if field(ins,"kind")["integer"]["value"]==19:
                                field(ins,"operator")["integer"]["value"]=999
                                bad=candidate
                                break
                        if bad is not None: break
            assert n==expected,(name,n,expected)
            if bad is not None:
                assert call(ssa,old.SSA_MODULE,"verify_function",[*args,bad])["returned"][0]=={"boolean":{"value":False}}
                calls.append({"id":"tamper:"+name,"function":"verify_function","args":[*args,bad],"type_args":TYPE_ARGS,"step_budget":STEP_BUDGET})
                expectations.append(("boolean",False))
            calls.append({"id":"lower:"+name,"function":"lower_value_ssa","args":[*args,cfg,nom],"type_args":TYPE_ARGS,"step_budget":STEP_BUDGET})
            expectations.append(("ssa",d))
            rows.append({"case":name,"stage0_replaces":count,"native_replaces":n,"tamper_rejected":bad is not None})
        artifact=ssa.send({"emit_vm_artifact":{"module":old.SSA_MODULE}})["artifact"]
    finally:
        for probe in (ssa,flow,decl,prove): probe.close()
    with tempfile.TemporaryDirectory(prefix="gen8-seqreg-") as td:
        p=Path(td); art=p/"ssa.json"; art.write_text(json.dumps(artifact,sort_keys=True)+"\n")
        result,wall,rss,_,_=run_batch(art,calls,p,module=old.SSA_MODULE)
    for r,(kind,expected) in zip(result["results"],expectations,strict=True):
        assert r["outcome"]=={"kind":"completed"},r
        value=vm_to_wire(r["record"]["returned"][0])
        assert (decode(value)==expected if kind=="ssa" else value=={"boolean":{"value":expected}}),(r["id"],kind)
    report={"schema_version":"mncs.compiler.gen8-sequence-replace-focused/1","passed":True,
        "cases":rows,"canonical_vm_cases":len(calls),"canonical_vm_agreement":True,
        "ssa_artifact_id":artifact["artifact_id"],"vm_wall_seconds":round(wall,3),"vm_peak_rss_kib":rss}
    out=ROOT/"evidence/gen8-sequence-replace-focused-20261224.json"
    out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({"passed":True,"cases":len(rows),"canonical_vm_cases":len(calls)}))
if __name__=="__main__": main()
