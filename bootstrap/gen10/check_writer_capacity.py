"""Exercise the real Stdlib byte writer and its remaining-space proofs."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

cli, stdlib = sys.argv[1:]
library = Path(stdlib).resolve() / "library"
os.environ["MNCS_LIBRARY_PATH"] = str(library)
source = library / "std/byte_writer.mncs"
wrapper = Path(__file__).with_name("writer_capacity.mncs")


def audit(path):
    report = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))
    return [r for r in report["obligations"] if ":mncs.std.byte_writer.v1::" in r["subject"]]


rows = audit(source)
expected = {"integer-overflow": 5, "call-authority-closure": 10, "sequence-copy-bounds": 2,
            "sequence-replace-bounds": 1, "view-range-valid": 1}
if Counter(r["identity"].split(":")[4] for r in rows) != expected:
    raise SystemExit("Unexpected byte writer inventory")
for row in rows:
    if row["status"] != "PASS" or row["freshness"] != "current" or row.get("fallback"):
        raise SystemExit(row)
    if "-bounds:" in row["identity"]:
        if "mncs:0.2:function:mncs.std.byte_writer.v1::remaining" not in row["dependencies"]:
            raise SystemExit(("missing helper dependency", row))
verified = subprocess.run([cli, "verify", source], capture_output=True, timeout=120)
if verified.returncode not in (0, 1):
    raise SystemExit(verified.stderr[:500])
decisions = {r["obligation"]: r["status"] for r in json.loads(verified.stdout)}
if any(decisions.get(r["identity"]) != "PASS" for r in rows):
    raise SystemExit("Verifier disagrees with writer proofs")

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "byte_writer.mncs"
    original = source.read_text()
    for old, new, name in (
        ("return 1024 - w.len;", "return 1025 - w.len;", "put"),
        ("return 1024 - w.len;", "return 1024 -% w.len;", "append_span"),
        ("return 0;", "return 1;", "put"),
        ("!w.ok || w.len > 1024 || start", "!w.ok || start", "append_span"),
        ("start > end || end > src.len", "start > end", "append_span"),
        ("size > remaining(w)", "size > remaining(open())", "append_span"),
        ("digits.len > 64", "digits.len > 65", "append_digits"),
        ("digits.len > remaining(w)", "digits.len > 1024", "append_digits"),
    ):
        if original.count(old) != 1:
            raise SystemExit(old)
        path.write_text(original.replace(old, new))
        [row] = [r for r in audit(path) if f"::{name}::" in r["subject"] and "-bounds:" in r["identity"]]
        if row["status"] != "UNKNOWN" or not row.get("fallback"):
            raise SystemExit((new, row))
    # A successful update at index zero cannot bound the writer cursor.
    path.write_text(original.replace("replace(w.bytes, w.len, b)", "replace(w.bytes, 0, b)"))
    [addition] = [r for r in audit(path) if "::put::" in r["subject"]
                  and ":integer-overflow:" in r["identity"]]
    if addition["status"] != "UNKNOWN" or not addition.get("fallback"):
        raise SystemExit(("unrelated index proved cursor increment", addition))
print("Verified 19 byte writer obligations and nine retained checks", flush=True)


def uint(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def output(pos, data):
    values = [0] * pos + list(data) if pos + len(data) <= 1024 else []
    return {"sequence": {"values": [{"byte": {"value": v}} for v in values]}}


tests = []


def add(name, args, result):
    tests.append(case(f"{name}_{len(tests)}", name, args, result, module="proofs.writer_capacity"))


maximum = 2**64 - 1
for pos in (0, 1, 1004, 1005, 1020, 1021, 1023, 1024, 1025, maximum):
    for ok in (False, True):
        add("put_at", [uint(pos), {"boolean": {"value": ok}}],
            uint((pos + 1) * 256 + 73 if ok and pos < 1024 else 0))
    for start, end in ((0, 0), (0, 4), (1, 4), (3, 4), (4, 4), (1, 0), (0, 5), (maximum, maximum)):
        add("write_at", [uint(pos), uint(start), uint(end)],
            output(pos, [11, 22, 33, 44][start:end]) if start <= end <= 4 else output(0, []))
    for n in (0, 42, maximum):
        add("decimal", [uint(pos), uint(n)], output(pos, str(n).encode("ascii")))

with tempfile.TemporaryDirectory() as directory:
    run(wrapper, tests, Path(directory))
