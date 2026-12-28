"""Exercise checked u32 arithmetic and byte-derived indices on each Gen-10 backend."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("decoder.mncs")
backends = ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
            "mncs-cranelift", "mncs-portable-wasm-mvp")
cases = []
answers = {}


def u32(n):
    return {"integer": {"value": n, "type": {"bits": 32, "signed": False}}}


def add(name, value, answer, length=0):
    key = f"{name}-{value:08x}"
    data = value.to_bytes(4, "big") + bytes(8)
    args = [{"sequence": {"values": [{"byte": {"value": x}} for x in data]}}]
    if length:
        args.append({"sequence": {"values": [u32(i) for i in range(length)]}})
    cases.append({"id": key, "request": {
        "schema_version": "0.1", "arguments": args, "step_budget": 32768,
        "target": {"module": "proofs.decoder", "function": name},
    }})
    answers[key] = answer


# Exercise every high byte with all low bits set, plus the exact signed
# boundary and both original Store canary inputs.
for high in range(256):
    n = (high << 24) | 0xffffff
    add("object_namespace", n, n)
for n in (0, 7, 0x80000000, 0xfffffffe):
    add("object_namespace", n, n)
add("too_large", 0xfffffffe, 0xffffffff)
add("too_large", 0xffffffff, None)
add("last_slot", 0xffffffff, 511, 512)
add("one_short", 0xfeffffff, 509, 511)
add("one_short", 0xffffffff, None, 511)

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    corpus = root / "cases.json"
    corpus.write_text(json.dumps({"schema_version": "0.1", "name": "decoder",
                                  "cases": cases}), encoding="ascii")
    for backend in backends:
        result = json.loads(subprocess.check_output([
            sys.argv[1], "experiment", "run", source, "--backend", backend,
            "--corpus", corpus, "--output-dir", root / backend,
        ], timeout=300))
        rows = result["cases"]
        if (result["backend"]["name"] != backend or len(rows) != len(answers)
                or {r["case_id"] for r in rows} != answers.keys()):
            raise SystemExit(f"{backend}: wrong backend or case coverage")
        for row in rows:
            answer = answers[row["case_id"]]
            expected = ("runtime_failure", []) if answer is None else ("returned", [u32(answer)])
            if (row["status"], row["returned"]) != expected:
                raise SystemExit(f"{backend}: {row}, expected {expected}")
        print(f"{backend}: {len(rows)} cases matched", flush=True)
