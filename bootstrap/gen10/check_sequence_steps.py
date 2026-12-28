"""Test sequence-length proofs and pre-execution Commons cost predictions."""
from collections import Counter
import json
from pathlib import Path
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
for name, count in [("bytes_equal", 2), ("contains_repository", 6), ("last", 1)]:
    if facts[name, "language-range-arithmetic-sound", "PASS"] != count:
        raise SystemExit(f"Missing arithmetic proof for {name}")
if (facts["fits", "language-exact-sequence-range", "PASS"] != 1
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
    for name, args, trap in [("maybe_last", [data(b"")], "overflow"),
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
