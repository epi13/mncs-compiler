"""Compare path-sensitive binary32 proofs with the pre-refinement constructor."""
import argparse
from hashlib import sha256
import itertools
import json
import math
import operator
from pathlib import Path
import struct
import subprocess
import tempfile

from check_binary32 import GUARD, inputs, request, rounded


def comparisons():
    # A branch can exclude zero iff it cannot be selected at zero.
    # For x / b, membership of 0.5 rules out a lower bound of one.
    for symbol, name in zip(("==", "!=", "<", "<=", ">", ">="), ("eq", "ne", "lt", "le", "gt", "ge")):
        for unit, reverse, take in itertools.product((False, True), repeat=3):
            def selected(b, op=getattr(operator, name), ref=float(unit), rev=reverse, arm=take):
                return (op(ref, b) if rev else op(b, ref)) == arm

            def evaluate(a, b, branch=selected, use_unit=unit):
                if use_unit:
                    # The unit producer runs before the condition, even on the bypass.
                    rounded(a / a)
                if branch(b):
                    return a / b if use_unit else b / b
                return b

            ref = "a / a" if unit else "a - a"
            predicate = f"t {symbol} b" if reverse else f"b {symbol} t"
            expr = "a / b" if unit else "b / b"
            yes, no = (expr, "b") if take else ("b", expr)
            body = f"let t: f32 = {ref}; if {predicate} {{ return {yes}; }} return {no};"
            key = f"{name}-{int(unit)}-{int(reverse)}-{int(take)}"
            keep = selected(0.5 if unit else 0.)
            yield key, body, evaluate, 2 + int(unit) + int(keep)


def extra():
    yield ("underflow", "if b > a - a { if b <= a / a { let p: f32 = b * b; return p / p; } } return a;",
           lambda a, b: rounded(b * b) / rounded(b * b) if b > 0 and b <= a / a else a, 4)
    yield ("negative_bound", "if b >= a / a { let n: f32 = (a - a) - b; return n / n; } return a;",
           lambda a, b: (-b) / (-b) if b >= a / a else a, 3)
    yield ("negative_zero", "if b >= a - a { let n: f32 = (a - a) - b; return n / n; } return a;",
           lambda a, b: (-b) / (-b) if b >= 0 else a, 3)
    yield ("sibling", "if b != a - a { return b / b; } return a / b;",
           lambda a, b: b / b if b != 0 else a / b, 3)
    yield ("local_bool", "let c: bool = b != a - a; let y: f32 = b + a; if c { return b / b; } return y;",
           lambda a, b: (rounded(b + a), b / b if b != 0 else rounded(b + a))[1], 3)
    yield ("stale_bool", "let c: bool = b != a - a; if a > b { return a; } if c { return b / b; } return b;",
           lambda a, b: a if a > b else (b / b if b != 0 else b), 3)
    yield ("reversed", "if a - a <= b { if a / a >= b { return b * a; } } return a;",
           lambda a, b: b * a if 0 <= b and a / a >= b else a, 3)
    yield ("sum", "if b >= a - a { if b <= a / a { return b + b; } } return a;",
           lambda a, b: b + b if b >= 0 and b <= a / a else a, 3)
    yield ("tiny", "if b != a - a { return a / b; } return a;",
           lambda a, b: a / b if b != 0 else a, 3)
    yield ("zero_over_nonzero", "if b == a - a { return a; } return (a - a) / b;",
           lambda a, b: a if b == 0 else (a - a) / b, 2)
    yield ("both", "if b == a - a { return b / b; } return b / b;",
           lambda a, b: b / b, 3)
    yield ("unrelated", "if b != a - a { return a / a; } return b;",
           lambda a, b: a / a if b != 0 else b, 3)
    yield ("one_sided", "if b <= a / a { return a * b; } return b;",
           lambda a, b: a * b if b <= a / a else b, 4)
    yield ("bounded", "if b >= a - a { if b <= a / a { return a * b; } } return b;",
           lambda a, b: a * b if b >= 0 and b <= a / a else b, 3)
    yield ("negated", "if b >= a / a { return a / ((a - a) - b); } return b;",
           lambda a, b: a / (-b) if b >= a / a else b, 3)
    yield ("equal", "if b == a { return b * a; } return a;",
           lambda a, b: b * a if b == a else a, 3)


def run(compiler, root, baseline):
    rows = {}
    for key, body, fn, guards in itertools.chain(comparisons(), extra()):
        source = "fn test(a: f32, b: f32) -> (result: f32) { " + body + " }"
        path = root / "request"
        path.write_bytes(request(source))
        code = subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)
        if not code.startswith(b"\x7fELF"):
            raise ValueError(("no executable", key, source))
        count = code[176:].count(GUARD)
        if not baseline and count != guards:
            raise ValueError(("unexpected guard count", key, guards, count))
        binary = root / key
        binary.write_bytes(code)
        binary.chmod(0o500)
        results = sha256()
        traps = 0
        for index, data in enumerate(inputs(), 1):
            a, b = struct.unpack("<ff", data)
            expected = (2, b"")
            if math.isfinite(a) and math.isfinite(b):
                try:
                    expected = (0, struct.pack("<f", fn(a, b)))
                except (OverflowError, ZeroDivisionError):
                    pass
            actual = subprocess.run([binary], input=data, capture_output=True, timeout=3)
            if (actual.returncode, actual.stdout) != expected:
                raise ValueError((key, data.hex(), expected, actual.returncode, actual.stdout))
            traps += actual.returncode == 2
            results.update(data + bytes([actual.returncode]) + actual.stdout)
        rows[key] = dict(guards=count, runs=index, traps=traps, results=results.hexdigest())
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("--baseline", action="store_true", help="measure the historical guard counts")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(run(args.compiler.resolve(), Path(folder), args.baseline), indent=2))
