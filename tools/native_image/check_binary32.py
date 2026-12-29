"""Replay Linux AMD64 binary32 filters at finite and nonfinite boundaries."""
from hashlib import sha256
import argparse
import itertools
import json
import math
import operator
from pathlib import Path
import random
import struct
import subprocess
import tempfile


def request(source, target="test"):
    def pack(blob):
        return struct.pack("<Q", len(blob)) + blob

    data = ("mncs 0.19; module proof.filters; " + source).encode()
    pages = [data[i:i+1024] for i in range(0, len(data), 1024)]
    return (struct.pack("<Q", 1) + pack(b"00_source.mncs")
            + struct.pack("<QQ", len(data), len(pages)) + b"".join(map(pack, pages))
            + pack(("mncs:0.2:function:proof.filters::" + target).encode()))


def rounded(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def inputs():
    words = [0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000, 0x3f000000,
             0x3f800000, 0x3f800001, 0xbf800000, 0x40000000, 0x4b800000, 0x7f7fffff,
             0xff7fffff, 0x7f800000, 0xff800000, 0x7fc00000, 0x7f800001]
    for a, b in itertools.product(words, repeat=2):
        yield struct.pack("<II", a, b)
    rng = random.Random(202)
    for _ in range(100):
        yield rng.randbytes(8)


GUARD = bytes.fromhex("89c281e20000807f81fa0000807f")


def matrix(compile_source, root):
    """Cross each live fact with every operator, checking every rounded step."""
    operands = [
        ("a", lambda a, b: a),
        ("(b - b)", lambda a, b: b - b),
        ("(b / b)", lambda a, b: b / b),
        ("((a - a) - (b / b))", lambda a, b: -(b / b)),
        ("((b / b) + (b / b))", lambda a, b: 2 * (b / b)),
    ]
    vectors = [(0x7f7fffff, 1), (0xff7fffff, 0x80000001), (1, 0x3f800000),
               (0x80000000, 0x40000000), (0, 0), (0x3f800000, 0x80000000),
               (0x00800000, 0x7f7fffff), (0x3eaaaaab, 0x3f800001)]
    digest = sha256()
    runs = traps = guards = 0
    for (lhs, left), (rhs, right) in itertools.product(operands, repeat=2):
        for op, fn in zip("+-*/", [operator.add, operator.sub, operator.mul, operator.truediv]):
            expr = f"{lhs} {op} {rhs}"
            source = f"fn test(a: f32, b: f32) -> (result: f32) {{ return {expr}; }}"
            code = compile_source(source)
            if not code.startswith(b"\x7fELF"):
                raise ValueError(("missing matrix executable", expr))
            guards += code[176:].count(GUARD)
            exe = root / f"matrix{runs}"
            exe.write_bytes(code)
            exe.chmod(0o500)
            for words in vectors:
                data = struct.pack("<II", *words)
                a, b = struct.unpack("<ff", data)
                try:
                    expected = (0, struct.pack("<f", fn(left(a, b), right(a, b))))
                except (ZeroDivisionError, OverflowError):
                    expected = (2, b"")
                result = subprocess.run([exe], input=data, capture_output=True, timeout=3)
                if (result.returncode, result.stdout) != expected:
                    raise ValueError((expr, words, expected, result.returncode, result.stdout))
                runs += 1
                traps += result.returncode == 2
                digest.update(expr.encode() + b"\0" + data + bytes([result.returncode]) + result.stdout)
    return dict(runs=runs, traps=traps, guards=guards, results_sha256=digest.hexdigest())


def branches(compile_source, root):
    # Seven arguments plus the branch and three blocks of parameters
    # occupy IDs 0..28. Three additions reach slot 31, four exceed it.
    params = ", ".join(f"x{i}: f32" for i in range(7))
    for n in (3, 4):
        expression = "x2" + " + x3" * n
        source = (f"fn test({params}) -> (result: f32) {{ "
                  f"if x0 < x1 {{ return x6; }} return {expression}; }}")
        code = compile_source(source)
        if n == 4:
            if code:
                raise ValueError("late branch overflow leaked a partial executable")
            continue
        path = root / "last_branch_slot"
        path.write_bytes(code)
        path.chmod(0o500)
        for first, expected in [(0., 7.), (2., 15.)]:
            data = struct.pack("<7f", first, 1., 3., 4., 5., 6., 7.)
            if subprocess.check_output([path], input=data, timeout=3) != struct.pack("<f", expected):
                raise ValueError("positional branch transfer at slot limit")
    cases = [
        ("minimum", "if a < b { return a; } return b;", lambda a, b: a if a < b else b),
        ("ordered_div", "if a < b { return a / b; } return a;", lambda a, b: a / b if a < b else a),
        ("guarded", "let z: f32 = a - a; if b == z { return a; } return a / b;",
         lambda a, b: a if b == 0 else a / b),
        ("nested", "if a < b { if a == a - a { return b; } return b / a; } return a * b;",
         lambda a, b: (b if a == 0 else b / a) if a < b else a * b),
        ("pass_unit", "let u: f32 = a / a; if a >= b { return b / u; } return u * b;",
         lambda a, b: b / (a / a) if a >= b else (a / a) * b),
        ("boolean", "if a == b { return a <= b; } return a > b;", lambda a, b: a >= b),
        ("pass_bool", "let c: bool = a != b; if a < b { return c; } return a == b;",
         lambda a, b: a != b if a < b else a == b),
        ("both_sides", "if a < b { if a == a - a { return b; } return a / b; } "
         "if b == b - b { return a; } return b / a;",
         lambda a, b: (b if a == 0 else a / b) if a < b else (a if b == 0 else b / a)),
        ("wide", "if a > b { return a + b + b + b + b + b + b + b + b; } return b;",
         lambda a, b: repeated(a, b) if a > b else b),
    ]

    def repeated(a, b):
        for _ in range(8):
            a = rounded(a + b)
        return a

    rows = {}
    for key, body, fn in cases:
        boolean = key in ("boolean", "pass_bool")
        result = "bool" if boolean else "f32"
        source = f"fn test(a: f32, b: f32) -> (result: {result}) {{ {body} }}"
        code = compile_source(source)
        if not code.startswith(b"\x7fELF") or code != compile_source(source):
            raise ValueError((key, "missing or unstable branch executable"))
        guards = code[176:].count(GUARD)
        if key == "pass_unit" and guards != 3:
            raise ValueError(("lost unit proof at branch", guards))
        if key == "wide":
            jump = code.index(b"\x0f\x84", 176)
            if struct.unpack_from("<i", code, jump + 2)[0] <= 255:
                raise ValueError("test did not exercise a multi-byte jump displacement")
        path = root / key
        path.write_bytes(code)
        path.chmod(0o500)
        traps = 0
        digest = sha256()
        for count, data in enumerate(inputs(), 1):
            a, b = struct.unpack("<ff", data)
            expected = (2, b"")
            if math.isfinite(a) and math.isfinite(b):
                try:
                    expected = (0, struct.pack("<I" if boolean else "<f", fn(a, b)))
                except (OverflowError, ZeroDivisionError):
                    pass
            run = subprocess.run([path], input=data, capture_output=True, timeout=3)
            if (run.returncode, run.stdout) != expected:
                raise ValueError((key, data.hex(), expected, run.returncode, run.stdout))
            traps += run.returncode == 2
            digest.update(data + bytes([run.returncode]) + run.stdout)
        rows[key] = dict(source=source, elf=sha256(code).hexdigest(), guards=guards,
                         runs=count, traps=traps, results_sha256=digest.hexdigest())
    return rows


def check(compiler, root, baseline=False, runtime=None, flow=True, prior_pairs=False):
    def compile_source(source, target="test"):
        path = root / "request"
        path.write_bytes(request(source, target))
        return subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)

    rows = {}
    # Exercise the last valid parameter and slot and the first invalid ones.
    for size in (1, 16, 17):
        params = ", ".join(f"x{i}: f32" for i in range(size))
        for adds in ([0] if size != 16 else [0, 16, 17]):
            expression = f"x{size-1}" + " + x0" * adds
            code = compile_source(f"fn test({params}) -> (result: f32) {{ return {expression}; }}")
            if size > 16 or size + adds > 32:
                if code:
                    raise ValueError(("limit exceeded", size, adds))
                continue
            exe = root / f"edge{size}_{adds}"
            exe.write_bytes(code)
            exe.chmod(0o500)
            data = b"".join(struct.pack("<f", i + 1) for i in range(size))
            if subprocess.check_output([exe], input=data, timeout=3) != struct.pack("<f", size + adds):
                raise ValueError(("edge result", size, adds))
    cases = [
        ("add", "a + b", operator.add), ("sub", "a - b", operator.sub),
        ("mul", "a * b", operator.mul), ("div", "a / b", operator.truediv),
        ("eq", "a == b", operator.eq), ("ne", "a != b", operator.ne),
        ("lt", "a < b", operator.lt), ("le", "a <= b", operator.le),
        ("gt", "a > b", operator.gt), ("ge", "a >= b", operator.ge),
        ("step", "(a + b) - a", lambda a, b: rounded(a + b) - a),
        ("ratio", "(a / b) * b", lambda a, b: rounded(a / b) * b),
        ("unused", "a", lambda a, b: a),
    ]
    # Each division by itself must retain a check unless +1 is known.
    cases.extend([
        ("cancel", "a - a", lambda a, b: a - a),
        ("zero_product", "(a - a) * b", lambda a, b: (a - a) * b),
        ("unit_scale", "(a / a) * b", lambda a, b: (a / a) * b),
        ("unit_divisor", "b / (a / a)", lambda a, b: b / (a / a)),
        ("unit_sum", "(a / a) + (b / b)", lambda a, b: a / a + b / b),
        ("zero_sum", "(a - a) + b", lambda a, b: (a - a) + b),
        ("unit_diff", "(a / a) - (b / b)", lambda a, b: a / a - b / b),
        ("negative", "((a - a) - (b / b)) - (b / b)", lambda a, b: -2 * (b / b)),
        ("zero_divisor", "(a - a) / (b - b)", lambda a, b: (a - a) / (b - b)),
        ("prior_overflow", "(a + b) * (a - a)", lambda a, b: rounded(a + b) * (a - a)),
        ("prior_division", "(a / b) - (a / b)", lambda a, b: rounded(a / b) - rounded(a / b)),
    ])
    checks = dict(cancel=2, zero_product=2, unit_scale=3, unit_divisor=3,
                  unit_sum=4, zero_sum=2, unit_diff=4, negative=4,
                  zero_divisor=3, prior_overflow=3, prior_division=5)
    if not prior_pairs:
        checks.update(negative=3, prior_division=4)
    # Repeated squaring builds exact powers 2^1 through 2^64. Their
    # product is 2^127. One more doubling must keep the overflow guard.
    prefix = "let one: f32 = a / a; let x0: f32 = one + one; "
    for i in range(6):
        prefix += f"let x{i+1}: f32 = x{i} * x{i}; "
    product = " * ".join(f"x{i}" for i in range(7))
    for exponent in (127, 128):
        name = f"power{exponent}"
        cases.append((name, product + (" * x0" if exponent == 128 else ""),
                      lambda a, b, n=exponent: (a / a) * (2.0 ** n)))
        checks[name] = 3 + int(exponent == 128)
    for key, expression, fn in cases:
        boolean = key in ("eq", "ne", "lt", "le", "gt", "ge")
        result = "bool" if boolean else "f32"
        setup = prefix if key.startswith("power") else ""
        source = f"fn test(a: f32, b: f32) -> (result: {result}) {{ {setup}return {expression}; }}"
        code = compile_source(source)
        if not code.startswith(b"\x7fELF") or compile_source(source) != code:
            raise ValueError((key, "missing or unstable executable", len(code)))
        guards = code[176:].count(GUARD)
        if baseline:
            checks[key] = 2 + sum((setup + expression).count(op) for op in "+-*/")
        if key in checks and guards != checks[key]:
            raise ValueError((key, "finite guard count", guards, checks[key]))
        exe = root / key
        exe.write_bytes(code)
        exe.chmod(0o500)
        traps = 0
        for count, data in enumerate(inputs(), 1):
            a, b = struct.unpack("<ff", data)
            expected = (2, b"")
            if math.isfinite(a) and math.isfinite(b):
                try:
                    value = fn(a, b)
                    expected = (0, struct.pack("<I" if boolean else "<f", value))
                except (OverflowError, ZeroDivisionError):
                    pass
            run = subprocess.run([exe], input=data, capture_output=True, env={"PATH": ""}, timeout=3)
            if (run.returncode, run.stdout) != expected:
                raise ValueError((key, data.hex(), expected, run.returncode, run.stdout))
            traps += expected[0] == 2
        short = subprocess.run([exe], input=bytes(7), capture_output=True, timeout=3)
        if (short.returncode, short.stdout) != (1, b""):
            raise ValueError("short read")
        rows[key] = dict(source=source, elf=sha256(code).hexdigest(), runs=count, traps=traps, guards=guards)
        if runtime and key in ("add", "sub", "mul", "div", "eq", "ne", "lt", "le", "gt", "ge"):
            case = runtime["cases"]["f32" if key == "add" else "f32-" + key]
            data = struct.pack("<II", *case["inputs"])
            actual = subprocess.check_output([exe], input=data, timeout=3)
            if actual != struct.pack("<I", case["expected"]):
                raise ValueError(("VM differential native disagreement", key, actual))
            rows[key]["differential_word"] = int.from_bytes(actual, "little")
    for source in [
        "fn test(a: f64, b: f64) -> (result: f64) { return a + b; }",
        "fn test(a: f32, b: f64) -> (result: f32) { return a + b; }",
        "fn test(a: f64) -> (result: f32) { return a as f32; }",
        "fn test(a: f32) -> (result: f32) { return a + 0.1; }",
        "fn test(a: f32, b: f32) -> (result: f32) { if a < b { return a; } return a + 1; }",
    ]:
        if compile_source(source):
            raise ValueError(("unsupported source emitted", source))
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows, refused=5,
                matrix=matrix(compile_source, root),
                branches=branches(compile_source, root) if flow else {})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--baseline", action="store_true",
                        help="require the original constructor's check after every arithmetic operation")
    parser.add_argument("--differential", type=Path, help="report from tools/check_binary32.py --vm")
    parser.add_argument("--straight-only", action="store_true",
                        help="replay a historical constructor without control flow")
    parser.add_argument("--prior-pairs", action="store_true",
                        help="expect the guard counts before successful operand-pair propagation")
    args = parser.parse_args()
    runtime = json.loads(args.differential.read_bytes())["runtime"] if args.differential else None
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(check(args.compiler.resolve(), Path(folder), args.baseline, runtime, not (args.baseline or args.straight_only), args.prior_pairs or args.straight_only), indent=2))
