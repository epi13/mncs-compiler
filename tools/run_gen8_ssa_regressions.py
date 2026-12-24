#!/usr/bin/env python3
"""Run bounded SSA regressions relevant to Gen 8, with durable per-case logs."""
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
WORK=ROOT/".build/campaign-artifacts/gen8-regressions"
OUT=ROOT/"evidence/gen8-ssa-regression-suite-20261224.json"
CASES=["test_ssa_value_scale.py","test_ssa_post_match_loop_advance.py","test_gen8_sequence_replace_focused.py"]

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()

def main():
    WORK.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,RUST_MIN_STACK="16777216", MNCS_PROBE_TIMEOUT_SECONDS="480",
        MNCS_LIBRARY_PATH=str(ROOT/"src")+":"+str(ROOT.parent/"mncs-stdlib/library"),
        MNCS_PROBE_LIBRARY_MODULES="mncs.std.text_utf8.v1")
    prior={}
    if OUT.exists():
        prior={r["test"]:r for r in json.loads(OUT.read_text()).get("results",[])}
    rows=[]
    for case in CASES:
        log=WORK/(case+".log")
        old=prior.get(case)
        if (old and old["exit_code"]==0 and log.exists()
                and old["source_sha256"]==sha(ROOT/"tools"/case)
                and old["log_sha256"]==sha(log)):
            rows.append(dict(old,reused_verified_result=True))
            continue
        start=time.monotonic()
        with log.open("wb") as f:
            try:
                run=subprocess.run([sys.executable,"tools/"+case],cwd=ROOT,env=env,
                    stdout=f,stderr=subprocess.STDOUT,timeout=600)
                code=run.returncode
            except subprocess.TimeoutExpired:
                code=124
        rows.append({"test":case,"source_sha256":sha(ROOT/"tools"/case),
            "exit_code":code,"wall_seconds":round(time.monotonic()-start,3),"log_sha256":sha(log)})
        report={"schema_version":"mncs-compiler.gen8-ssa-regressions/1",
            "observed_at_utc":datetime.now(timezone.utc).isoformat(),"rust_min_stack_bytes":16777216, "probe_library_modules":env["MNCS_PROBE_LIBRARY_MODULES"],
            "results":rows,"passed":len(rows)==len(CASES) and all(r["exit_code"]==0 for r in rows)}
        OUT.write_text(json.dumps(report,indent=2)+"\n")
        print(case,code,flush=True)
    return 0 if report["passed"] else 1

if __name__=="__main__":
    raise SystemExit(main())
