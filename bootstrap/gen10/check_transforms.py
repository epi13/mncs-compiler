"""Exercise transformed nested seeds, intermediate arithmetic and late traps."""

from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from urllib.parse import unquote

cli = sys.argv[1]
source = Path(__file__).with_name("transforms.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


program = json.loads(read("canonicalize", source)["json"])
# Expected operation counts in seed, inner update, outer update, exit.
cases = {
    "lift": (257, (2, 2, 2, 1), None),
    "short": (256, (2, 2, 2, 1), "sequence index"),
    "down": (1, (1, 2, 1, 1), None),
    "seedtrap": (1, (2, 2, 0, 1), "integer add"),
    "steptrap": (1, (1, 2, 1, 1), "integer add"),
    "endtrap": (1, (1, 2, 2, 1), "integer add"),
    "scale": (0, (1, 1, 2, 1), None),
    "rounded": (0, (2, 1, 0, 1), "float div"),
    "floattrap": (0, (2, 1, 0, 1), "float mul"),
}
expected = Counter()
seed_checks = {}
for f in program["functions"]:
    name = f["name"]
    n, counts, trap = cases[name]
    loops = {it["id"]: it for it in f["body"]["bounded_iterations"]}
    blocks = [
        loops["j"]["preheader"],
        loops["j"]["backedge"],
        loops["i"]["backedge"],
        loops["i"]["exit"],
    ]
    for index, (block, count) in enumerate(zip(blocks, counts)):
        kind = (
            ("sequence-index-bounds" if index == 3 else "integer-overflow")
            if n
            else "float-finite"
        )
        safe = not trap or (name in ("rounded", "short") and index < 3)
        # The checked product may overflow. Its finite continuation can
        # safely divide by 32 and multiply by 1. It also retains a
        # positive lower bound at the reciprocal on normal exit.
        if name == "floattrap" and index == 0:
            seed_checks = {
                op["id"]: {"mul": "UNKNOWN", "div": "PASS"}[op["kind"]["float"]["operator"]]
                for b in f["body"]["blocks"] if b["id"] == block
                for op in b["operations"] if "float" in op["kind"]
            }
            expected[name, block, kind, "PASS"] += 1
            count -= 1
        if name == "floattrap" and index in (1, 3):
            safe = True
        expected[name, block, kind, "PASS" if safe else "UNKNOWN"] += count
actual = Counter()
for r in read("obligations", source)["obligations"]:
    kind = r["identity"].split(":")[4]
    if kind not in ("float-finite", "integer-overflow", "sequence-index-bounds"):
        continue
    _, name, block, op = r["subject"].split("::")
    if "counted_index" in op or "iteration_decrement" in op:
        continue
    actual[name, block, kind, r["status"]] += 1
    if name == "floattrap" and unquote(op) in seed_checks:
        if seed_checks.pop(unquote(op)) != r["status"]:
            raise SystemExit(f"Incorrect checked seed operation {r}")
    if bool(r.get("fallback")) != (r["status"] == "UNKNOWN"):
        raise SystemExit(f"Unexpected fallback {r}")
if seed_checks:
    raise SystemExit(f"Missing checked seed operations {seed_checks}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")

with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "args.json"
    for name, (n, _, trap) in cases.items():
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
                "proofs.transforms",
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
            != int.from_bytes(struct.pack(">d", 2.0**-64), "big")
        ):
            raise SystemExit(f"Wrong result {name} {call}")
print(
    f"Verified {sum(actual.values())} transformed loop checks, three exact results and six traps"
)
