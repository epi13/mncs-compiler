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


def check_mean(path, name, expected, producer=None):
    env = {**os.environ, "MNCS_LIBRARY_PATH": str(repo / "src")}
    report = json.loads(subprocess.check_output([cli, "obligations", path], env=env, timeout=120))
    def finite(function):
        return [r for r in report["obligations"] if f"::{function}::" in r["subject"]
                and ":float-finite:" in r["identity"]]
    row, = finite(name)
    if row["status"] != expected:
        raise SystemExit((name, expected, row))
    if producer:
        step, = finite(producer)
        if (row["freshness"] != "current" or row.get("fallback") or step["status"] != "UNKNOWN"
                or step["subject"] not in row["dependencies"]):
            raise SystemExit(("lost reduction dependency or overflow check", name))
        result = subprocess.run([cli, "verify", path], capture_output=True, env=env, timeout=120)
        if result.returncode not in (0, 1):
            raise SystemExit(result.stderr[:500])
        decisions = {r["obligation"]: r["status"] for r in json.loads(result.stdout)}
        if decisions.get(row["identity"]) != "PASS" or decisions.get(step["identity"]) != "UNKNOWN":
            raise SystemExit("Verifier disagrees on guarded reduction")


# The minimal reproducer lacks a nonempty guard, unlike the real mean.
check_mean(repro, "vmean", "UNKNOWN")
check_mean(source, "mean_view", "PASS", "sum_view")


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
    check_mean(inferred, "mean_view", "PASS", "sum_view")
    probe = root / "probe.mncs"
    raw = repro.read_text()
    guarded = raw.replace("return vsum(view)", "if view.len == 0 { return 0.0; }\n    return vsum(view)")
    probe.write_text(guarded)
    check_mean(probe, "vmean", "PASS", "vsum")
    for old, new in (
        ("view.len == 0", "view.len == 1"),
        ("view.len == 0", "view.len != 0"),
        ("acc + view[i]", "view[i]"),
        ("view.len as f64", "(view.len -% 1) as f64"),
        ("view.len == 0", "view.len == 0 && view.len > 1"),
    ):
        if guarded.count(old) != 1:
            raise SystemExit(("fixture drift", old))
        probe.write_text(guarded.replace(old, new))
        check_mean(probe, "vmean", "UNKNOWN")
    probe.write_text(guarded.replace("vmean<N: Nat>(", "vmean<N: Nat>(other: [f64; up_to N], ")
                     .replace("view.len == 0", "other.len == 0"))
    check_mean(probe, "vmean", "UNKNOWN")
    print("Verified guarded reduction proofs and retained checks", flush=True)
    for backend in ("mncs-research-bytecode", "mncs-portable-wasm-mvp", "mncs-c11",
                    "mncs-llvm-ir", "mncs-cranelift"):
        baseline = execute(source, backend, root / "explicit" / backend)
        candidate = execute(inferred, backend, root / "inferred" / backend)
        if candidate != baseline:
            raise SystemExit((backend, "capacity inference changed results or traps"))
        print(backend, "matched all 39 explicit and inferred outcomes", flush=True)
