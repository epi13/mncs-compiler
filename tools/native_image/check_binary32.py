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


def check(compiler, root):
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
    for key, expression, fn in cases:
        boolean = key in ("eq", "ne", "lt", "le", "gt", "ge")
        result = "bool" if boolean else "f32"
        source = f"fn test(a: f32, b: f32) -> (result: {result}) {{ return {expression}; }}"
        code = compile_source(source)
        if not code.startswith(b"\x7fELF") or compile_source(source) != code:
            raise ValueError((key, "missing or unstable executable", len(code)))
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
        rows[key] = dict(source=source, elf=sha256(code).hexdigest(), runs=count, traps=traps)
    for source in [
        "fn test(a: f64, b: f64) -> (result: f64) { return a + b; }",
        "fn test(a: f32, b: f64) -> (result: f32) { return a + b; }",
        "fn test(a: f64) -> (result: f32) { return a as f32; }",
        "fn test(a: f32) -> (result: f32) { return a + 0.1; }",
        "fn test(a: f32, b: f32) -> (result: f32) { if a < b { return a; } return b; }",
    ]:
        if compile_source(source):
            raise ValueError(("unsupported source emitted", source))
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows, refused=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    with tempfile.TemporaryDirectory() as folder:
        print(json.dumps(check(parser.parse_args().compiler.resolve(), Path(folder)), indent=2))
