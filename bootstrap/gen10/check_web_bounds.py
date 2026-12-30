"""Verify every projected index in the pinned Web modules by function."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

cli, web = sys.argv[1:]
expected = {
    "method": ["byte_at", "token_valid"],
    "query": ["byte_at", "key_eq", "key_eq", "pairs_valid", "query_value"],
    "router": ["byte_at", "param_match", "prefix_eq", "prefix_eq", "route_match"],
    "uri": ["byte_at", "split_target"],
    "version": ["byte_at"],
}
subtractions = {"query": ["key_eq"], "router": ["param_match", "prefix_eq"]}
for module, functions in expected.items():
    source = Path(web) / "src" / "web" / (module + ".mncs")
    report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
    indices = [r for r in report["obligations"] if ":sequence-index-bounds:" in r["identity"]]
    if Counter(r["subject"].split("::")[1] for r in indices) != Counter(functions):
        raise SystemExit(f"Unexpected projection inventory in {module}")
    arithmetic = [r for r in report["obligations"] if ":integer-overflow:" in r["identity"]]
    ordered = [r["subject"].split("::")[1] for r in arithmetic
               if r["method"] == "language-ordered-unsigned-subtraction"]
    if sorted(ordered) != subtractions.get(module, []):
        raise SystemExit(f"Unexpected ordered subtraction proofs in {module}: {ordered}")
    for record in indices + arithmetic:
        if record["status"] != "PASS" or record["freshness"] != "current" or record.get("fallback"):
            raise SystemExit(f"Unproved Web operation {record['subject']}")
print("Verified 15 Web index obligations and three ordered subtractions across five modules")

# The caller guard proves the subtraction. The helper body supplies
# both copy limits. A separate append still lacks a destination bound.
source = Path(web) / "src/web/parser.mncs"
report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
chunk = [r for r in report["obligations"] if ":web.parser.v1::build_chunk::" in r["subject"]]
arithmetic = [r for r in chunk if ":integer-overflow:" in r["identity"]]
copies = [r for r in chunk if ":sequence-copy-bounds:" in r["identity"]]
if (len(arithmetic) != 1 or arithmetic[0]["status"] != "PASS"
        or arithmetic[0]["method"] != "language-ordered-unsigned-subtraction"
        or arithmetic[0].get("fallback") or arithmetic[0]["freshness"] != "current"
        or len(copies) != 1 or copies[0]["status"] != "PASS" or copies[0].get("fallback")
        or copies[0]["freshness"] != "current"
        or "mncs:0.2:function:web.parser.v1::clamp_take" not in copies[0]["dependencies"]):
    raise SystemExit(("unexpected Web suffix proofs", arithmetic, copies))
append = [r for r in report["obligations"] if ":web.parser.v1::stage_append::" in r["subject"]
          and ":sequence-copy-bounds:" in r["identity"]]
if len(append) != 1 or append[0]["status"] != "UNKNOWN" or not append[0].get("fallback"):
    raise SystemExit(("lost stage_append destination check", append))
print("Verified Web build_chunk subtraction and copy, retained stage_append check")

source = Path(web) / "src/web/encode.mncs"
report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
[emit] = [r for r in report["obligations"] if ":web.encode.v1::emit_span::" in r["subject"]
          and ":sequence-copy-bounds:" in r["identity"]]
if emit["status"] != "PASS" or emit["freshness"] != "current" or emit.get("fallback"):
    raise SystemExit(("unproved Web encoder copy", emit))
print("Verified Web emit_span source and destination windows")
