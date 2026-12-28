"""Test sequence-length proofs and pre-execution Commons cost predictions."""
from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


cli, source = sys.argv[1:]
model = Path(__file__).with_name("sequence_steps.mncs")


def run(*args, code=0):
    result = subprocess.run([cli, *args], capture_output=True, timeout=120)
    if result.returncode != code:
        raise SystemExit((args, result.stderr[:300], result.stdout[:300]))
    return json.loads(result.stdout)


rows = run("obligations", model)["obligations"]
facts = Counter((r["subject"].split("::")[1], r["method"], r["status"]) for r in rows)
for name, count in [("bytes_equal", 2), ("contains_repository", 7), ("last", 1),
                    ("count_index", 1), ("empty_trap", 1), ("short_trap", 1)]:
    if facts[name, "language-range-arithmetic-sound", "PASS"] != count:
        raise SystemExit(f"Missing arithmetic proof for {name}")
floats = {(r["subject"].split("::")[1], r["subject"].split("::")[2]): r["status"]
          for r in rows if "float-finite:" in r["identity"]}
for name in ("reciprocal", "zero_prefix", "zero_middle"):
    if (floats[name, "b2"] != "PASS"
            or floats[name, "b3"] != ("PASS" if name == "reciprocal" else "UNKNOWN")):
        raise SystemExit(f"Wrong prefix finiteness for {name}")
if (facts["product_index", "language-exact-sequence-range", "PASS"] != 1
        or facts["count_index", "language-exact-sequence-range", "PASS"] != 1
        or facts["short_trap", "runtime-checked-sequence-index", "UNKNOWN"] != 1
        or facts["product_trap", "runtime-checked-sequence-index", "UNKNOWN"] != 1
        or facts["empty_trap", "symbolic-Checked", "UNKNOWN"] != 1
        or facts["full_trap", "symbolic-Checked", "UNKNOWN"] != 1
        or facts["fits", "language-exact-sequence-range", "PASS"] != 1
        or facts["too_short", "runtime-checked-sequence-index", "UNKNOWN"] != 1
        or facts["maybe_last", "symbolic-Checked", "UNKNOWN"] != 1):
    raise SystemExit("Incorrect exact or capacity bound")


def seq(items):
    return {"sequence": {"values": items}}


def data(value):
    return seq([{"byte": {"value": b}} for b in value])


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    req = root / "request.json"
    for module, path in [("proofs.sequence_steps", model), ("commons.pressure.lifecycle", source)]:
        (root / module).write_text(run("canonicalize", path)["json"])

    def execute(module, name, args, budget, code=0):
        req.write_text(json.dumps(dict(schema_version="0.1", arguments=args, step_budget=budget,
                                       target=dict(module=module, function=name))))
        return run("execute", root / module, req, code=code)

    proof = "proofs.sequence_steps"
    for n in range(5):
        args = [data(bytes(n)), data(bytes(range(5)))]
        if execute(proof, "count_index", args, 100)["returned"] != [{"byte": {"value": n}}]:
            raise SystemExit("Wrong count for length " + str(n))
        args[1] = data(bytes(range(17)))
        if execute(proof, "product_index", args, 100)["returned"] != [{"byte": {"value": 2**n}}]:
            raise SystemExit("Wrong product for length " + str(n))
        bits = execute(proof, "reciprocal", args[:1], 100)["returned"][0]["float"]["bits"]
        if bits != int.from_bytes(struct.pack(">d", 2.0**-n), "big"):
            raise SystemExit("Wrong reciprocal for length " + str(n))
    for name, args, trap in [("zero_prefix", [data(b"")], "float div"),
                             ("zero_middle", [data(b"ab")], "float div"),
                             ("empty_trap", [data(b"")], "overflow"),
                             ("short_trap", [data(b"abc"), data(b"x")], "bounds"),
                             ("full_trap", [data(b"abcd")], "overflow"),
                             ("product_trap", [data(b""), data(b"x")], "bounds"),
                             ("maybe_last", [data(b"")], "overflow"),
                             ("too_short", [data(b"abcd"), data(b"abcd")], "bounds")]:
        failed = execute(proof, name, args, 100, 1)
        if failed["status"] != "runtime_failure" or trap not in failed["failure"]["reason"]:
            raise SystemExit(failed["failure"])

    full = bytes(range(256))
    cases = [
        (b"", full), (full, b""), (full, full[::-1]), (b"abc", b"abd"),
        ([], b""), ([b"", b"ab", b"x", b"a"], b"a"),
        ([b"a", b"x", b"", b"ab"], b"a"), ([b"x", b"xx"], b"z"),
        ([full] * 32, full), ([b""] * 32, full),
    ]
    for values, needle in cases:
        nested = isinstance(values, list)
        name = "contains_repository" if nested else "bytes_equal"
        args = [seq(list(map(data, values))) if nested else data(values), data(needle)]
        expected = needle in values if nested else values == needle
        predicted = execute(proof, name, args, 10000)["returned"][0]["integer"]["value"]
        for delta in (0, 1):
            budget = predicted - delta
            result = execute("commons.pressure.lifecycle", name, args, budget, delta)
            if (result["steps"] != budget or result["status"] !=
                    ("budget_exhausted" if delta else "returned") or
                    (not delta and result["returned"] != [{"boolean": {"value": expected}}])):
                raise SystemExit((name, predicted, result["status"], result["steps"]))
        print(name, len(values), len(needle), expected, predicted)
