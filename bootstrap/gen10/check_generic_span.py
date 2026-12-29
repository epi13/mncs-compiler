"""Run the pinned Numerics P-015 corpus and independent window controls."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli, numerics = sys.argv[1:]
fixture = Path(numerics) / "repros/P-015-generic-span-copy"
source = Path(__file__).with_name("generic_span.mncs")
backends = ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
            "mncs-cranelift", "mncs-portable-wasm-mvp")


def integer(x):
    return {"integer": {"value": x, "type": {"bits": 64, "signed": False}}}


def sequence(xs):
    return {"sequence": {"values": list(map(integer, xs))}}


def run(path, corpus, backend, expected):
    report = json.loads(subprocess.check_output([
        cli, "experiment", "run", path, "--backend", backend, "--corpus", corpus,
        "--output-dir", root / path.stem / backend,
    ], timeout=300))
    if report["backend"]["name"] != backend or len(report["cases"]) != len(expected):
        raise SystemExit(f"{backend}: backend or case count mismatch")
    observed = {r["case_id"]: (r["status"], r["returned"]) for r in report["cases"]}
    if observed != expected:
        raise SystemExit(f"{backend}: wrong span results {observed}")


cases = []
answers = {}


def add(key, function, widths, arguments, result):
    cases.append({"id": key, "request": {
        "schema_version": "0.1", "step_budget": 4096,
        "target": {"module": "proofs.span", "function": function},
        "type_arguments": [{"kind": "nat", "value": w} for w in widths],
        "arguments": arguments,
    }})
    answers[key] = ("runtime_failure", []) if result is None else ("returned", [sequence(result)])


add("typed", "left", [], [sequence([1, 2, 3, 4])], [2, 3, 4, 4])
for size in (1, 4, 9):
    xs = list(range(size))
    add(f"overlap-{size}", "overlap", [size], [sequence(xs)], [0] + xs[:-1])
for key, d, s, n, result in [
    ("insert", 1, 0, 2, [0, 8, 9, 3]), ("empty", 4, 2, 0, [0, 1, 2, 3]),
    ("past-dst", 3, 0, 2, None), ("past-src", 0, 1, 2, None),
    ("wrap-dst", 2**64-1, 0, 2, None), ("wrap-src", 0, 2**64-1, 2, None),
]:
    add(key, "transfer", [4, 7], [sequence(range(4)), sequence([8, 9]),
                                  integer(d), integer(s), integer(n)], result)

def check_windows(path, proved, unresolved):
    records = json.loads(subprocess.check_output([cli, "obligations", path], timeout=60))
    actual = Counter()
    for record in records["obligations"]:
        if "span-copy" not in record["method"]:
            continue
        name = record["subject"].split("::")[1]
        if "__spec_" in name:
            name = name.split("__spec_")[0] + "__spec"
        passed = record["status"] == "PASS"
        if passed and (not record["dependencies"] or record["freshness"] != "current"):
            raise SystemExit(f"Missing span proof dependencies {record}")
        actual[name, record["status"], record["method"]] += 1
    expected = Counter((name, "PASS", "language-guarded-span-copy") for name in proved)
    expected.update((name, "UNKNOWN", "runtime-checked-span-copy") for name in unresolved)
    if expected != actual:
        raise SystemExit(f"Unexpected span bounds in {path}: {actual} != {expected}")


check_windows(source.with_name("span_partitions.mncs"), ["rotate"] * 2,
              ["short_dst", "short_src", "unrelated"])
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    specialized = root / "rotation.mncs"
    specialized.write_text((fixture / "repro.mncs").read_text() +
                           "\nfn main(xs: [f64; 4], k: u64) -> (result: [f64; 4]) "
                           "{ return rot_sym<4>(xs, k); }\n")
    check_windows(specialized, ["rot_sym__spec"] * 2, ["rot_sym"] * 2)
    for width, code in (("N", "MNB142"), ("4", "MNE265")):
        bad = root / "view.mncs"
        bad.write_text("mncs 0.19; module proofs.invalid; "
                       f"fn bad<N: Nat>(xs: [u64; up_to {width}]) -> (result: [u64; up_to {width}]) "
                       "{ return copy_span(xs, 0, xs, 0, 0); }")
        rejected = subprocess.run([cli, "canonicalize", bad], capture_output=True, timeout=60)
        if rejected.returncode != 2 or code not in {e["code"] for e in json.loads(rejected.stdout)}:
            raise SystemExit(f"View destination diagnostic changed: {rejected.stdout[:500]}")
    corpus = root / "controls.json"
    corpus.write_text(json.dumps({"schema_version": "0.1", "name": "span", "cases": cases}))
    original = fixture / "corpus.json"
    case, = json.loads(original.read_text())["cases"]
    for backend in backends:
        run(fixture / "repro.mncs", original, backend, {case["id"]: ("returned", case["expected"])})
        run(source, corpus, backend, answers)
        print(f"{backend}: Numerics P-015 and {len(cases)} controls passed", flush=True)
