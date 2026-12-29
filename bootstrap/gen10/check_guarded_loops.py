"""Check preheader guards, merged paths and runtime boundary behavior."""

from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("guarded_loops.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


program = json.loads(read("canonicalize", source)["json"])
loops = {f["name"]: f["body"]["bounded_iterations"][0] for f in program["functions"]}
expected = Counter()
for name, it in loops.items():
    floating = name in ("grow", "zero", "unbounded", "unbounded_zero")
    kind = "float-finite" if floating else "integer-overflow"
    if name in ("safe", "short", "merged"):
        expected[
            name, it["preheader"], kind, "UNKNOWN" if name == "merged" else "PASS"
        ] += 1
    expected[
        name,
        it["backedge"],
        kind,
        "UNKNOWN" if name in ("merged", "unbounded", "unbounded_zero") else "PASS",
    ] += 1
    expected[
        name,
        it["exit"],
        "float-finite" if floating else "sequence-index-bounds",
        # A successful sequence of doublings preserves the positive
        # lower bound. The backedge itself still needs an overflow check.
        "PASS" if name in ("grow", "safe", "stride", "unbounded") else "UNKNOWN",
    ] += 1
actual = Counter()
for r in read("obligations", source)["obligations"]:
    kind = r["identity"].split(":")[4]
    if kind not in ("sequence-index-bounds", "float-finite", "integer-overflow"):
        continue
    _, name, block, op = r["subject"].split("::")
    if "counted_index" in op or "iteration_decrement" in op:
        continue
    if block in [loops[name][k] for k in ("preheader", "backedge", "exit")]:
        actual[name, block, kind, r["status"]] += 1
if expected != actual:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, x, n, answer in [
        ("safe", 7, 73, 72),
        ("safe", 8, 73, 0),
        ("short", 7, 72, "sequence index"),
        ("merged", 8, 73, "sequence index"),
        ("merged", 2**64 - 1, 73, "integer add"),
        ("stride", 3, 97, 96),
        ("stride", 4, 97, 0),
        ("grow", 2.0, 0, 2.0**-33),
        ("grow", 3.0, 0, 0.0),
        ("zero", 0.0, 0, "float div"),
        ("unbounded", 4.0, 0, 2.0**-34),
        ("unbounded_zero", -0.0, 0, "float div"),
        ("unbounded_zero", 1e307, 0, "float mul"),
        ("unbounded", 1e307, 0, "float mul"),
    ]:
        args = (
            [
                {"integer": {"value": x}},
                {"sequence": {"values": [{"integer": {"value": i}} for i in range(n)]}},
            ]
            if n
            else [{"float": {"value": x}}]
        )
        path.write_text(json.dumps(args), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.gated",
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
        if isinstance(answer, str):
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or answer not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing trap {name} {call}")
        elif result.returncode or (
            call["returned"][0]["integer"]["value"] != answer
            if n
            else call["returned"][0]["float"]["bits"]
            != int.from_bytes(struct.pack(">d", answer), "big")
        ):
            raise SystemExit(f"Wrong result {name} {call}")
print("Verified 19 guarded loop obligations, seven exact results and seven traps")

# Selection refines the carried result only. In particular, the eager
# addition in the discarded arm must still fail on the first trip.
selected = source.with_name("select_recurrences.mncs")
expected = Counter()
for name in ("cycle", "short", "bounded", "prefix", "choose", "choose_short"):
    expected[name, "integer-overflow", "PASS"] = 2 if name.startswith("choose") else 1
    status = "PASS" if name in ("cycle", "bounded", "choose") else "UNKNOWN"
    expected[name, "sequence-index-bounds", status] = 1
expected["eager", "integer-overflow", "UNKNOWN"] = 1
for name in ("hoisted", "hoisted_short", "computed", "reverse", "unrelated", "wrong_arm"):
    safe = name not in ("unrelated", "wrong_arm")
    expected[name, "integer-overflow", "PASS" if safe else "UNKNOWN"] = 1
    fits = safe and name != "hoisted_short"
    expected[name, "sequence-index-bounds", "PASS" if fits else "UNKNOWN"] = 1
actual = Counter()
rows = read("obligations", selected)["obligations"]
for row in rows:
    kind = row["identity"].split(":")[4]
    if kind not in ("integer-overflow", "sequence-index-bounds"):
        continue
    _, name, block, op = row["subject"].split("::")
    if any(tag in op for tag in ("counted_index", "iteration_decrement", "iteration_index")):
        continue
    actual[name, kind, row["status"]] += 1
    if bool(row.get("fallback")) != (row["status"] == "UNKNOWN"):
        raise SystemExit(f"Wrong fallback for {name}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
verified = subprocess.run([cli, "verify", selected], capture_output=True, timeout=120)
if verified.returncode != 1 or Counter(
    (r["obligation"], r["status"]) for r in json.loads(verified.stdout)
) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Selection verification disagrees with obligations")


def sequence(n):
    return {"sequence": {"values": [{"integer": {"value": i}} for i in range(n)]}}


cases = [
    ("cycle", [sequence(2)], 1),
    ("short", [sequence(1)], "sequence index"),
    ("eager", [], "integer add overflow"),
    ("choose", [sequence(9), {"boolean": {"value": True}}], 4),
    ("choose", [sequence(9), {"boolean": {"value": False}}], 8),
    ("choose_short", [sequence(8), {"boolean": {"value": False}}], "sequence index"),
]
for x in (0, 1, 2, 2**64 - 1):
    cases.append(("bounded", [sequence(8), {"integer": {"value": x}}], min(7, 24*x)))
    for name in ("hoisted", "computed", "reverse"):
        cases.append((name, [sequence(9), {"integer": {"value": x}}], 4 * min(x, 2)))
maximum = {"integer": {"value": 2**64 - 1}}
cases.extend([
    ("hoisted_short", [sequence(8), maximum], "sequence index"),
    ("wrong_arm", [sequence(9), maximum], "integer add overflow"),
    ("unrelated", [sequence(9), {"integer": {"value": 0}}, maximum], "integer add overflow"),
    ("unrelated", [sequence(9), {"integer": {"value": 0}}, {"integer": {"value": 3}}], "sequence index"),
])
for n in range(18):
    cases.append(("prefix", [sequence(2), sequence(n)], n % 4 if n % 4 < 2 else "sequence index"))
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, args, answer in cases:
        path.write_text(json.dumps(args))
        result = subprocess.run(
            [cli, "call", selected, "--module", "proofs.select_recurrences",
             "--function", name, "--args", path], capture_output=True, timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if isinstance(answer, str):
            if (result.returncode != 1 or call["status"] != "runtime_failure"
                    or answer not in call["failure_reason"]):
                raise SystemExit(f"Missing trap {name} {call}")
        elif result.returncode or call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"Unexpected {name} result {call}")
print(f"Verified {sum(actual.values())} selection obligations and {len(cases)} calls")
