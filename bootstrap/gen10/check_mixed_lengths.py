"""A view's live length is at most its exact companion dimension."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, real, run

source = Path(__file__).with_name("mixed_lengths.mncs")
cli = sys.argv[1]
report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
verified = subprocess.run([cli, "verify", source], capture_output=True, timeout=120)
if verified.returncode not in (0, 1):
    raise SystemExit(verified.stderr[:500])
decisions = {r["obligation"]: r["status"] for r in json.loads(verified.stdout)}
expected = {
    "float-finite": {"ratio": "PASS", "wrong_floor": "UNKNOWN"},
    "integer-overflow": {"spare": "PASS", "tail": "PASS", "bounded": "PASS",
                         "wrong_guard": "PASS", "reverse": "UNKNOWN", "wrong_ceiling": "UNKNOWN", "other": "UNKNOWN"},
    "sequence-index-bounds": {"tail": "PASS", "at": "PASS", "wrong_guard": "UNKNOWN"},
}
for row in report["obligations"]:
    name = row["subject"].split("::")[1]
    kind = row["identity"].split(":")[4]
    wanted = expected[kind].pop(name)
    if row["status"] != wanted or decisions.get(row["identity"]) != wanted:
        raise SystemExit((name, kind, row))
    if wanted == "PASS" and (row["freshness"] != "current" or row.get("fallback")):
        raise SystemExit(row)
if any(expected.values()):
    raise SystemExit(("missing proofs", expected))


def number(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


tests = []


def add(fn, n, m, answer, index=None):
    args = [{"sequence": {"values": [number(i+1) for i in range(size)]}} for size in (n, m)]
    if index is not None:
        args.append(number(index))
    item = case(f"{fn}_{len(tests)}", fn, args, answer, module="proofs.mixed")
    widths = [n, m] if fn == "other" else [n]
    item["request"]["type_arguments"] = [{"kind": "nat", "value": w} for w in widths]
    tests.append(item)


for n in (0, 1, 2, 8, 9):
    for m in range(n+1):
        add("spare", n, m, number(n-m))
        add("tail", n, m, number(m))
        add("ratio", n, m, real(1.0/n if m else 0.0))
        add("bounded", n, m, number(8-m if n <= 8 else 0))
        add("reverse", n, m, number(0) if m == n else None)
        add("wrong_guard", n, m, number(m) if m or not n else None)
        add("wrong_floor", n, m, real(0.0) if not n else real(1.0/m) if m else None)
        add("wrong_ceiling", n, m, number(0) if m > 8 else number(8-n) if n <= 8 else None)
        for i in sorted({0, max(0, m-1), m, n, 2**64-1}):
            add("at", n, m, number(i+1 if i < m else 0), i)
    for m in (0, 1, 8, 9):
        add("other", n, m, number(n-m) if m <= n else None)
with tempfile.TemporaryDirectory() as tmp:
    run(source, tests, Path(tmp))
