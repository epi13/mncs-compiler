"""Verify integer replay and repeated-operand index bounds."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("products.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


# Array length, counts of overflow and divisor obligations, expected trap.
cases = {
    "double": (257, 1, 0, None),
    "short": (256, 1, 0, "sequence index"),
    "half": (2, 0, 1, None),
    "cycle": (2, 2, 1, None),
    "overflow": (7, 1, 1, "integer mul"),
    "divide": (1, 0, 1, None),
    "square": (257, 1, 0, None),
    "nested": (257, 1, 1, None),
    "cancel": (1, 1, 0, None),
    "ratio": (2, 0, 1, None),
    "unsafe_ratio": (2, 0, 1, "integer div"),
}
expected = Counter()
for name, (n, arith, div, trap) in cases.items():
    expected[name, "sequence-index-bounds", "UNKNOWN" if trap else "PASS"] += 1
    expected[name, "integer-overflow", "UNKNOWN" if name == "overflow" else "PASS"] += (
        arith
    )
    expected[
        name, "divisor-nonzero", "UNKNOWN" if name == "unsafe_ratio" else "PASS"
    ] += div
actual = Counter()
for r in read("obligations", source)["obligations"]:
    kind = r["identity"].split(":")[4]
    if kind not in ("divisor-nonzero", "integer-overflow", "sequence-index-bounds"):
        continue
    _, name, block, op = r["subject"].split("::")
    if "counted_index" in op or "iteration_decrement" in op:
        continue
    actual[name, kind, r["status"]] += 1
    if bool(r.get("fallback")) != (r["status"] == "UNKNOWN"):
        raise SystemExit(f"Unexpected fallback {r}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")

with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "args.json"
    for name, (n, _, _, trap) in cases.items():
        args = (
            [{"sequence": {"values": [{"integer": {"value": i}} for i in range(n)]}}]
            if n
            else []
        )
        if name in ("cancel", "ratio", "unsafe_ratio"):
            args.insert(
                0, {"integer": {"value": 0 if name == "unsafe_ratio" else 2**64 - 1}}
            )
        path.write_text(json.dumps(args), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.products",
                "--function",
                name,
                "--args",
                str(path),
                "--step-budget",
                "50000",
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if trap:
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or trap not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing {name} trap {call}")
        elif result.returncode or call["returned"][0]["integer"]["value"] != n - 1:
            raise SystemExit(f"Wrong result {name} {call}")
print(
    f"Verified {sum(actual.values())} integer checks, eight exact results and three traps"
)

# Compare exact exit indices with concrete execution. Include both sides
# of each array boundary and a range of remainder cycles.
lines = ["mncs 0.13;", "module proofs.cycles;"]
expected = Counter()
for trips in (8, 17, 32, 127):
    for factor in (2, 3, 7):
        for modulus in (11, 17, 31):
            value = 1
            for _ in range(trips):
                value = (value * factor + 1) % modulus
            for extra in (0, 1):
                name = f"cycle{len(expected)}"
                size = value + 1 + extra
                lines.append(f"""fn {name}(a: [u64; {size}]) -> (result: u64) {{
    iterate i up_to {trips} carrying x: u64 = 1 {{
        next x = (x * {factor} + 1) % {modulus};
    }}
    return a[x + 1];
}}""")
                expected[name, "PASS" if extra else "UNKNOWN"] += 1
# A full pass exceeds the replay budget. The first update yields 3,
# but this is no justification for proving that the final index fits.
expr = "x * 2" + " + 1 - 1" * 19
lines.append(f"""fn limited(a: [u64; 4]) -> (result: u64) {{
    iterate i up_to 1024 carrying x: u64 = 1 {{
        next x = ({expr} + 1) % 251;
    }}
    return a[x];
}}""")
expected["limited", "UNKNOWN"] += 1
with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "cycles.mncs"
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    records = read("obligations", path)["obligations"]
    actual = Counter(
        (r["subject"].split("::")[1], r["status"])
        for r in records
        if "sequence-index-bounds" in r["identity"]
    )
    if actual != expected:
        raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print("Verified 72 remainder cycle boundaries and replay budget fallback")
