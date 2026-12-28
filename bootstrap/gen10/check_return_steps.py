"""Exhaust finite search inputs and check entry-to-return step extrema."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]


def run(*args, code=0):
    p = subprocess.run([cli, *args], capture_output=True, timeout=90)
    if p.returncode != code:
        raise SystemExit((args, p.stdout[:300], p.stderr[:200]))
    return json.loads(p.stdout)


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "program.json"
    request = Path(directory) / "request.json"
    path.write_text(run("canonicalize", Path(__file__).with_name("return_steps.mncs"))["json"])
    report = run("iteration-steps", path)
    assert all(row["formula"] is None for row in report["iterations"])
    calls = {r["function"]: r["bounds"] for r in report["returningCalls"]}
    # The failing path has a different charge and remains executable.
    assert calls.pop("checked") == dict(minSteps=4, maxSteps=4, exact=True)
    for flag in (False, True):
        req = dict(schema_version="0.1", arguments=[{"boolean": {"value": flag}}], step_budget=4,
                   target=dict(module="proofs.return_steps", function="checked"))
        request.write_text(json.dumps(req))
        result = run("execute", path, request, code=int(flag))
        assert (result["status"], result["steps"]) == (
            ("runtime_failure", 2) if flag else ("returned", 4)
        )
    assert set(calls) == {"search", "twice", "fixed"}
    for name, bounds in calls.items():
        steps = []
        for n in ([4] if name == "fixed" else range(5)):
            for values in itertools.product([False, True], repeat=n):
                args = [{"sequence": {"values": [{"boolean": {"value": v}} for v in values]}}]
                req = dict(schema_version="0.1", arguments=args, step_budget=bounds["maxSteps"],
                           target=dict(module="proofs.return_steps", function=name))
                request.write_text(json.dumps(req))
                result = run("execute", path, request)
                first = values.index(True) if any(values) else n
                expected = first + (150 if name != "fixed" and first < n else 0)
                if name == "twice":
                    expected *= 2
                assert result["status"] == "returned" and result["returned"][0]["integer"]["value"] == expected
                steps.append(result["steps"])
        assert bounds == dict(minSteps=min(steps), maxSteps=max(steps), exact=False), (name, bounds, steps)
        print(name, len(steps), min(steps), max(steps))

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "nested.json"
    request = Path(directory) / "request.json"
    raw = run("canonicalize", Path(__file__).with_name("nested_steps.mncs"))["json"]
    path.write_text(raw)
    bounds = run("iteration-steps", path)["returningCalls"][0]["bounds"]
    rows = [bits for n in range(3) for bits in itertools.product([False, True], repeat=n)]
    steps = []
    for count in range(3):
        for matrix in itertools.product(rows, repeat=count):
            values = [{"sequence": {"values": [{"boolean": {"value": v}} for v in row]}}
                      for row in matrix]
            req = dict(schema_version="0.1", arguments=[{"sequence": {"values": values}}],
                       step_budget=bounds["maxSteps"],
                       target=dict(module="proofs.nested_steps", function="search"))
            request.write_text(json.dumps(req))
            result = run("execute", path, request)
            flat = sum(matrix, ())
            expected = 50 + flat.index(True) if any(flat) else len(flat)
            assert result["returned"][0]["integer"]["value"] == expected
            steps.append(result["steps"])
    assert len(steps) == 57
    assert bounds == dict(minSteps=min(steps), maxSteps=max(steps), exact=False), (bounds, steps)
    print("nested", len(steps), min(steps), max(steps))
    for index, field in itertools.product(range(2), ["header", "backedge"]):
        program = json.loads(raw)
        body = program["functions"][0]["body"]
        target = body["bounded_iterations"][index][field]
        block = next(b for b in body["blocks"] if b["id"] == target)
        block["operations"][-2]["kind"]["constant"]["value"] += 1
        path.write_text(json.dumps(program))
        assert run("iteration-steps", path)["returningCalls"][0]["bounds"] is None
