"""Check all row length combinations and retained traps for variable traversals."""
from collections import Counter
from itertools import product
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("nested_views.mncs")


def read(*args, code=0):
    proc = subprocess.run([cli, *args], capture_output=True, timeout=90)
    if proc.returncode != code:
        raise SystemExit((args, proc.stderr[:300], proc.stdout[:300]))
    return json.loads(proc.stdout)


records = read("obligations", source)["obligations"]
verified = read("verify", source, code=1)
if Counter((r["identity"], r["status"]) for r in records) != Counter(
        (r["obligation"], r["status"]) for r in verified):
    raise SystemExit("Verification differs from the obligation inventory")
pending = Counter()
for r in records:
    if r["status"] != "PASS":
        if r["status"] != "UNKNOWN" or not r["fallback"]:
            raise SystemExit(r)
        if "iteration-exact-resource-cost" not in r["identity"]:
            pending[tuple(r["subject"].split("::")[1:3]), r["method"]] += 1
if pending != Counter({
    (("empty_inner", "b6"), "symbolic-Checked"): 1,
    (("empty_inner", "b5"), "symbolic-Checked"): 1,
    (("short", "b3"), "runtime-checked-sequence-index"): 1,
    (("middle", "b3"), "symbolic-float-finite"): 1,
    (("empty_outer", "b3"), "symbolic-float-finite"): 1,
}) or sum(r["status"] == "PASS" for r in records) != 143 or len(records) != 166:
    raise SystemExit(pending)


def sequence(items):
    return {"sequence": {"values": list(items)}}


def row(n):
    return sequence({"byte": {"value": i}} for i in range(n))


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "program.json"
    path.write_text(read("canonicalize", source)["json"])
    # Keep metadata intact but break one actual decrement at a time.
    altered = path.with_name("altered.json")
    for level in ("i", "j"):
        changed = json.loads(path.read_bytes())
        for f in changed["functions"]:
            body = f["body"]
            loop, = [it for it in body["bounded_iterations"] if it["id"] == level]
            block, = [b for b in body["blocks"] if b["id"] == loop["backedge"]]
            block["operations"][-2]["kind"]["constant"]["value"] = 2
        # When only the outer countdown is broken, the inner loop still
        # starts with a checked total + 1. Adding 1 to any finite binary64
        # stays finite. A large increment must lose even that local proof.
        outer = next(f for f in changed["functions"] if f["name"] == "empty_outer")
        inner = next(it for it in outer["body"]["bounded_iterations"] if it["id"] == "j")
        update = next(b for b in outer["body"]["blocks"] if b["id"] == inner["backedge"])
        increments = [op["kind"]["float_constant"] for block in outer["body"]["blocks"]
                      if any(op["kind"].get("float", {}).get("operator") == "add"
                             for op in block["operations"])
                      for op in block["operations"] if "float_constant" in op["kind"]]
        assert len(increments) == 2
        for delta in (1.0, 1.0e308):
            for constant in increments:
                constant["bits"] = int.from_bytes(struct.pack(">d", delta), "big")
            altered.write_text(json.dumps(changed))
            probes = [r for r in read("obligations", altered)["obligations"]
                      if "sequence-index-bounds" in r["identity"] or "float-finite" in r["identity"]]
            passed = [r["subject"].split("::")[1:3] for r in probes if r["status"] == "PASS"]
            expected = [["empty_outer", update["id"]]] if level == "i" and delta == 1.0 else []
            if len(probes) != 13 or passed != expected or any(
                r["status"] != "PASS" and (r["status"] != "UNKNOWN" or not r["fallback"])
                for r in probes
            ):
                raise SystemExit(f"Unexpected countdown evidence {level} {delta} {passed}")
    req = path.with_name("request.json")

    def check(name, args, answer):
        req.write_text(json.dumps(dict(schema_version="0.1", step_budget=1000, arguments=args,
                                       target=dict(module="proofs.nested_views", function=name))))
        trap = isinstance(answer, str)
        result = read("execute", path, req, code=int(trap))
        if trap:
            ok = result["status"] == "runtime_failure" and answer in result["failure"]["reason"]
        else:
            value, = result["returned"]
            if isinstance(answer, float):
                ok = value["float"]["bits"] == int.from_bytes(struct.pack(">d", answer), "big")
            elif name == "empty_inner":
                ok = value["integer"]["value"] == answer
            else:
                ok = value["byte"]["value"] == answer
        if not ok:
            raise SystemExit((name, args, answer, result["failure"]))

    for size in range(3):
        for lengths in product(range(4), repeat=size):
            rows = sequence(map(row, lengths))
            n = sum(lengths)
            check("count", [rows, row(7)], n)
            check("adjusted", [rows, row(11)], n + 2 * size)
            check("short", [rows, row(6)], n if n < 6 else "bounds")
            underflow = any(sum(lengths[:k]) < k for k in range(1, size + 1))
            check("empty_inner", [rows], "overflow" if underflow else n - size)
            state = 1.0
            for length in lengths:
                state = state * 2**length + 1.0
            check("grow", [rows], 1.0 / state)
            check("middle", [rows], "float div" if n == 4 else 1.0 / (n - 4))
            check("empty_outer", [rows], 1.0 / (n + size) if size else "float div")
    for n in range(4):
        for name in ("fixed_outer", "fixed_inner"):
            check(name, [row(n), row(7)], 2 * n)
print("Verified 166 nested obligations and 155 executions including empty and partial rows")
