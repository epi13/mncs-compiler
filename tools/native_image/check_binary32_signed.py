"""Differential guard and bit checks for signed binary32 path facts."""
import argparse
from hashlib import sha256
from itertools import product
import json
import math
import operator
from pathlib import Path
import struct
import subprocess
import tempfile

from check_binary32 import GUARD, inputs, request, rounded


def cases():
    # Both sides of -1 and both branch polarities. A path containing zero
    # cannot use its divisor without checking the result.
    for sym, name in zip(("==", "!=", "<", "<=", ">", ">="), ("eq", "ne", "lt", "le", "gt", "ge")):
        for swap, take in product((False, True), repeat=2):
            def selected(b, rev=swap, arm=take, op=getattr(operator, name)):
                return (op(-1., b) if rev else op(b, -1.)) == arm

            def evaluate(a, b, choose=selected):
                rounded(a / a)
                return a / b if choose(b) else b

            cond = f"n {sym} b" if swap else f"b {sym} n"
            yes, no = ("a / b", "b") if take else ("b", "a / b")
            source = f"let n: f32 = (a - a) - (a / a); if {cond} {{ return {yes}; }} return {no};"
            yield f"{name}-{int(swap)}-{int(take)}", source, evaluate, 3 + int(selected(0.))

    for left, right, subtract in product((False, True), repeat=3):
        def evaluate(a, b, l=left, r=right, sub=subtract):
            if (a >= 0 if l else a <= 0) and (b >= 0 if r else b <= 0):
                return a - b if sub else a + b
            return a

        first, second = (">=" if left else "<="), (">=" if right else "<=")
        body = (f"let z: f32 = a - a; if a {first} z {{ if b {second} z {{ "
                f"return a {'-' if subtract else '+'} b; }} }} return a;")
        yield f"sign-{int(left)}-{int(right)}-{int(subtract)}", body, evaluate, 2 + int((left == right) != subtract)

    yield "bounded", "if b <= a - a { if b >= (a - a) - (a / a) { return a * b; } } return a;", \
        lambda a, b: a * b if b <= 0 and b >= -(a / a) else a, 3
    yield "reverse", "if b >= (a - a) - (a / a) { if b <= a - a { return b * a; } } return a;", \
        lambda a, b: b * a if b >= -(a / a) and b <= 0 else a, 3
    yield "positive_reverse", "if b <= a / a { if b >= a - a { return b * a; } } return a;", \
        lambda a, b: b * a if b <= a / a and b >= 0 else a, 3
    yield "symmetric", "let u: f32 = a / a; if b <= u { if b >= (a - a) - u { return b * a; } } return a;", \
        lambda a, b: b * a if b <= a / a and b >= -1 else a, 3
    yield "symmetric_reverse", "let u: f32 = a / a; if b >= (a - a) - u { if b <= u { return b * a; } } return a;", \
        lambda a, b: b * a if b >= -(a / a) and b <= 1 else a, 3
    yield "flip", "if b <= a / a { let n: f32 = (a - a) - b; if n <= a - a { return n * a; } } return a;", \
        lambda a, b: (0. - b) * a if b <= a / a and b >= 0 else a, 3
    yield "flip_open", "if b <= a / a { let n: f32 = (a - a) - b; return n * a; } return a;", \
        lambda a, b: (0. - b) * a if b <= a / a else a, 4
    yield "one_side", "if b >= (a - a) - (a / a) { return b * a; } return a;", \
        lambda a, b: b * a if b >= -(a / a) else a, 4
    yield "mirror", "if b <= (a - a) - (a / a) { return a / ((a - a) - b); } return b;", \
        lambda a, b: a / (-b) if b <= -(a / a) else b, 3
    yield "underflow", "if b < a - a { if b >= (a - a) - (a / a) { let x: f32 = b * b; return x / x; } } return a;", \
        lambda a, b: rounded(b * b) / rounded(b * b) if b < 0 and b >= -(a / a) else a, 4
    yield "cancel", "if a >= a - a { if b <= a - a { let x: f32 = a + b; return x / x; } } return a;", \
        lambda a, b: rounded(a + b) / rounded(a + b) if a >= 0 and b <= 0 else a, 3


def check(compiler, root, baseline, products=False, orders=False, differences=False, pairs=False):
    words = [0xbf800001, 0xbf7fffff, 0xbf000000, 0x80000001, 0xff7fffff, 0x7f7fffff]
    suite = cases
    if products:
        from product_cases import cases as suite
        # Squares straddling half the minimum subnormal and the overflow boundary.
        words += [0x19ffffff, 0x1a000000, 0x1a000001, 0x9a000000, 0x9a000001,
                  0x5f3504f2, 0x5f3504f3, 0x5f7fffff, 0x5f800000, 0xdf800000]
    if orders:
        from order_cases import cases as suite
        words += [0, 0x80000000, 1, 0x007fffff, 0x00800000, 0x3f800000,
                  0x3f800001, 0xbf800000, 0x80800000, 0x807fffff]
    if differences or pairs:
        from difference_cases import cases as suite
        words += [0, 0x80000000, 1, 2, 0x007fffff, 0x00800000, 0x00800001,
                  0x80000002, 0x807fffff, 0x80800000, 0x80800001, 0x7f7ffffe, 0xff7ffffe]
    if pairs:
        from pair_cases import cases as suite
    vectors = list(inputs()) + [struct.pack("<II", a, b) for a, b in product(words, repeat=2)]
    rows = {}
    for key, body, evaluate, expected_guards in suite():
        source = "fn test(a: f32, b: f32) -> (result: f32) { " + body + " }"
        path = root / "request"
        path.write_bytes(request(source))
        code = subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)
        guards = code[176:].count(GUARD)
        if not code.startswith(b"\x7fELF") or (not baseline and guards != expected_guards):
            raise ValueError((key, guards, expected_guards, source))
        exe = root / key
        exe.write_bytes(code)
        exe.chmod(0o500)
        results = sha256()
        traps = 0
        for data in vectors:
            a, b = struct.unpack("<ff", data)
            expected = (2, b"")
            if math.isfinite(a) and math.isfinite(b):
                try:
                    expected = (0, struct.pack("<f", evaluate(a, b)))
                except (OverflowError, ZeroDivisionError):
                    pass
            run = subprocess.run([exe], input=data, capture_output=True, timeout=3)
            if (run.returncode, run.stdout) != expected:
                raise ValueError((key, data.hex(), expected, run.returncode, run.stdout))
            traps += run.returncode == 2
            results.update(data + bytes([run.returncode]) + run.stdout)
        rows[key] = dict(guards=guards, runs=len(vectors), traps=traps, results=results.hexdigest())
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--baseline", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--products", action="store_true")
    mode.add_argument("--orders", action="store_true")
    mode.add_argument("--differences", action="store_true")
    mode.add_argument("--pairs", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(check(args.compiler.resolve(), Path(folder), args.baseline, args.products, args.orders, args.differences, args.pairs), indent=2))
