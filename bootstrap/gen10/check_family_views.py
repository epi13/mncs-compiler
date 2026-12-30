"""Execute Store P1-012/013, P2-002/003 and Web P-002 on each Gen-10 backend."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

cli, store, web = sys.argv[1:]


def number(n, bits=64):
    return {"integer": {"value": n, "type": {"bits": bits, "signed": False}}}


def data(values):
    return {"sequence": {"values": [{"byte": {"value": v}} for v in values]}}


def case(module, fn, args, answer, width=None):
    request = dict(schema_version="0.1", target=dict(module=module, function=fn),
                   arguments=args, step_budget=16384)
    if width is not None:
        request["type_arguments"] = [dict(kind="nat", value=width)]
    return request, [answer]


def execute(source, tests):
    corpus = root / (source.stem + ".json")
    cases = [dict(id=key, request=request, expected_status="returned", expected=answer)
             for key, (request, answer) in tests.items()]
    corpus.write_text(json.dumps(dict(schema_version="0.2", name=source.stem, cases=cases)))
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        report = json.loads(subprocess.check_output([
            cli, "experiment", "run", source, "--backend", backend, "--corpus", corpus,
            "--output-dir", root / backend / source.stem,
        ], timeout=300))
        pending = tests.copy()
        if report["backend"]["name"] != backend:
            raise SystemExit(report["backend"])
        for row in report["cases"]:
            _, answer = pending.pop(row["case_id"])
            if row["status"] != "returned" or row["returned"] != answer:
                raise SystemExit((backend, row["case_id"], row["status"], row["returned"], answer))
        if pending:
            raise SystemExit(list(pending))
        print(backend, source.stem, len(tests), "passed", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = Path(web) / "repro/borrow-field-view.mncs"
    program = json.loads(json.loads(subprocess.check_output([cli, "canonicalize", source]))["json"])
    wrap, = program["record_types"]
    payload = data(bytes(range(256)) * 4)
    record = {"record": dict(type_identity=wrap["identity"], name="Wrap",
                             fields=[["data", payload], ["len", number(7)]])}
    execute(source, {
        "direct": case(program["module"], "via_direct", [payload, number(7)], number(1024)),
        "field": case(program["module"], "via_field", [record], number(1024)),
    })

    module = "proof.store_views"
    source = root / "store_views.mncs"
    text = Path(__file__).with_name(source.name).read_text()
    chunk = (Path(store) / "src/store/chunk.mncs").read_text()
    tests = {"use8": case(module, "use8", [data(range(8))], number(8))}
    generation = (Path(store) / "src/store/generation.mncs").read_text()
    for name in ("header", "header_validate"):
        original, = re.findall(rf"^fn {name}\(.*?^\}}", generation, re.M | re.S)
        text += "\n" + original + "\n"
    for n in range(9):
        tests[f"vlen-{n}"] = case(module, "vlen", [data(range(n))], number(n), 8)
        tests[f"forward-{n}"] = case(module, "forward", [data(range(n))], number(1 if n < 8 else 2))
    for count in (0, 1, 256, 65536, 16777216, 2**32 - 1):
        tests[f"roundtrip-{count}"] = case(module, "roundtrip", [number(count, 32)], number(5 if count else 0))
    for offset, code in ((0, 2), (1, 2), (2, 3), (3, 4), (7, 5)):
        buf = [77, 71, 1, 0, 0, 0, 0, 0]
        buf[offset] ^= 1
        tests[f"bad-{offset}"] = case(module, "forward", [data(buf)], number(code))
    legacy = root / "legacy.mncs"
    legacy.write_text(text.replace("mncs 0.16;", "mncs 0.13;"))
    refusal = subprocess.run([cli, "obligations", legacy], capture_output=True, timeout=60)
    if refusal.returncode != 2 or [d["code"] for d in json.loads(refusal.stdout)] != ["MNE117", "MNE133"] * 3:
        raise SystemExit(("unexpected legacy diagnostics", refusal.stdout[:1500]))
    for n in (4, 8, 16, 32):
        # Compare the host-instantiated function with the actual Store implementation.
        original, = re.findall(rf"^fn tail_ok{n}\(.*?^\}}", chunk, re.M | re.S)
        text += "\n" + original + "\n"
        for length in [*range(n + 2), 2**64 - 1]:
            values = [255 if i < length else 0 for i in range(n)]
            for dirty in (False, True):
                if dirty:
                    values[-1] = 1
                answer = {"boolean": {"value": 0 < length <= n and (not dirty or length == n)}}
                for fn, width in (("tail_ok", n), (f"tail_ok{n}", None)):
                    key = f"{fn}-{n}-{length}-{int(dirty)}"
                    tests[key] = case(module, fn, [data(values), number(length)], answer, width)
    source.write_text(text)
    execute(source, tests)
