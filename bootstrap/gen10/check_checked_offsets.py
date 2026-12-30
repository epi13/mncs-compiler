"""Verify unsigned range propagation through checked index expressions."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote

from binary64_cases import case, run


def integer(value):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": value}}


source = Path(__file__).with_name("checked_offsets.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                          timeout=60))["obligations"]
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verification disagrees with checked offset proofs")

# Status in SSA order for each checked arithmetic operation and final access.
expected = {"stride": "UPPP", "scaled": "UPP", "shifted": "UPP", "window": "UUPP",
            "too_far": "UPU", "wrapping": "PUU", "earlier": "UUP", "sibling": "PUU"}
words = {"last_word": 3, "next_word": 4}
expected.update(last_word="UP", next_word="UU")
expected.update(packed="UPUPP", reflected="UUPP", translated="UUPP", quotient="PUPP",
                wrap_index="PUUU", zero_stride="PPUU", one_past="UUPU", odd_tail="PUPPU", padded="UUPP")
actual = {}
for name, statuses in expected.items():
    group = sorted((r for r in rows if r["subject"].split("::")[1] == name),
                   key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
    if len(group) != len(statuses):
        raise SystemExit((name, group))
    for row, status in zip(group, statuses):
        passed = status == "P"
        if row["status"] != ("PASS" if passed else "UNKNOWN") or passed == bool(row.get("fallback")):
            raise SystemExit(row)
        if ":sequence-index-bounds:" in row["identity"]:
            actual[name] = row["status"]
            if not passed:
                continue
            # Public dependencies are sorted by semantic identity. The reflected
            # final access needs only the two successful subtractions.
            evidence = group[:group.index(row) + 1]
            if name == "zero_stride":
                evidence = [row]
            if name == "reflected":
                evidence = [group[0], group[2], group[3]]
            if row["dependencies"][1:] != sorted(r["subject"] for r in evidence):
                raise SystemExit(("wrong arithmetic evidence", row))
if len(rows) != sum(map(len, expected.values())) or set(actual) != set(expected) - words.keys():
    raise SystemExit(actual)
print(len(rows), "checked offset obligations verified")

tests = []
for name in expected:
    for x in (*range(17), 2**62 - 1, 2**62, 2**63, 2**64 - 1):
        if name in words:
            value = x * 4 + words[name]
            result = value if value < 2**64 else None
        elif name in ("quotient", "odd_tail"):
            result = 10 + (x + (name == "odd_tail")) // 2 if x < 16 - (name == "odd_tail") else None
        elif name == "padded":
            result = 10 + 2*x if x <= 3 else None
        elif name == "one_past":
            result = 15 + x if x <= 2 else None
        elif name in ("window", "reflected", "translated"):
            result = 10 + x - 3 if 3 <= x <= 10 else None
        elif name == "sibling" and x == 1:
            result = 2
        elif x <= 3:
            result = 11 + 2*x if name == "stride" else 14 + x
        else:
            result = None
        tests.append(case(f"{name}_{x}", name, [integer(x)],
                          integer(result) if result is not None else None,
                          module="proofs.checked_offsets"))
with tempfile.TemporaryDirectory() as root:
    run(source, tests, Path(root))
