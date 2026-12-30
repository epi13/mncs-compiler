"""Prove both copy windows independently and retain unsafe view checks."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

source = Path(__file__).with_name("guarded_copy.mncs")


def obligations(path):
    return json.loads(subprocess.check_output([sys.argv[1], "obligations", path],
                                              timeout=60))["obligations"]


rows = obligations(source)
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verifier disagrees with copy obligations")


def check(records, name, kind, safe):
    [row] = [r for r in records if f"::{name}::" in r["subject"] and f":{kind}:" in r["identity"]]
    if row["status"] != ("PASS" if safe else "UNKNOWN") or bool(row.get("fallback")) == safe:
        raise SystemExit(row)
    return row


for name in ("line", "window", "after", "different"):
    copy = check(rows, name, "sequence-copy-bounds", name in ("line", "window"))
    if name != "window":
        view = check(rows, name, "view-range-valid", name != "different")
        if name != "different" and copy["subject"] not in view["dependencies"]:
            raise SystemExit(("missing copy evidence", view))

with tempfile.TemporaryDirectory() as directory:
    altered = Path(directory) / source.name
    for name, old, new in (
        ("line", "i >= end || end > a.len", "end > a.len"),
        ("line", "i >= end || end > a.len", "i >= end"),
        ("window", "if at >= 4", "if at > 5"),
        ("window", "if i >= end {", "if i > limit {"),
        ("window", "take <= space", "take >= space"),
        ("window", "4 -% at", "5 -% at"),
        ("window", "limit <= a.len", "limit >= a.len"),
    ):
        text = source.read_text()
        if text.count(old) != 1:
            raise SystemExit(old)
        altered.write_text(text.replace(old, new))
        check(obligations(altered), name, "sequence-copy-bounds", False)


def uint(x):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": x}}


def seq(xs):
    return {"sequence": {"values": list(map(uint, xs))}}


tests = []


def add(name, args, result):
    tests.append(case(f"{name}_{len(tests)}", name, [seq(src), *map(uint, args)],
                      None if result is None else seq(result), module="proofs.guarded_copy"))


maximum = 2**64 - 1
for length in (0, 1, 4, 8):
    src = list(range(1, length + 1))
    for i in (0, 1, 3, 4, 8, maximum):
        moved = [0] + src[:i] + [0] * 3 if i <= min(length, 3) else None
        add("after", [i], None if moved is None else moved[:i])
        for end in (0, 1, 4, 8, maximum):
            add("line", [i, end], src[i:end] if i < end <= length else [])
            add("different", [i, end], None if moved is None or end > 4 else moved[:end])
            for at, n in ((0, 0), (0, maximum), (1, 2), (3, 4), (4, 8), (maximum, 1)):
                dst = [0] * 4
                if at < 4 and i < min(length, end):
                    size = min(n, min(length, end) - i, 4 - at)
                    dst[at:at + size] = src[i:i + size]
                add("window", [i, end, at, n], dst)
with tempfile.TemporaryDirectory() as directory:
    run(source, tests, Path(directory))
