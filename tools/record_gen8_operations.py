#!/usr/bin/env python3
"""Retain host resource samples and recovered operational friction for Gen 8."""
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
E=ROOT/"evidence"
LOG=ROOT/".build/campaign-artifacts/gen8-fixed-point-resource-monitor.jsonl"

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    rows=[json.loads(x) for x in LOG.read_text().splitlines() if x]
    assert rows
    retained=E/"gen8-fixed-point-resource-samples-20261224.jsonl"
    shutil.copyfile(LOG,retained)
    fp=json.loads((E/"stage2-gen8-839a18e71119-fixed-point-20261224.json").read_text())
    vm=fp["rebuilt_generation"]["generation_vm"]
    out={"schema_version":"mncs.compiler.gen8-operational-evidence/1",
        "observed_at_utc":datetime.now(timezone.utc).isoformat(),
        "session":"ses_ab6d78451164d572","campaign":"gen8-compiler-advancement-20261222",
        "resource_samples":{"path":str(retained.relative_to(ROOT)),"sha256":sha(retained),
            "count":len(rows),"first":rows[0]["sampled_at"],"last":rows[-1]["sampled_at"],
            "min_ram_available_bytes":min(x["ram_available_bytes"] for x in rows),
            "min_swap_free_bytes":min(x["swap_free_bytes"] for x in rows),
            "min_disk_available_bytes":min(x["disk_available_bytes"] for x in rows),
            "max_open_file_handles":max(x["open_file_handles"] for x in rows),
            "scope":"Host memory, swap, disk and system file table; process peak RSS is reported by the VM receipt."},
        "fixed_point_vm":{"steps":vm["steps"],"peak_rss_bytes":vm["peak_rss_bytes"],
            "max_memory_cells":vm["max_memory_cells"],"execution_wall_seconds":vm["execution_wall_seconds"]},
        "recovered_friction":[
            {"pressure":"CP-0031","observation":"The bound Gen8 Environment invocation outlasted the caller response window; a later MCP retry was rejected as potentially already delivered.",
             "recovery":"Authenticated continuation/resume and session-event readback found evt_1ab1a769a78cb380 with status ok and return code 0. The retained fixed-point report and both canonical VM admissions were verified without rerunning the compiler."},
            {"pressure":"CP-0032","observation":"Canonical decoder rejected the completed Gen8 artifact at its expansion bound.",
             "recovery":"Raised the bounded decoder envelope with boundary tests and admitted the retained artifact."},
            {"observation":"SSA regression probes initially lacked the declaration dependency closure and used stale interfaces; an unrestricted Cranelift probe reached its timeout.",
             "recovery":"Included decl_lex and decl_prove, selected bounded Cranelift roots, updated the count limit and prover module, and reused passing results."},
            {"observation":"An opt-in rollback precheck could not resolve a development candidate through the verified-generation application path.",
             "recovery":"Retest the canonical rollback path after recording the byte-identical fixed point."},
            {"pressure":"CP-0033","observation":"The newly selected crypto verification entrypoint was refused during SSA typing.",
             "recovery":"The previously covered crypto helper was separately requalified; the new refusal remains open."}]}
    (E/"gen8-operational-evidence-20261224.json").write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(out["resource_samples"],indent=2))
if __name__=="__main__":
    main()
