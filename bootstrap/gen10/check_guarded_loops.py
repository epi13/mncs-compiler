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
