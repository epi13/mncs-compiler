"""Regression cases for interval joins and conservative loop fallback."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

source = Path(__file__).with_name("proof_joins.mncs")
records = json.loads(subprocess.check_output([sys.argv[1], "obligations", str(source)]))["obligations"]
result = subprocess.run([sys.argv[1], "verify", str(source)], stdout=subprocess.PIPE)
if result.returncode != 1:
    raise SystemExit("Expected unresolved obligations to retain verification failure")
verified = json.loads(result.stdout)
if any(o["status"] == "FAIL" for o in verified):
    raise SystemExit("Unexpected failed obligation")
if Counter((o["identity"], o["status"]) for o in records) != Counter(
        (o["obligation"], o["status"]) for o in verified):
    raise SystemExit("Generated and verified obligations disagree")

expected = Counter()
for name in ("choose", "looped"):
    expected[name, "PASS", "language-binary64-finite"] = 1
for name in ("split", "split_loop"):
    expected[name, "PASS", "language-binary64-finite"] = 2
for name in ("zero_arm", "bad_pair", "cancellation"):
    expected[name, "PASS", "language-binary64-finite"] = 2 if name == "cancellation" else 1
    expected[name, "UNKNOWN", "symbolic-float-finite"] = 1
for name in ("pole", "unstable", "risk"):
    expected[name, "UNKNOWN", "symbolic-float-finite"] = 1
expected["growing", "PASS", "language-binary64-finite"] = 2
for name in ("bounds", "outside"):
    expected[name, "PASS", "language-range-arithmetic-sound"] = 1
expected["bounds", "PASS", "language-exact-sequence-range"] = 1
expected["outside", "UNKNOWN", "runtime-checked-sequence-index"] = 1
actual = Counter()
for record in records:
    name = record["subject"].split("::")[1]
    if "float-finite:" in record["identity"] or (
        name in ("bounds", "outside") and record["method"] not in
        ("body-machine-intent", "language-explicit-Wrapping-semantics")
    ):
        actual[name, record["status"], record["method"]] += 1
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"Verified {sum(actual.values())} arithmetic and bounds records across selections and loops")
