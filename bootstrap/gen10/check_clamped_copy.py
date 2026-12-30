"""Check helper-derived copy bounds, dependency identities and retained traps."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

source = Path(__file__).with_name("clamped_copy.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                          timeout=60))["obligations"]
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verifier disagrees with copy obligations")

safe = {"bounded": "take", "swapped": "reversed"}
unsafe = {"wrong_arm", "wrong_limit", "wrapping", "shifted", "short_dst", "foreign"}
copies = [r for r in rows if ":sequence-copy-bounds:" in r["identity"]]
if Counter(r["subject"].split("::")[1] for r in copies) != Counter(safe.keys() | unsafe):
    raise SystemExit("Unexpected copy inventory")
for row in copies:
    name = row["subject"].split("::")[1]
    if name in safe:
        target = "proofs.clamped_copy::" + safe[name]
        deps = row["dependencies"]
        if (row["status"] != "PASS" or row.get("fallback") or row["freshness"] != "current"
                or "mncs:0.2:function:" + target not in deps
                or not any(d.startswith("mncs:0.2:operation:" + target + "::") for d in deps)):
            raise SystemExit(row)
    elif row["status"] != "UNKNOWN" or not row.get("fallback"):
        raise SystemExit(row)


# Changing only the helper body must invalidate its callers' proof.
with tempfile.TemporaryDirectory() as folder:
    changed = Path(folder) / source.name
    changed.write_text(source.read_text().replace("width <= available", "width >= available", 1))
    altered = json.loads(subprocess.check_output([sys.argv[1], "obligations", changed],
                                                 timeout=60))["obligations"]
    affected = [r for r in altered if ":sequence-copy-bounds:" in r["identity"]
                and "::bounded::" in r["subject"]]
    if len(affected) != 1 or affected[0]["status"] != "UNKNOWN" or not affected[0].get("fallback"):
        raise SystemExit(("stale helper proof", affected))


def uint(v):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": v}}


def seq(values):
    return {"sequence": {"values": list(map(uint, values))}}


tests = []
mask = 2**64 - 1
for name in sorted(safe.keys() | unsafe):
    traps = 0
    for size, i, n in ((0, 0, 0), (0, 1, 3), (1, 0, 4), (3, 2, 4), (4, 0, 4),
                       (4, 4, 1), (8, 0, 5), (8, 2, mask), (8, 7, 0), (8, mask, 1)):
        src = list(range(1, size + 1))
        args = [seq(src), seq(range(8)), uint(i), uint(n)]
        available = (8 if name == "foreign" else size) - i
        if name == "wrapping":
            available &= mask
        width = 5 if name == "wrong_limit" and n > 4 else min(n, 4)
        count = (max if name == "wrong_arm" else min)(width, available)
        start = i + (name == "shifted")
        offset = int(name == "short_dst")
        answer = None
        if available >= 0 and start + count <= size and offset + count <= 4:
            dst = [0] * 4
            dst[offset:offset + count] = src[start:start + count]
            answer = seq(dst)
        elif available >= 0:
            traps += 1
        tests.append(case(f"{name}_{len(tests)}", name, args, answer, module="proofs.clamped_copy"))
    if bool(traps) != (name in unsafe):
        raise SystemExit(("unexpected copy traps", name, traps))
with tempfile.TemporaryDirectory() as folder:
    run(source, tests, Path(folder))
