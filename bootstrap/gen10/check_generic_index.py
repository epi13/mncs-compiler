"""Qualify generic checked_index specialization and actual-length checks."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli, numerics = sys.argv[1:]
probe = Path(numerics) / "repros/P-016-generic-checked-index-crash"
source = Path(__file__).with_name("generic_index.mncs")


def integer(x):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": x}}


def sequence(xs):
    return {"sequence": {"values": list(map(integer, xs))}}


def execute(path, corpus, backend, expected):
    report = json.loads(subprocess.check_output([
        cli, "experiment", "run", path, "--backend", backend, "--corpus", corpus,
        "--output-dir", root / backend / path.stem,
    ], timeout=300))
    rows = report["cases"]
    actual = {row["case_id"]: (row["status"], row["returned"]) for row in rows}
    if report["backend"]["name"] != backend or len(rows) != len(expected) or actual != expected:
        raise SystemExit((backend, path, actual))


program = json.loads(json.loads(subprocess.check_output(
    [cli, "canonicalize", source], timeout=120))["json"])
evidence = {fn["name"]: op["kind"]["sequence_project"]["evidence"]
            for fn in program["functions"] for block in fn["body"]["blocks"]
            for op in block["operations"] if "sequence_project" in op["kind"]}
if (evidence["read_view"] != "checked_bound"
        or "runtime_checked" not in evidence["other"]
        or "runtime_checked" not in evidence["forwarded"]):
    raise SystemExit(("wrong projection evidence", evidence))

cases, answers = [], {}


def add(key, function, n, arrays, index, answer):
    cases.append({"id": key, "request": {
        "schema_version": "0.1", "step_budget": 4096,
        "target": {"module": "proofs.generic_index", "function": function},
        "type_arguments": [{"kind": "nat", "value": n}],
        "arguments": [sequence(xs) for xs in arrays] + [integer(index)],
    }})
    answers[key] = ("runtime_failure", []) if answer is None else ("returned", [integer(answer)])


for n in (1, 3, 8):
    xs = list(range(10, 10 + n))
    add(f"carry-{n}", "checked", n, [xs], n - 1, n - 1)
    add(f"escape-{n}", "checked", n, [xs], n, None)
    add(f"read-{n}", "forwarded", n, [xs], n - 1, xs[-1])
    add(f"past-{n}", "forwarded", n, [xs], n, None)
add("maximum", "checked", 1, [[4]], 2**64 - 1, None)
add("short", "read_view", 8, [[7, 9]], 1, 9)
add("capacity", "read_view", 8, [[7, 9]], 2, None)
add("empty", "read_view", 8, [[]], 0, None)
add("forward-view", "nested_view", 8, [[6, 7]], 1, 7)
add("forward-short", "nested_view", 8, [[6, 7]], 2, None)
add("sibling", "other", 8, [[1, 2], [3]], 1, None)
add("first", "other", 8, [[1], [3, 4]], 1, None)
add("both", "other", 8, [[1, 2], [3, 4]], 1, 4)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    corpus = root / "controls.json"
    corpus.write_text(json.dumps({"schema_version": "0.1", "name": "indices", "cases": cases}))
    sixty = [{"float": {"type": {"bits": 64}, "bits": 0x404e000000000000}}]
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        execute(probe / "repro.mncs", probe / "corpus.json", backend, {"g1": ("returned", sixty)})
        execute(source, corpus, backend, answers)
        print(backend, "verified Numerics P-016 and", len(cases), "controls", flush=True)
