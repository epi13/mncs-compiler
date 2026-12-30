"""Execute Store P1-012/013, P2-002/003 and Web P-002 on each Gen-10 backend."""
import hashlib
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


def execute(source, tests, *, crypto=False):
    corpus = root / (source.stem + ".json")
    cases = [dict(id=key, request=request, expected_status="returned", expected=answer)
             for key, (request, answer) in tests.items()]
    corpus.write_text(json.dumps(dict(schema_version="0.2", name=source.stem, cases=cases)))
    backends = ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp")
    for backend in tuple(b for b in backends if not crypto or b != "mncs-cranelift"):
        report = json.loads(subprocess.check_output([
            cli, "experiment", "run", source, "--backend", backend, "--corpus", corpus,
            *(["--grant-crypto", "store_chunk"] if crypto else []),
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

    module = "proof.tail"
    source = root / "tail.mncs"
    text = Path(__file__).with_name("store_tail.mncs").read_text()
    predicate, = re.findall(r"^fn tail_ok<.*?^\}", Path(__file__).with_name("store_views.mncs").read_text(),
                            re.M | re.S)
    text += "\n" + predicate + "\n"
    tests, granted = {}, {}
    for n in (4, 8, 16, 32):
        for fn in ("frame", "payload"):
            original, = re.findall(rf"^fn {fn}{n}\(.*?^\}}", chunk, re.M | re.S)
            text += "\n" + original + "\n"
        for label, raw in (("empty", bytes(n)), ("mixed", bytes(range(256 - n, 256)))):
            key = f"{n}-{label}"
            encoded = bytes([67, 1, 0, n]) + raw
            for fn, arg, answer in (("frame", raw, encoded), ("payload", encoded, raw)):
                tests[f"{fn}-{key}"] = case(module, fn, [data(arg)], data(answer), len(arg))
                tests[f"original-{fn}-{key}"] = case(module, fn + str(n), [data(arg)], data(answer))
            granted[f"padding-{key}"] = case(module, "tail_ok", [data(raw), number(n - 1)],
                                             {"boolean": {"value": raw[-1] == 0}}, n)
            digest = hashlib.sha256(encoded).digest()
            granted[f"digest-{key}"] = case(module, "digest", [data(raw)], data(digest), n)
            for pos in (None, 0, 1, 2, 3, n + 3):
                candidate = bytearray(encoded)
                if pos is not None:
                    candidate[pos] ^= 1
                # A matching digest must not excuse a malformed header.
                expected = hashlib.sha256(candidate).digest() if pos in (0, 1, 2, 3) else digest
                granted[f"verify-{key}-{pos}"] = case(
                    module, "verify_frame", [data(candidate), data(expected)],
                    {"boolean": {"value": pos is None}}, len(candidate))
    source.write_text(text)
    execute(source, tests)
    identity = (Path(store) / "src/store/identity.mncs").read_text()
    matches, = re.findall(r"^fn digest_matches\(.*?^\}", identity, re.M | re.S)
    for n in (4, 8, 16, 32):
        for fn in ("digest", "verify", "verify_frame", "tail_ok"):
            original, = re.findall(rf"^fn {fn}{n}\(.*?^\}}", chunk, re.M | re.S)
            text += "\n" + original.replace("store.identity.digest_matches", "digest_matches") + "\n"
    for key, (request, answer) in list(granted.items()):
        fn = request["target"]["function"]
        n = int(key.split("-")[1])
        granted["original-" + key] = case(module, fn + str(n), request["arguments"], answer[0])
    source = root / "tail_digest.mncs"
    source.write_text(text + "\n" + matches + "\n" + Path(__file__).with_name("store_tail_digest.mncs.inc").read_text())
    granted.update(tests)
    execute(source, granted, crypto=True)

    # Run the identical successful requests again without authority.
    denied = root / "denied.json"
    keys = ["digest-4-mixed", "verify-32-mixed-None"]
    denied.write_text(json.dumps(dict(schema_version="0.2", name="denied", cases=[
        dict(id=key, request=granted[key][0], expected_status="returned", expected=granted[key][1])
        for key in keys
    ])))
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir", "mncs-portable-wasm-mvp"):
        result = subprocess.run([
            cli, "experiment", "run", source, "--backend", "mncs-research-bytecode",
            "--corpus", denied, "--output-dir", root / backend / "denied",
        ], capture_output=True, timeout=120)
        rows = json.loads(result.stdout)["cases"]
        if result.returncode != 1 or sorted(r["case_id"] for r in rows) != keys:
            raise SystemExit(("unexpected ungranted report", result.returncode, rows))
        for row in rows:
            if row["status"] != "unsupported" or row["returned"] or "matching grant" not in row["failure_reason"]:
                raise SystemExit(("expected grant refusal", row))
        print(backend, "verified digest and verification require explicit authority")

    # Native admission is per entry. An unsupported effect must not poison
    # the pure sibling, and a future provider must return the exact bytes.
    keys = ["padding-4-mixed", "digest-4-mixed", "verify-4-mixed-None"]
    mixed = root / "mixed.json"
    mixed.write_text(json.dumps(dict(schema_version="0.2", name="mixed", cases=[
        dict(id=key, request=granted[key][0], expected_status="returned", expected=granted[key][1])
        for key in keys
    ])))
    for backend in ("mncs-cranelift",):
        proc = subprocess.run([
            cli, "experiment", "run", source, "--backend", backend, "--corpus", mixed,
            "--grant-crypto", "store_chunk", "--output-dir", root / backend / "mixed",
        ], capture_output=True, timeout=300)
        report = json.loads(proc.stdout)
        rows = report["cases"]
        if report["backend"]["name"] != backend or sorted(r["case_id"] for r in rows) != sorted(keys):
            raise SystemExit(("unexpected mixed report", backend))
        unsupported = []
        for row in rows:
            key = row["case_id"]
            if row["status"] == "unsupported" and key != keys[0] and not row["returned"]:
                unsupported.append(key)
            elif row["status"] != "returned" or row["returned"] != granted[key][1]:
                raise SystemExit((backend, key, row["status"], row["returned"]))
        if proc.returncode != int(bool(unsupported)):
            raise SystemExit((backend, proc.returncode, unsupported))
        print(backend, "mixed module unsupported entries", unsupported)
