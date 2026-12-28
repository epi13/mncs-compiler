"""Check actual obligation records from the provisioned Gen-10 executable."""
import json
from pathlib import Path
import subprocess
import sys
from collections import Counter

source = Path(__file__).with_name("static_proofs.mncs")
records = json.loads(subprocess.check_output(
    [sys.argv[1], "obligations", str(source)]
))["obligations"]
expected = Counter()
for name, count in (("finite", 2), ("compare", 1), ("trig", 2)):
    expected[name, "PASS", "language-binary64-finite"] = count
for name in ("singular", "opaque", "excessive"):
    expected[name, "UNKNOWN", "symbolic-float-finite"] = 1
for name in ("inside", "outside"):
    expected[name, "PASS", "language-range-arithmetic-sound"] = 1
    expected[name, "PASS", "language-explicit-Wrapping-semantics"] = 1
expected["unbounded", "UNKNOWN", "symbolic-Checked"] = 1
expected["inside", "PASS", "language-exact-sequence-range"] = 1
expected["outside", "UNKNOWN", "runtime-checked-sequence-index"] = 1

actual = Counter()
for record in records:
    actual[record["subject"].split("::")[1], record["status"], record["method"]] += 1
    passed = record["status"] == "PASS"
    if passed != (record["freshness"] == "current") or passed == bool(record.get("fallback")):
        raise SystemExit(f"Inconsistent evidence {record}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"{len(records)} static proof records verified")
