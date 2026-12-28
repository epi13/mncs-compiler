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
