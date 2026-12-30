"""Exercise exact and live source bounds independently of a concrete view cap."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli, numerics = sys.argv[1:]
probe = Path(numerics) / "repros/P-020-prefix-view"
source = probe / "repro.mncs"
corpus = json.loads((probe / "corpus.json").read_text())
assert len(corpus["cases"]) == 5


def run(path, inputs, label):
    data = root / f"{label}.json"
    data.write_text(json.dumps(inputs))
    report = json.loads(subprocess.check_output([
        cli, "experiment", "run", path, "--backend", backend, "--corpus", data,
        "--output-dir", root / backend / label,
    ], timeout=300))
    actual = {row["case_id"]: (row["status"], row["returned"]) for row in report["cases"]}
    expected = {row["id"]: (row["expected_status"], row.get("expected", []))
                for row in inputs["cases"]}
    if (report["backend"]["name"] != backend or len(report["cases"]) != len(inputs["cases"])
            or actual != expected):
        raise SystemExit((backend, label, actual, expected))


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    narrow = root / "narrow.mncs"
    narrow.write_text(source.read_text().replace("sum_view<1024>", "sum_view<2>"))
    limited = deepcopy(corpus)
    full = next(row for row in limited["cases"] if row["request"]["arguments"][1]["integer"]["value"] == 4)
    full["expected_status"] = "runtime_failure"
    del full["expected"]
    live = root / "live.mncs"
    live.write_text(source.read_text().replace("xs: [f64; N]", "xs: [f64; up_to N]"))
    short = deepcopy(corpus)
    for row in short["cases"]:
        row["request"]["type_arguments"][0]["value"] = 8

    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        run(source, corpus, "original")
        run(narrow, limited, "narrow")
        run(live, short, "live")
        print(backend, "verified P-020 and ten capacity controls", flush=True)
