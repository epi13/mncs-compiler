"""Compare native binary32 and binary64 parameter admission on one compiler."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import gen9


def probe(compiler):
    binary = compiler.read_bytes()
    report = {"compiler_sha256": gen9.digest(binary), "cases": {}}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        exe = root / "compiler"
        exe.write_bytes(binary)
        exe.chmod(0o500)
        for ty in ("f32", "f64"):
            source = (f"mncs 0.19; module proof.float_input; fn add(a: {ty}, b: {ty}) "
                      f"-> (result: {ty}) {{ return a + b; }}")
            request, _ = gen9.project_snapshot(
                [("add.mncs", source.encode())], "mncs:0.2:function:proof.float_input::add"
            )
            path = root / ty
            path.write_bytes(request)
            output = root / (ty + ".wire")
            subprocess.run([exe, path, output], check=True, timeout=60)
            value = json.loads(output.read_bytes(), object_hook=gen9.decode)["value"]
            detail = value["error_detail"]
            report["cases"][ty] = dict(
                source=source, ok=value["ok"], error_code=value["error_code"],
                phase=detail["phase"], start=detail["source_start"], end=detail["source_end"],
                instructions=value["instruction_count"], wire_sha256=gen9.digest(output.read_bytes()),
            )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    result = probe(parser.parse_args().compiler)
    print(json.dumps(result, indent=2))
    if not all(case["ok"] and case["instructions"] for case in result["cases"].values()):
        raise SystemExit(1)
