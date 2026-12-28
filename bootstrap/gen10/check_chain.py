"""Exercise facts passed from an exhausted loop to the next countdown."""

from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = sys.argv[1]
fixture = sys.argv[2] if len(sys.argv) > 2 else "chain"
source = Path(__file__).with_name(f"{fixture}.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


program = json.loads(read("canonicalize", source)["json"])
loops = {f["name"]: f["body"]["bounded_iterations"][1] for f in program["functions"]}


def check(path, altered=False):
    expected = Counter()
    for name, it in loops.items():
        floating = name in ("doubles", "overflow")
        unsafe = altered or name in ("overflow", "wrap")
        expected[
            name,
            it["backedge"],
            "float-finite" if floating else "integer-overflow",
            "UNKNOWN" if unsafe else "PASS",
        ] += 1
        expected[
            name,
            it["exit"],
            "float-finite" if floating else "sequence-index-bounds",
            # The multiplication can trap. On a normal exit y is finite,
            # and y + 1.0 cannot overflow binary64.
            "UNKNOWN" if not floating and (unsafe or name == "outside") else "PASS",
        ] += 1
    actual = Counter()
    for r in read("obligations", path)["obligations"]:
        kind = r["identity"].split(":")[4]
        if kind not in ("integer-overflow", "float-finite", "sequence-index-bounds"):
            continue
        _, name, block, op = r["subject"].split("::")
        if (
            block in (loops[name]["backedge"], loops[name]["exit"])
            and "counted_index" not in op
            and "iteration_decrement" not in op
        ):
            actual[name, block, kind, r["status"]] += 1
    if actual != expected:
        raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")


check(source)
with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "program.json"
    for f in program["functions"]:
        f["body"]["bounded_iterations"].reverse()
    path.write_text(json.dumps(program), encoding="ascii")
    check(path)
    for f in program["functions"]:
        body = f["body"]
        first = body["bounded_iterations"][1]
        pre = next(b for b in body["blocks"] if b["id"] == first["preheader"])
        count = pre["terminator"]["branch"]["arguments"][1]
        next(op for op in pre["operations"] if op["results"][0]["id"] == count)["kind"][
            "constant"
        ]["value"] = 33
    path.write_text(json.dumps(program), encoding="ascii")
    check(path, True)
    for name, n, trap in [
        ("doubles", 0, None),
        ("overflow", 0, "float mul"),
        ("offsets", 98, None),
        ("outside", 97, "sequence index out of bounds"),
        ("wrap", 98, "integer add overflow"),
    ]:
        args = (
            [{"sequence": {"values": [{"integer": {"value": i}} for i in range(n)]}}]
            if n
            else []
        )
        path.write_text(json.dumps(args), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                f"proofs.{fixture}",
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
        elif result.returncode or (
            call["returned"][0]["integer"]["value"] != 97
            if n
            else call["returned"][0]["float"]["bits"]
            != int.from_bytes(struct.pack(">d", (2.0**32 + 1) * 2.0**32 + 1), "big")
        ):
            raise SystemExit(f"Wrong result {name} {call}")
print("Verified 30 chained loop checks, two exact results and three traps")
