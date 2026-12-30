"""Test unsigned binary64 conversions across rounding and zero boundaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, real, run

source = Path(__file__).with_name("converted_divisor.mncs")
report = json.loads(subprocess.check_output([sys.argv[1], "obligations", source], timeout=120))
rows = sorted((r["subject"].split("::")[1], r["status"]) for r in report["obligations"]
              if ":float-finite:" in r["identity"])
if rows != [("direct", "UNKNOWN"), ("guarded", "PASS"), ("squared", "PASS")]:
    raise SystemExit(rows)

tests = []
for n in (0, 1, 2, 3, 2**53-1, 2**53, 2**53+1, 2**53+3, 2**63-1, 2**63,
          2**63+1025, 2**64-1025, 2**64-1024, 2**64-1):
    args = [{"integer": {"type": {"bits": 64, "signed": False}, "value": n}}]
    x = float(n)
    for fn, result in (("direct", real(1.0/x) if n else None),
                       ("guarded", real(1.0/x if n else 0.0)), ("squared", real(x*x))):
        tests.append(case(f"{fn}_{n}", fn, args, result, module="proofs.converted_divisor"))
with tempfile.TemporaryDirectory() as tmp:
    run(source, tests, Path(tmp))
