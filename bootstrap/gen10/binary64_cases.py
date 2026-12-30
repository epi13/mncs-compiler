"""Shared exact-bit corpus checks for Gen-10 binary64 consumers."""
import json
import struct
import subprocess
import sys


def real(x):
    return {"float": {"bits": struct.unpack(">Q", struct.pack(">d", x))[0], "type": {"bits": 64}}}


def case(name, fn, args, answer=None, *, module="fvec.probe"):
    return dict(id=name, request=dict(schema_version="0.1", target=dict(module=module, function=fn),
                                     arguments=args, step_budget=16384),
                expected_status="runtime_failure" if answer is None else "returned",
                expected=[] if answer is None else [answer])


def run(source, tests, root):
    corpus = root / (source.stem + ".json")
    corpus.write_text(json.dumps(dict(schema_version="0.2", name=source.stem, cases=tests)))
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        proc = subprocess.run([sys.argv[1], "experiment", "run", source, "--backend", backend,
                               "--corpus", corpus, "--output-dir", root / backend / source.stem],
                              capture_output=True, timeout=180)
        report = json.loads(proc.stdout)
        if not isinstance(report, dict) or report.get("backend", {}).get("name") != backend:
            raise SystemExit((backend, str(report)[:800], proc.stderr[:400]))
        pending = {t["id"]: t for t in tests}
        for row in report["cases"]:
            test = pending.pop(row["case_id"])
            if row["status"] != test["expected_status"] or row["returned"] != test["expected"]:
                raise SystemExit((backend, row["case_id"], row["status"], row["returned"], row.get("failure_reason")))
        if pending or proc.returncode:
            raise SystemExit((backend, pending.keys(), proc.returncode, proc.stderr[:500]))
        print(backend, source.stem, len(tests), "passed", flush=True)
