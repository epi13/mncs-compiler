"""Recheck Store P1-011 and WEB-P-005 with both literal orders and range failures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args, code=0):
    result = subprocess.run([sys.argv[1], *args], capture_output=True, timeout=90)
    if result.returncode != code:
        raise SystemExit((args, result.returncode, result.stdout[:300], result.stderr[:200]))
    return json.loads(result.stdout)


def execute(module, name, x=None):
    arguments = [] if x is None else [{"integer": {"type": {"bits": 64, "signed": False}, "value": x}}]
    request.write_text(json.dumps(dict(schema_version="0.1", target=dict(module=module, function=name),
                                       arguments=arguments, step_budget=100)))
    result = run("execute", path, request)
    assert result["status"] == "returned", result
    return result["returned"][0]


def reject(expr, literal, ty):
    text = f"mncs 0.19;\nmodule proof.limits;\nfn bad(x: {ty}) -> (result: {ty}) {{ return {expr}; }}"
    path.write_bytes(text.encode())
    errors = run("canonicalize", path, code=2)
    assert any(r["code"] == "MNE118" and str(literal) in r["message"] and ty in r["message"]
               and text[r["span"]["start"]:r["span"]["end"]] == str(literal) for r in errors), errors


with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "input.mncs"
    request = Path(directory) / "request.json"
    store = Path(__file__).with_name("wrapping_literals.mncs").read_text()
    mask = 2**64 - 1
    for profile in ("0.10", "0.13", "0.18", "0.19"):
        path.write_text(store.replace("0.10", profile))
        for x in (0, 5, mask):
            for name, value in dict(literal_left=4+x, literal_right=x+4, left_mul=4*x,
                                    right_mul=x*4, left_sub=4-x, right_sub=x-4, framed=28+x*32).items():
                assert execute("probe.wrap", name, x)["integer"]["value"] == value & mask
        assert execute("probe.wrap", "plain_add", 5)["integer"]["value"] == 9
    print("88 Store arithmetic returns across four profiles")
    if len(sys.argv) > 2:
        path.write_bytes(Path(sys.argv[2]).read_bytes())
        for side in ("left", "right"):
            for size, offset in (("small", 1), ("big", 1000)):
                for x in (0, 5, mask):
                    value = execute("repro.literal_left_coercion", side + "_" + size, x)
                    assert value["integer"]["value"] == (x + offset) & mask
        print("12 Web arithmetic returns from the original reproducer")
    for ty, lo, hi in [("u8", 0, 255), ("i8", -128, 127), ("u64", 0, mask),
                       ("i64", -2**63, 2**63-1), ("byte", 0, 255)]:
        for n in (lo, hi):
            path.write_text(f"mncs 0.19;\nmodule proof.limits;\nfn value() -> (result: {ty}) {{ return {n}; }}")
            result = execute("proof.limits", "value")
            assert result["byte" if ty == "byte" else "integer"]["value"] == n
        if ty in ("u8", "i8", "byte"):
            # Semantic JSON skips source elaboration. Mutate only the payload.
            program = json.loads(run("canonicalize", path)["json"])
            constant = program["functions"][0]["body"]["blocks"][0]["operations"][0]["kind"]["constant"]
            assert constant["value"] == hi
            manifest = path.with_suffix(".json")
            for invalid in (lo - 1, hi + 1):
                constant["value"] = invalid
                manifest.write_text(json.dumps(program))
                errors = run("canonicalize", manifest, code=1)["errors"]
                assert any(r["code"] == "MNB013" and r["path"].endswith(".constant.value") for r in errors)
        for n in (lo - 1, hi + 1):
            reject(str(n), n, ty)
    for op in ("+%", "-%", "*%"):
        for expr in (f"{mask+1} {op} x", f"x {op} {mask+1}"):
            reject(expr, mask+1, "u64")
    print("10 endpoints, 10 adjacent rejections and 6 oversized wrapping operands and 6 invalid manifests")
