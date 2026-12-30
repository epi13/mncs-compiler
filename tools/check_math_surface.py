"""Replay mncs-math P001 against the Gen-10 source frontend."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def probe(cli, path, name):
    args = "x, x" if name == "pow" else "x"
    path.write_text(
        "mncs 0.19; module math.pressure; "
        f"fn probe(x: f64) -> (result: f64) {{ return {name}({args}); }}\n"
    )
    run = subprocess.run([cli, "canonicalize", path], capture_output=True, timeout=60)
    data = json.loads(run.stdout)
    if run.returncode == 0:
        body = json.loads(data["json"])["functions"][0]["body"]
        return [op["kind"] for block in body["blocks"] for op in block["operations"]]
    if run.returncode != 2 or not all(d["stage"] == "elaboration" for d in data):
        raise SystemExit(f"Unexpected frontend failure for {name}: {data}")
    return [d["code"] for d in data]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        results = {
            name: probe(sys.argv[1], Path(directory) / "probe.mncs", name)
            for name in ("sin", "cos", "exp", "log", "sqrt", "floor", "ceil", "round", "trunc", "pow")
        }
    print(json.dumps(results, indent=2))
    for name, operations in results.items():
        expected = ({"float": {"operator": "pow"}} if name == "pow"
                    else {"float_intrinsic": {"function": name}})
        if operations != [expected]:
            raise SystemExit(f"Unexpected Gen-10 operation for {name}: {operations}")
