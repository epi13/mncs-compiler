"""Check Web's actual pipe copy and cursor obligations and execute edge cases."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

cli, web = sys.argv[1:]
library = Path(web).resolve() / "src"
source = library / "web/transport.mncs"
copy = "sequence-copy-bounds"
add = "integer-overflow"


def audit(path):
    report = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))
    rows = {}
    for row in report["obligations"]:
        kind = row["identity"].split(":")[4]
        if kind in (copy, add):
            key = (row["subject"].split("::")[1], kind)
            if key in rows:
                raise SystemExit(("duplicate", key))
            rows[key] = row
    return rows


rows = audit(source)
verified = subprocess.run([cli, "verify", source], capture_output=True, timeout=120)
if verified.returncode not in (0, 1):
    raise SystemExit(verified.stderr[:500])
statuses = {r["obligation"]: r["status"] for r in json.loads(verified.stdout)}
for op, helper in (("pipe_write", "pipe_free"), ("pipe_read", "pipe_available")):
    for kind in (copy, add):
        row = rows[op, kind]
        if (row["status"] != "PASS" or statuses.get(row["identity"]) != "PASS"
                or row["freshness"] != "current" or row.get("fallback")):
            raise SystemExit(row)
    if "mncs:0.2:function:web.transport.v1::" + helper not in rows[op, copy]["dependencies"]:
        raise SystemExit(("missing helper", helper))

text = source.read_text()
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / source.name
    for op, kind, old, new in (
        ("pipe_read", copy, "pipe.length > 1024", "pipe.length > 1025"),
        ("pipe_read", copy, "if n == 0", "if n == 1"),
        ("pipe_read", copy, "pipe.length - pipe.read_pos", "pipe.length - pipe.length"),
        ("pipe_read", copy, "max <= 256, max, 256", "max <= 257, max, 257"),
        ("pipe_read", add, "pipe.read_pos + n", "pipe.read_pos + max"),
        ("pipe_write", copy, "if take == 0", "if take == 1"),
        ("pipe_write", copy, "cap: u64 = 1024", "cap: u64 = 1025"),
        ("pipe_write", copy, "chunk_len, chunk.len", "chunk_len, 256"),
        ("pipe_write", copy, "take > pipe_free(pipe)", "take > pipe_free(pipe_new())"),
        ("pipe_write", add, "pipe.length + take", "pipe.length + chunk_len"),
    ):
        if text.count(old) != 1:
            raise SystemExit(("fixture drift", old))
        path.write_text(text.replace(old, new))
        if audit(path)[op, kind]["status"] == "PASS":
            raise SystemExit(("unjustified proof", old, new))

os.environ["MNCS_LIBRARY_PATH"] = str(library)


def uint(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


tests = []
maximum = 2**64 - 1
for length, pos in ((0, 0), (1, 0), (1020, 0), (1023, 1022), (1024, 768),
                    (1024, 1024), (1025, 1), (2, 3), (maximum, maximum), (0, maximum)):
    for n in (0, 1, 4, 257, maximum):
        valid = pos <= length <= 1024
        read = min(n, 256, length - pos) if valid else 0
        end = length + min(n, 4)
        write = 2 if not n else end + 2 if valid and end <= 1024 else 0
        for name, expected in (("read_at", (pos + read) * 512 + read if read else 0),
                               ("write_at", write)):
            tests.append(case(f"{name}_{len(tests)}", name, list(map(uint, (length, pos, n))),
                              uint(expected), module="proofs.pipe_capacity"))
with tempfile.TemporaryDirectory() as directory:
    run(Path(__file__).with_name("pipe_capacity.mncs"), tests, Path(directory))
