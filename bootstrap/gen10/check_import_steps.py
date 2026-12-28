"""Prove calls through two aliases with colliding leaf names and distinct costs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]


def run(*args, roots=(), code=0):
    env = dict(os.environ, MNCS_LIBRARY_PATH=os.pathsep.join(map(str, roots)))
    result = subprocess.run([cli, *args], capture_output=True, env=env, timeout=90)
    if result.returncode != code:
        raise SystemExit((args, result.stdout[:240], result.stderr[:240]))
    if not code:
        return json.loads(result.stdout)


with tempfile.TemporaryDirectory() as directory:
    tmp = Path(directory)
    roots = [tmp / "one", tmp / "two"]
    for root, name, expr in zip(roots, ["fast", "slow"], ["x", "x +% 1 +% 2 +% 3"]):
        (root / "std").mkdir(parents=True)
        (root / "std" / (name + ".mncs")).write_text(
            f"mncs 0.19;\nmodule mncs.std.{name}.v1;\n"
            f"fn cost(x: u64) -> (result: u64) {{ return {expr}; }}\n")
    source = tmp / "main.mncs"
    source.write_text("""mncs 0.19;
module proofs.imports;
use mncs.std.fast.v1 as left;
use mncs.std.slow.v1 as right;
fn total() -> (result: u64) { return left.cost(1) +% right.cost(2); }
""")
    flags = ["--library", roots[0], "--library", roots[1]]
    program = tmp / "program.json"
    program.write_text(run("canonicalize", source, roots=roots)["json"])
    for command in ["iteration-steps", "obligations"]:
        report = run(command, source, *flags)
        assert report == run(command, source, roots=roots), command
        if command == "iteration-steps":
            assert sorted(report["returningCalls"], key=str) == sorted(run(command, program)["returningCalls"], key=str)
        run(command, source, "--library", roots[0], roots=roots, code=2)
        run(command, source, "--library", code=2)
        run(command, source, "--unknown", code=2)
    rows = run("iteration-steps", source, *flags)["returningCalls"]
    costs = {row["subject"]: row["bounds"] for row in rows}
    assert len(costs) == 3 and all(b and b["exact"] for b in costs.values()), costs
    assert len({b["maxSteps"] for b in costs.values()}) == 3
    budget = costs["mncs:0.2:function:proofs.imports::total"]["maxSteps"]
    request = tmp / "request.json"
    request.write_text(json.dumps(dict(schema_version="0.1", arguments=[], step_budget=budget,
                                       target=dict(module="proofs.imports", function="total"))))
    result = run("execute", program, request)
    assert result["steps"] == budget and result["returned"][0]["integer"]["value"] == 9
    print(json.dumps(costs, sort_keys=True))
    original = (roots[0] / "std/fast.mncs").read_text()
    (roots[1] / "std/fast.mncs").write_text(original.replace("return x;", "return 0;"))
    for command in ["iteration-steps", "obligations"]:
        run(command, source, *flags, code=2)
