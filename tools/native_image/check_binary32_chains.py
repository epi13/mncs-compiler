"""Exercise transitive order proofs with late bounds and signed-zero ties."""
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check_binary32 import GUARD, request, rounded


def cases():
    for name, conditions in (
        ("late", ["a >= -4.0", "a <= b", "b <= 4.0"]),
        ("early", ["b <= 4.0", "a >= -4.0", "a <= b"]),
        ("reverse", ["a >= -4.0", "b >= a", "b <= 4.0"]),
        ("false-edge", ["a < -4.0", "b < a", "b > 4.0"]),
    ):
        if name == "false-edge":
            body = "".join(f"if {c} {{ return a; }} " for c in conditions) + "return a * a;"
        else:
            body = "".join(f"if {c} {{ " for c in conditions) + "return a * a; " + "} return a; " * 3
        yield name, body, lambda a, b: a*a if -4 <= a <= b <= 4 else a, 2
    yield "unbounded", "if a <= b { if b <= 4.0 { return a * a; } return a; } return a;", \
        lambda a, b: a*a if a <= b <= 4 else a, 3
    yield "positive", "if a >= b { if b >= 4.0 { return b / a; } return a; } return a;", \
        lambda a, b: b/a if a >= b >= 4 else a, 2
    yield "negative", "if a <= b { if b <= -4.0 { return b / a; } return a; } return a;", \
        lambda a, b: b/a if a <= b <= -4 else a, 2
    yield "fork", "if a <= b { if b >= 4.0 { return b / a; } return a; } return a;", \
        lambda a, b: b/a if a <= b and b >= 4 else a, 3
    for first, last in product(("<", "<=", "=="), repeat=2):
        def evaluate(a, b, c, left=first, right=last):
            def compare(x, op, y):
                return {"<": x < y, "<=": x <= y, "==": x == y}[op]
            if compare(a, left, b) and compare(b, right, c):
                d = rounded(a-c)
                return d/d
            return a
        body = (f"if a {first} b {{ if b {last} c {{ let d: f32 = a - c; "
                "return d / d; } return a; } return a;")
        guards = 4 if "<" in (first, last) or first == last == "==" else 5
        yield f"diff-{first}-{last}", body, evaluate, guards


def check(compiler, root, baseline):
    rows = {}
    values = (0, 1, 0x407fffff, 0x40800000, 0x40800001, 0x7f7fffff, 0x7fc00001)
    for name, body, evaluate, guards in cases():
        triple = name.startswith("diff-")
        params = "a: f32, b: f32" + (", c: f32" if triple else "")
        source = f"fn test({params}) -> (result: f32) {{ {body} }}"
        path = root / "request"
        path.write_bytes(request(source))
        code = subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)
        if not code.startswith(b"\x7fELF") or (not baseline and code.count(GUARD) != guards):
            raise ValueError((name, len(code), code.count(GUARD), guards))
        exe = root / "leaf"
        exe.write_bytes(code)
        exe.chmod(0o700)
        digest = sha256()
        traps = 0
        count = 3 if triple else 2
        grid = (0, 1, 0x7f7fffff, 0x7f800000) if triple else values
        words = [x | sign for x in grid for sign in (0, 0x80000000)]
        for inputs in product(words, repeat=count):
            data = struct.pack("<" + "I"*count, *inputs)
            expected = (2, b"")
            if all((w & 0x7fffffff) < 0x7f800000 for w in inputs):
                try:
                    expected = (0, struct.pack("<f", evaluate(*struct.unpack("<" + "f"*count, data))))
                except (ZeroDivisionError, OverflowError):
                    pass
            result = subprocess.run([exe], input=data, timeout=3, capture_output=True)
            if (result.returncode, result.stdout) != expected:
                raise ValueError((name, inputs, expected, result.returncode, result.stdout))
            traps += result.returncode == 2
            digest.update(data + bytes([result.returncode]) + result.stdout)
        rows[name] = dict(runs=len(words)**count, traps=traps, guards=code.count(GUARD),
                          expected_guards=guards, results=digest.hexdigest())
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(check(Path(sys.argv[1]).resolve(), Path(directory),
                               sys.argv[2:] == ["--baseline"])))
