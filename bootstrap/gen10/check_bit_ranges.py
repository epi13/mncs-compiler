"""Check bitwise bounds, carry-through to checked subtraction and actual traps."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("bit_ranges.mncs")


def run(action, *args, code=0):
    proc = subprocess.run([sys.argv[1], action, source, *args],
                          capture_output=True, timeout=90)
    if proc.returncode != code:
        raise SystemExit(f"{action}: {proc.stdout!r} {proc.stderr!r}")
    return json.loads(proc.stdout)


rows = run("obligations")["obligations"]
verified = run("verify", code=1)
if Counter((r["identity"], r["status"]) for r in rows) != Counter(
    (r["obligation"], r["status"]) for r in verified
):
    raise SystemExit("Bitwise proof and verification disagree")
expected = Counter()
for name, count in dict(inside=2, outside=2, offset=2, below=2, cancel=1,
                        unrelated=1, signed=1, toggled=3, masked=3,
                        short=3, cleared=2, under=3).items():
    expected[name, "PASS", "language-explicit-Wrapping-semantics"] = count
# Successful subtraction narrows the index. The underflow checks remain below.
for name in ("inside", "offset", "cancel", "toggled", "masked", "cleared", "below", "under"):
    expected[name, "PASS", "language-exact-sequence-range"] = 1
for name in ("outside", "unrelated", "short"):
    expected[name, "UNKNOWN", "runtime-checked-sequence-index"] = 1
for name in ("offset", "masked", "short"):
    expected[name, "PASS", "language-range-arithmetic-sound"] = 1
for name in ("below", "signed", "under"):
    expected[name, "UNKNOWN", "symbolic-Checked"] = 1
for name in ("residue", "residue_short", "residue_under", "buckets", "buckets_short"):
    expected[name, "PASS", "language-range-divisor-nonzero"] = 1
    expected[name, "PASS", "language-explicit-Wrapping-semantics"] = 2 if name.startswith("residue") else 1
    expected[name, "PASS", "language-range-arithmetic-sound"] = (
        2 if name == "residue_under" else 3 if name.startswith("residue") else 1
    )
    if name == "residue_under":
        expected[name, "UNKNOWN", "symbolic-Checked"] = 1
    if name in ("residue", "residue_under", "buckets"):
        expected[name, "PASS", "language-exact-sequence-range"] = 1
    else:
        expected[name, "UNKNOWN", "runtime-checked-sequence-index"] = 1
for name in ("sparse_or", "sparse_short", "sparse_xor", "sparse_and"):
    expected[name, "PASS", "language-literal-divisor-nonzero"] = 1
    expected[name, "PASS", "language-explicit-Wrapping-semantics"] = 1
    if name == "sparse_short":
        expected[name, "UNKNOWN", "runtime-checked-sequence-index"] = 1
    else:
        expected[name, "PASS", "language-exact-sequence-range"] = 1
expected["sparse_xor", "PASS", "language-range-arithmetic-sound"] = 1
expected["signed_clear", "PASS", "language-explicit-Wrapping-semantics"] = 1
expected["signed_clear", "PASS", "language-range-arithmetic-sound"] = 2
actual = Counter((r["subject"].split("::")[1], r["status"], r["method"]) for r in rows)
if expected != actual:
    raise SystemExit(f"missing {expected - actual}, unexpected {actual - expected}")


def integer(n):
    return {"integer": {"value": n}}


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, length, values, answer in [
        ("sparse_or", 14, [5], 13), ("sparse_short", 13, [5], "bounds"),
        ("sparse_xor", 6, [5], 5), ("sparse_and", 5, [5], 4),
        ("signed_clear", 0, [2**63 - 1], 2**63 - 1),
        ("signed_clear", 0, [-(2**63)], -(2**63) + 1),
        ("residue", 4, [0, 1], 0), ("residue", 4, [1, 0], 3),
        ("residue_short", 3, [1, 0], "bounds"), ("residue_under", 4, [0, 1], "overflow"),
        ("buckets", 6, [1], 0), ("buckets", 6, [2], 5),
        ("buckets_short", 5, [2], "bounds"),
        ("masked", 4, [0], 0), ("masked", 4, [2**64 - 1], 3),
        ("short", 3, [3], "bounds"), ("under", 4, [0], "overflow"),
        ("cleared", 1, [7], 0),
        ("below", 8, [7], 6), ("under", 4, [3], 2), ("residue_under", 4, [1, 0], 2),
        ("inside", 16, [7], 15), ("outside", 15, [7], "bounds"),
        ("offset", 8, [7], 7), ("below", 8, [0], "overflow"),
        ("cancel", 1, [123], 0), ("unrelated", 1, [0, 1], "bounds"),
        ("signed", 0, [2**63 - 1], "overflow"), ("toggled", 8, [7], 7),
    ]:
        args = [integer(n) for n in values]
        if length:
            args.insert(0, {"sequence": {"values": [integer(i) for i in range(length)]}})
        path.write_text(json.dumps(args), encoding="ascii")
        trap = isinstance(answer, str)
        call = run("call", "--module", "proofs.bits", "--function", name,
                   "--args", path, code=int(trap))["call"]
        if trap:
            if call["status"] != "runtime_failure" or answer not in call["failure_reason"]:
                raise SystemExit(f"{name}: {call}")
        elif call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"{name}: {call}")
print(f"Verified {len(rows)} bitwise and remainder proof outcomes, nineteen results and ten traps")
