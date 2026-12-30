"""Replay Numerics P-018 against the pinned consumer, without editing its checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
repo = Path(sys.argv[2]).resolve()
repro = repo / "repros/P-018-inference-view-bounds/repro.mncs"
source = repo / "src/numerics/vec_float_reduce.mncs"
corpus = repo / "tests/corpora/vec_float_reduce.json"
cases = json.loads(corpus.read_bytes())["cases"]
# Wire serialization omits empty payloads on fieldless finite variants.
for case in cases:
    for value in case.get("expected") or []:
        if value.get("finite", {}).get("payload") == []:
            del value["finite"]["payload"]
oracle = {c["id"]: (c["expected_status"], c.get("expected")) for c in cases}
means = [c for c in cases if c["request"]["target"]["function"] == "mean_view"]
if len(oracle) != len(cases) or len(cases) != 39 or len(means) != 2:
    raise SystemExit("Unexpected Numerics reduction corpus")

study = json.loads(subprocess.check_output(
    [cli, "source-study", repro, "--node-id", "repro"], timeout=120))
if (study["compilation_status"] not in ("completed", "completed_with_unresolved_obligations")
        or not study["selected_ssa_identity"]
        or any(d["code"] != "CMP301" for d in study["diagnostics"])):
    raise SystemExit("P-018 did not elaborate cleanly")


def execute(path, backend, out):
    report = json.loads(subprocess.check_output(
        [cli, "experiment", "run", path, "--backend", backend, "--corpus", corpus,
         "--output-dir", out], env={**os.environ, "MNCS_LIBRARY_PATH": str(repo / "src")},
        timeout=300))
    if report["backend"]["name"] != backend or report["status"] not in ("PASS", "UNKNOWN"):
        raise SystemExit((backend, report["status"]))
    results = {}
    for row in report["cases"]:
        key = row["case_id"]
        status, expected = oracle[key]
        if key in results or row["status"] != status or row["status_met"] is not True:
            raise SystemExit((backend, key, row))
        if status == "returned":
            if row["expectation_met"] is not True or row["returned"] != expected:
                raise SystemExit((backend, key, "wrong typed result"))
        elif status != "runtime_failure" or not row["failure_reason"]:
            raise SystemExit((backend, key, "missing trap"))
        results[key] = (status, row["returned"], row["failure_reason"])
    if results.keys() != oracle.keys():
        raise SystemExit((backend, "missing cases"))
    return results


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    conflict = root / "conflict.mncs"
    conflict.write_text("""mncs 0.16;
module probe.conflict;
fn both<N: Nat>(x: [f64; up_to N], y: [f64; up_to N]) -> (result: u64) {
    return x.len +% y.len;
}
fn mismatch(x: [f64; up_to 4], y: [f64; up_to 8]) -> (result: u64) {
    return both(x, y);
}
""")
    rejected = subprocess.run([cli, "canonicalize", conflict], capture_output=True, timeout=120)
    if rejected.returncode != 2 or not any(
        d["code"] == "MNE220" and "conflicting arguments for N" in d["message"]
        for d in json.loads(rejected.stdout)
    ):
        raise SystemExit("Conflicting view capacities must not infer a common N")

    original = source.read_bytes()
    if original.count(b"sum_view<N>(view)") != 1:
        raise SystemExit("Expected exactly one explicit capacity workaround")
    inferred = root / source.name
    inferred.write_bytes(original.replace(b"sum_view<N>(view)", b"sum_view(view)"))
    for backend in ("mncs-research-bytecode", "mncs-portable-wasm-mvp", "mncs-c11",
                    "mncs-llvm-ir", "mncs-cranelift"):
        baseline = execute(source, backend, root / "explicit" / backend)
        candidate = execute(inferred, backend, root / "inferred" / backend)
        if candidate != baseline:
            raise SystemExit((backend, "capacity inference changed results or traps"))
        print(backend, "matched all 39 explicit and inferred outcomes", flush=True)
