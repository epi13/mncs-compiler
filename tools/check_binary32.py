"""Check typed native SSA, including negative controls, before backend admission."""
import argparse
import json
import operator
import struct
from pathlib import Path
import subprocess
import tempfile

import gen9


def items(node):
    while node["$v"] == 1:
        yield node["$p"]["head"]
        node = node["$p"]["tail"]
    assert node["$v"] == 0


def scalar(ty, width):
    return ty["valid"] and ty["kind"] == 10 and ty["bits"] == width and ty["signed"]


def probe(compiler):
    if not __debug__:
        raise RuntimeError("typed checks require Python assertions")
    binary = compiler.read_bytes()
    rows = {}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        exe = root / "compiler"
        exe.write_bytes(binary)
        exe.chmod(0o500)

        def compile_case(key, params, result, expr):
            source = (f"mncs 0.19; module proof.width; fn test({params}) "
                      f"-> (result: {result}) {{ return {expr}; }}")
            request, _ = gen9.project_snapshot([("test.mncs", source.encode())],
                                                "mncs:0.2:function:proof.width::test")
            (root / "request").write_bytes(request)
            output = root / key
            subprocess.run([exe, root / "request", output], check=True, timeout=60)
            data = output.read_bytes()
            value = json.loads(data, object_hook=gen9.decode)["value"]
            rows[key] = dict(source=source, ok=value["ok"], phase=value["error_detail"]["phase"],
                             code=value["error_code"], wire_sha256=gen9.digest(data))
            return value

        for width in (32, 64):
            ty = f"f{width}"
            for opcode, operators in [(27, "+ - * /"), (28, "== != < <= > >=")]:
                for code, op in enumerate(operators.split(), 1):
                    key = f"{ty}-{opcode}-{code}"
                    v = compile_case(key, f"a: {ty}, b: {ty}", ty if opcode == 27 else "bool", f"a {op} b")
                    if not v["ok"] or v["instruction_count"] != 1:
                        raise ValueError(rows[key])
                    fn, = items(v["functions"])
                    left, right = items(fn["inputs"])
                    entry = next(items(fn["blocks"]))
                    inst, = items(entry["instructions"])
                    assert (inst["opcode"], inst["op_code"]) == (opcode, code), (key, inst)
                    assert [x["value"] for x in items(inst["inputs"])] == [left["id"], right["id"]]
                    assert all(scalar(t, width) for t in (left["ty"], right["ty"], inst["from_ty"])), key
                    assert inst["ty"] == fn["result_type"], key
                    assert scalar(inst["ty"], width) if opcode == 27 else inst["ty"]["kind"] == 1, key
                    rows[key].update(width=width, opcode=opcode, operator=code)
        for key, params, result, expr in [
            ("mixed", "a: f32, b: f64", "f32", "a + b"),
            ("reverse", "a: f64, b: f32", "f64", "a + b"),
            ("compare", "a: f32, b: f64", "bool", "a < b"),
            ("narrow", "a: f64", "f32", "a"),
            ("cast", "a: f64", "f32", "a as f32"),
            ("literal", "a: f32", "f32", "a + 0.1"),
            ("integer", "a: f32", "f32", "a + 1"),
            ("width", "a: f16", "f16", "a"),
        ]:
            value = compile_case(key, params, result, expr)
            if value["ok"] or not value["error_code"] or value["instruction_count"]:
                raise ValueError(rows[key])
    return dict(compiler_sha256=gen9.digest(binary), cases=rows)


def differential(compiler, vm):
    binary = compiler.read_bytes()
    entry = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]["entry_id"]
    rows = {}
    for width, fmt in [(32, ">f"), (64, ">d")]:
        def bits(value):
            return int.from_bytes(struct.pack(fmt, value), "big")

        ty = f"f{width}"
        for name, op, a, b in [
            ("add", "+", 16777216., 1.), ("sub", "-", 1., 2.),
            ("mul", "*", 1.5, 2.), ("div", "/", 3., 2.),
            ("eq", "==", -0., 0.), ("ne", "!=", -0., 0.),
            ("lt", "<", -2., 1.), ("le", "<=", -1., -2.),
            ("gt", ">", -1., -2.), ("ge", ">=", -2., 1.),
        ]:
            value = getattr(operator, name if name != "div" else "truediv")(a, b)
            boolean = isinstance(value, bool)
            result_type = "bool" if boolean else ty
            source = (f"mncs 0.19; module proof.width; fn {name}(a: {ty}, b: {ty}) "
                      f"-> (result: {result_type}) {{ return a {op} b; }}").encode()
            with tempfile.TemporaryDirectory() as folder:
                artifact, args = Path(folder) / f"{name}.json", Path(folder) / "args.json"
                target = f"proof.width::{name}"
                gen9._compile_snapshot([(f"{name}.mncs", source)], "mncs:0.2:function:" + target,
                                       binary, vm, artifact, entry, "sha256:" + gen9.digest(binary))
                inputs = [bits(a), bits(b)]
                args.write_text(json.dumps([dict(float=dict(type=dict(bits=width), bits=v)) for v in inputs]))
                run = subprocess.run([vm, "run", "--artifact", artifact, "--callable", target,
                                      "--args", args], capture_output=True, check=True, timeout=30)
                result = json.loads(run.stdout)
                if result["outcome"]["kind"] != "completed":
                    raise ValueError(result["outcome"])
                observed = result["record"]["returned"][0]["Boolean" if boolean else "FloatBits"]
                expected = value if boolean else bits(value)
                key = ty if name == "add" else f"{ty}-{name}"
                rows[key] = dict(inputs=inputs, observed=observed, expected=expected,
                                 agrees=type(observed) is type(expected) and observed == expected,
                                 artifact_sha256=gen9.digest(artifact.read_bytes()))
    return dict(vm_sha256=gen9.digest(vm.read_bytes()), cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--vm", type=Path)
    args = parser.parse_args()
    report = probe(args.compiler)
    if args.vm:
        report["runtime"] = differential(args.compiler, args.vm)
    print(json.dumps(report, indent=2))
    if args.vm and not all(row["agrees"] for row in report["runtime"]["cases"].values()):
        raise SystemExit("VM floating-point mismatch")
