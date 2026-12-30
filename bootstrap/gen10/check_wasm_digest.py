"""Check exact bytes, effect order and request-scoped digest authority."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("wasm_digest.mncs")
event = dict(kind="sha256_digest", target="sha256_digest", capability="audit")


def data(raw):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in raw]}}


def case(fn, n, status="returned"):
    raw = bytes((i * 137 + 255) % 256 for i in range(n))
    request = dict(schema_version="0.1", step_budget=8192, arguments=[data(raw)],
                   target=dict(module="proof.wasm_digest", function=fn))
    effects = [event] if fn == "partial" else []
    expected = []
    if status == "returned":
        value = raw[1:] if fn in ("odd", "twice") else raw
        effects = [dict(event, capability="review") if fn == "second" else event] * (2 if fn == "twice" else 1)
        for _ in effects:
            value = hashlib.sha256(value).digest()
        expected = [data(value)]
    return dict(id=f"{fn}-{n}", request=request, expected_status=status, expected=expected,
                expected_effects=effects, prohibit_unexpected_effects=True)


def run(label, cases, grant):
    corpus = root / f"{label}.json"
    corpus.write_text(json.dumps(dict(schema_version="0.2", name=label, cases=cases)))
    backends = ["mncs-research-bytecode", "mncs-portable-wasm-mvp"]
    if "--native" in sys.argv[2:]:
        backends.extend(["mncs-c11", "mncs-llvm-ir"])
    for backend in backends:
        proc = subprocess.run([cli, "experiment", "run", source, "--backend", backend,
                               "--corpus", corpus, "--output-dir", root / backend / label,
                               *(["--grant-crypto", grant] if grant else [])],
                              capture_output=True, timeout=120)
        report = json.loads(proc.stdout)
        pending = {row["id"]: row for row in cases}
        if proc.returncode != int(any(c["expected_status"] != "returned" for c in cases)) or report["backend"]["name"] != backend:
            raise SystemExit((backend, label, proc.returncode, proc.stdout[-500:]))
        for row in report["cases"]:
            expected = pending.pop(row["case_id"])
            if (row["status"] != expected["expected_status"] or row["returned"] != expected["expected"]
                    or row["effects_met"] is not True):
                raise SystemExit((backend, label, row))
        if pending:
            raise SystemExit(list(pending))
        print(backend, label, len(cases), "passed")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    run("valid", [case("packed", n) for n in range(65)] +
        [case("odd", 1), case("odd", 65), case("exact", 64), case("twice", 65)], "audit")
    run("oversize", [case("packed", 65, "invalid_request")], "audit")
    run("wrong", [case("exact", 64, "invalid_request")], "other")
    run("absent", [case("twice", 65, "unsupported")], None)

    run("partial", [case("partial", 65, "invalid_request")], "audit")
    run("first-only", [case("packed", 3), case("second", 3, "invalid_request")], "audit")
    run("second-only", [case("packed", 3, "invalid_request"), case("second", 3)], "review")
    run("again", [case("twice", 65)], "audit")
