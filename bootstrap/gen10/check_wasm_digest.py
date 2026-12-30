"""Check exact bytes, effect order and request-scoped digest authority."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("wasm_digest.mncs")
event = dict(kind="sha256_digest", target="sha256_digest", capability="audit")


def data(raw):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in raw]}}


def case(fn, n, status="returned", *, first_completed=False):
    raw = bytes((i * 137 + 255) % 256 for i in range(n))
    request = dict(schema_version="0.1", step_budget=8192, arguments=[data(raw)],
                   target=dict(module="proof.wasm_digest", function=fn))
    effects = [event] if first_completed else []
    expected = []
    if status == "returned":
        value = raw[1:] if fn in ("odd", "twice") else raw
        effects = [dict(event, capability="review") if fn == "second" else event] * (2 if fn == "twice" else 1)
        if fn == "paired":
            effects = [event, dict(event, capability="review")]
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
        backends.extend(["mncs-c11", "mncs-llvm-ir", "mncs-cranelift"])
    if "--object" in sys.argv[2:]:
        backends = ["mncs-cranelift"]
    for backend in backends:
        proc = subprocess.run([cli, "experiment", "run", source, "--backend", backend,
                               "--corpus", corpus, "--output-dir", root / backend / label,
                               *[arg for cap in (grant or "").split() for arg in ("--grant-crypto", cap)]],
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
    if "--object" in sys.argv[2:]:
        os.environ.update(MNCS_CRANELIFT_OBJECT="1", TMPDIR=tmp)
    run("valid", [case("packed", n) for n in range(65)] +
        [case("odd", 1), case("odd", 65), case("exact", 64), case("twice", 65)], "audit")
    run("oversize", [case("packed", 65, "invalid_request")], "audit")
    run("wrong", [case("exact", 64, "invalid_request")], "other")
    run("absent", [case("twice", 65, "unsupported")], None)

    run("partial", [case("partial", 65, "invalid_request", first_completed=True)], "audit")
    run("first-only", [case("packed", 3), case("second", 3, "invalid_request")], "audit")
    run("second-only", [case("packed", 3, "invalid_request"), case("second", 3)], "review")
    run("again", [case("twice", 65)], "audit")
    run("paired-first", [case("paired", 3, "invalid_request", first_completed=True)], "audit")
    run("paired-second", [case("paired", 3, "invalid_request")], "review")
    run("paired-none", [case("paired", 3, "unsupported")], None)
    run("paired-both", [case("paired", 3)], "audit review")
    run("paired-reverse", [case("paired", 3)], "review audit")

    if "--object" in sys.argv[2:]:
        linked = [p.parent for p in root.glob("mncs-aot-*/mncs-run.ready")
                  if (p.parent / "mncs.o").stat().st_size
                  and (p.parent / "mncs-run").is_file()
                  and "mncs_host_sha256_v1" in (p.parent / "driver.c").read_text()]
        if not linked:
            raise SystemExit("missing linked Cranelift digest object")
        print("verified linked Cranelift digest object")
