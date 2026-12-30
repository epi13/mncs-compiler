"""Check unsigned subtraction after a guarded choice of lengths."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

source = Path(__file__).with_name("selected_suffix.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                          timeout=60))["obligations"]
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verifier disagrees with suffix obligations")
expected = {"chosen": True, "remaining": True, "empty": True, "wrong": False, "bypass": False}
for row in rows:
    if ":integer-overflow:" not in row["identity"]:
        continue
    safe = expected.pop(row["subject"].split("::")[1])
    if (row["status"] != ("PASS" if safe else "UNKNOWN") or bool(row.get("fallback")) == safe
            or safe and row["method"] != "language-ordered-unsigned-subtraction"):
        raise SystemExit(row)
if expected:
    raise SystemExit(expected)


def uint(value):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": value}}


def view(n):
    return {"sequence": {"values": [uint(0)] * n}}


tests = []


def add(name, args, answer):
    tests.append(case(f"{name}_{len(tests)}", name, args, uint(answer) if answer >= 0 else None,
                      module="proofs.selected_suffix"))


maximum = 2**64 - 1
for start in (0, 1, 3, 7, 8, maximum):
    for n in (0, 1, 4, 8):
        add("empty", [view(n), uint(start)], max(0, n - start))
        for limit in (0, 3, 8, maximum):
            add("remaining", [view(n), uint(limit), uint(start)], max(0, min(n, limit) - start))
            add("wrong", [view(8), view(n), uint(limit), uint(start)],
                min(n, limit) - start if start < min(8, limit) else 0)
    for x, y in ((0, maximum), (maximum, 0), (3, 8), (maximum, maximum)):
        for flag in (False, True):
            args = [uint(x), uint(y), uint(start), {"boolean": {"value": flag}}]
            result = (x if flag else y) - start
            add("chosen", args, result if start <= min(x, y) else 0)
            add("bypass", args, result if start <= max(x, y) else 0)
with tempfile.TemporaryDirectory() as folder:
    run(source, tests, Path(folder))
