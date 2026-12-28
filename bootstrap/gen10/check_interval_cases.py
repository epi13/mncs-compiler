"""Compare generated MNCS proofs with exhaustive concrete branch choices."""

import itertools
import json
import math
import operator
from pathlib import Path
import subprocess
import sys
import tempfile

lines = ["mncs 0.12;", "module proofs.oracle;"]
expected = {}
pairs = [
    ("-1.0e308", "-1.0"),
    ("-3.0", "2.0"),
    ("0.0", "1.0"),
    ("1.0", "2.0"),
    ("0.5", "1.0e308"),
    ("1.0e-308", "1.0e-300"),
    ("1.0e308", "1.7e308"),
]
for a, b in itertools.product(pairs, repeat=2):
    for op, fn in [
        ("+", operator.add),
        ("-", operator.sub),
        ("*", operator.mul),
        ("/", operator.truediv),
    ]:
        name = "f" + str(len(expected))
        line = (
            f"fn {name}(x: bool, y: bool) -> (result: f64) {{ "
            f"return select(x, {a[0]}, {a[1]}) {op} select(y, {b[0]}, {b[1]}); }}"
        )
        # Profile 0.12 expresses negative constants as subtraction.
        lines.append(line.replace(", -", ", 0.0 - "))
        try:
            safe = all(
                math.isfinite(fn(float(x), float(y)))
                for x, y in itertools.product(a, b)
            )
        except ZeroDivisionError:
            safe = False
        expected[name] = ["PASS"] * line.count(", -") + ["PASS" if safe else "UNKNOWN"]

for a, b in itertools.product([0, 1, 3, 7, 15], repeat=2):
    for n in [max(a, b) + 1, max(a, b) + 2]:
        name = "i" + str(len(expected))
        lines.append(
            f"fn {name}(x: bool, y: u64, a: [u64; {n}]) -> (result: u64) {{ "
            f"return a[select(x, y & {a}, y & {b}) + 1]; }}"
        )
        # Every mask is at most 15, so only the low four bits matter.
        safe = all((y & m) + 1 < n for y in range(16) for m in [a, b])
        expected[name] = ["PASS" if safe else "UNKNOWN"]

with tempfile.TemporaryDirectory() as directory:
    source = Path(directory) / "oracle.mncs"
    source.write_text("\n".join(lines) + "\n", encoding="ascii")
    records = json.loads(
        subprocess.check_output([sys.argv[1], "obligations", str(source)], timeout=120)
    )["obligations"]

actual = {}
for record in records:
    if (
        "float-finite:" in record["identity"]
        or "sequence-index-bounds:" in record["identity"]
    ):
        name = record["subject"].split("::")[1]
        actual.setdefault(name, []).append(record["status"])
for name in expected.keys() | actual.keys():
    if sorted(actual.get(name, [])) != expected.get(name):
        raise SystemExit(
            f"{name} expected {expected.get(name)}, got {actual.get(name)}"
        )
print(f"{len(actual)} concrete branch comparisons passed")
