"""Check exact Nat inference, contextual element checking and Numerics P-019."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
repo = Path(sys.argv[2]).resolve()
env = {**os.environ, "MNCS_LIBRARY_PATH": str(repo / "src")}
fixture = Path(__file__).with_name("literal_dimensions.mncs")
original = repo / "repros/P-019-literal-generic-inference/repro.mncs"


def refuse(path, code, fragment):
    reply = subprocess.run([cli, "source-study", path, "--node-id", "probe"],
                           env=env, capture_output=True, timeout=120)
    rows = json.loads(reply.stdout)["diagnostics"]
    if not reply.returncode or not any(
        row["code"] == code and fragment in row["message"] for row in rows
    ):
        raise SystemExit((path, code, fragment, rows[:3]))


def run(path, module, expected, backend):
    cases = [{"id": name, "request": {
        "schema_version": "0.1", "step_budget": 100000,
        "target": {"module": module, "function": name}, "arguments": [],
    }} for name in expected]
    corpus = root / "inputs.json"
    corpus.write_text(json.dumps({"schema_version": "0.1", "name": "dimensions", "cases": cases}))
    report = json.loads(subprocess.check_output([
        cli, "experiment", "run", path, "--backend", backend, "--corpus", corpus,
        "--output-dir", root / module / backend,
    ], env=env, timeout=300))
    actual = {r["case_id"]: r["returned"] for r in report["cases"]}
    if (report["backend"]["name"] != backend or len(report["cases"]) != len(expected)
            or any(r["status"] != "returned" for r in report["cases"]) or actual != expected):
        raise SystemExit((backend, module, actual))


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    refuse(original, "MNE183", "sequence literals require")
    probe = root / "probe.mncs"
    text = original.read_text()
    if not text.startswith("mncs 0.16;"):
        raise SystemExit("Unexpected P-019 profile")
    probe.write_text(text.replace("mncs 0.16;", "mncs 0.19;", 1))
    bad = root / "bad.mncs"
    for expr, code, message in [
        ("width([])", "MNE220", "cannot infer N"),
        ("width([1; 0])", "MNE220", "cannot infer N"),
        ("width([1; 4097])", "MNE220", "cannot infer N"),
        ("combine([1,2], [3])", "MNE220", "conflicting arguments for N"),
        ("nested([[1,2],[3]])", "MNE220", "conflicting arguments for N"),
        ("width([true, false])", "MNE185", "element"),
        ("flex([1,2])", "MNE220", "cannot infer N"),
        ("element([1,2])", "MNE220", "cannot infer T"),
    ]:
        bad.write_text(fixture.read_text() + """
fn flex<N: Nat>(v: [u64; up_to N]) -> (result: u64) { return v.len; }
fn element<N: Nat, T>(v: [T; N]) -> (result: u64) { return v.len; }
fn bad() -> (result: u64) { return """ + expr + "; }")
        refuse(bad, code, message)

    answers = {key: [{"integer": {"type": {"bits": 64, "signed": False}, "value": value}}]
               for key, value in dict(list=3, repeated=7, pair=13, grid=23, repeated_grid=43,
                                      limit=4096, typed=42).items()}
    one = [{"float": {"type": {"bits": 64}, "bits": 0x3ff0000000000000}}]
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        run(probe, "litinfer.probe", {"probe": one}, backend)
        run(fixture, "proof.lanes", answers, backend)
        print(backend, "verified P-019 and seven exact literal dimensions", flush=True)
