"""Check actual obligation records from the provisioned Gen-10 executable."""

import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

source = Path(__file__).with_name("static_proofs.mncs")
cli = shutil.which(sys.argv[1])
if not cli:
    raise SystemExit("Gen-10 missing from PATH")
binary = hashlib.sha256(Path(cli).read_bytes()).hexdigest()
records = json.loads(
    subprocess.check_output([cli, "obligations", str(source)], timeout=60)
)["obligations"]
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
    if passed != (record["freshness"] == "current") or passed == bool(
        record.get("fallback")
    ):
        raise SystemExit(f"Inconsistent evidence {record}")
if actual != expected:
    raise SystemExit(
        f"Gen-10 proof mismatch for {Path(cli).resolve()} (sha256 {binary})\n"
        f"Missing {expected - actual}, unexpected {actual - expected}"
    )
print(f"{len(records)} static proof records verified")
print(
    json.dumps(
        {
            "sha256": binary,
            "checks": len(records),
            "results": sorted([list(key) for key in actual.elements()]),
        },
        sort_keys=True,
    )
)
