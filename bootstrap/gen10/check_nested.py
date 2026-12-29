"""Exercise nested countdowns with direct and adjusted state transfer."""

from collections import Counter
import copy
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("nested.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


program = json.loads(read("canonicalize", source)["json"])
loops = {
    f["name"]: {it["id"]: it for it in f["body"]["bounded_iterations"]}
    for f in program["functions"]
}


# A linear inner countdown has a fixed local charge. Its enclosing
# traversal crosses multiple blocks and must not borrow the inner cost.
steps = read("iteration-steps", source)["iterations"]
if Counter((r["function"], r["subject"].split("::")[-1]) for r in steps) != Counter(
    (name, level) for name in loops for level in ("i", "j")
):
    raise SystemExit("Missing nested step records")
for row in steps:
    level = row["subject"].split("::")[-1]
    if level == "i":
        if row["status"] != "UNKNOWN" or row["formula"] is not None:
            raise SystemExit("Accepted nonlinear outer cost")
    else:
        cost = row["formula"]
        n = loops[row["function"]]["j"]["bound"]
        if row["status"] != "DERIVED" or not (cost["minTrips"] == cost["maxTrips"] == n):
            raise SystemExit("Expected fixed inner countdown")


def check(path, altered=False):
    expected = Counter()
    for name, pair in loops.items():
        floating = name in (
            "grow",
            "overflow",
            "tiny",
            "stable",
            "scaled",
            "burst",
            "last",
        )
        update = "float-finite" if floating else "integer-overflow"
        if name == "independent":
            status = "UNKNOWN" if altered == "i" else "PASS"
            expected[name, pair["j"]["backedge"], update, "UNKNOWN"] += 1
            expected[name, pair["i"]["backedge"], update, status] += 1
            expected[name, pair["i"]["exit"], "sequence-index-bounds", status] += 1
            continue
        safe = not altered and name in (
            "grow",
            "tiny",
            "safe",
            "short",
            "adjusted",
            "raised",
            "reduced",
            "stable",
            "scaled",
        )
        expected[
            name, pair["j"]["backedge"], update, "PASS" if safe or (not altered and name == "last") else "UNKNOWN"
        ] += 1
        expected[
            name,
            pair["i"]["exit"],
            "float-finite" if floating else "sequence-index-bounds",
            "PASS"
            # A checked multiplication can trap inside either loop.
            # Successful exits still retain a positive denominator.
            if not altered and name in (
                "grow", "safe", "raised", "reduced", "stable", "scaled",
                "overflow", "burst", "last",
            )
            else "UNKNOWN",
        ] += 1
        if name in (
            "adjusted",
            "raised",
            "reduced",
            "hidden",
            "stable",
            "scaled",
            "burst",
            "last",
        ):
            expected[
                name, pair["i"]["backedge"], update, "PASS" if safe or (not altered and name == "burst") else "UNKNOWN"
            ] += 1
    actual = Counter()
    for r in read("obligations", path)["obligations"]:
        kind = r["identity"].split(":")[4]
        if kind not in ("integer-overflow", "float-finite", "sequence-index-bounds"):
            continue
        _, name, block, op = r["subject"].split("::")
        if (
            block
            in (
                loops[name]["j"]["backedge"],
                loops[name]["i"]["backedge"],
                loops[name]["i"]["exit"],
            )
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

    for level in ("i", "j"):
        altered = copy.deepcopy(program)
        for f in altered["functions"]:
            body = f["body"]
            loop = loops[f["name"]][level]
            pre = next(b for b in body["blocks"] if b["id"] == loop["preheader"])
            count = pre["terminator"]["branch"]["arguments"][1]
            next(op for op in pre["operations"] if op["results"][0]["id"] == count)[
                "kind"
            ]["constant"]["value"] += 1
        path.write_text(json.dumps(altered), encoding="ascii")
        check(path, level)
    for name, n, trap in [
        ("safe", 129, None),
        ("short", 128, "sequence index"),
        ("adjusted", 129, "sequence index"),
        ("wrap", 129, "integer add"),
        ("grow", 0, None),
        ("overflow", 0, "float mul"),
        ("tiny", 0, "float div"),
        ("raised", 161, None),
        ("independent", 33, None),
        ("reduced", 97, None),
        ("hidden", 1, "integer add"),
        ("stable", 0, None),
        ("scaled", 0, None),
        ("burst", 0, "float mul"),
        ("last", 0, "float mul"),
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
                "proofs.nested",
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
            call["returned"][0]["integer"]["value"] != n - 1
            if n
            else call["returned"][0]["float"]["bits"]
            != int.from_bytes(
                struct.pack(
                    ">d",
                    {"grow": 2.0**-1023, "stable": 1.0 / 33, "scaled": 2.0**-64}[name],
                ),
                "big",
            )
        ):
            raise SystemExit(f"Wrong result {name} {call}")
print("Verified 156 nested loop checks, seven exact results and eight traps")
