"""Compare rounded binary32 chains against an independent stepwise oracle."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check_binary32 import GUARD, request


def check(compiler, root):
    rows = {}
    words = (0, 0x80000000, 1, 0x80000001, 0x007fffff, 0x00800000,
             0x3f800000, 0xbf800000, 0x7f7ffffe, 0x7f7fffff, 0xff7fffff,
             0x7f800000, 0xff800000, 0x7fc00001)
    for name, steps, guards in (
        ("small-add", [("+", 2.0**102)], 1),
        ("tie-add", [("+", 2.0**103)], 2),
        ("small-sub", [("-", 2.0**102)], 1),
        ("tie-sub", [("-", 2.0**103)], 2),
        ("scale-add", [("*", -0.25), ("+", 2.0**126)], 1),
        ("scale-div", [("*", 0.125), ("/", -0.25)], 1),
        ("scale-overflow", [("*", 0.125), ("/", 0.0625)], 2),
        ("floor", [("/", 6.0), ("*", 1.5)], 1),
        ("round-up", [("*", 0.375), ("*", 4.0)], 2),
        ("underflow", [("*", 2.0**-126), ("*", 2.0**-126), ("*", 2.0**127)], 1),
        ("zero", [("*", 0.125), ("/", -0.0)], 2),
        ("subnormal", [("*", 0.125), ("/", 2.0**-149)], 2),
    ):
        body = ""
        last = "a"
        for i, (op, value) in enumerate(steps):
            token = repr(value).replace("e+", "e")
            body += f"let v{i}: f32 = {last} {op} {token}; "
            last = f"v{i}"
        source = f"fn test(a: f32) -> (result: f32) {{ {body}return {last}; }}"
        path = root / "request"
        path.write_bytes(request(source))
        code = subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)
        if not code.startswith(b"\x7fELF"):
            raise ValueError((name, source))
        exe = root / "leaf"
        exe.write_bytes(code)
        exe.chmod(0o700)
        digest = sha256()
        traps = 0
        for word in words:
            data = struct.pack("<I", word)
            expected = (2, b"")
            if (word & 0x7fffffff) < 0x7f800000:
                x = struct.unpack("<f", data)[0]
                try:
                    for op, y in steps:
                        value = {"+": lambda: x+y, "-": lambda: x-y,
                                 "*": lambda: x*y, "/": lambda: x/y}[op]()
                        out = struct.pack("<f", value)
                        x = struct.unpack("<f", out)[0]
                    expected = (0, out)
                except (ZeroDivisionError, OverflowError):
                    pass
            result = subprocess.run([exe], input=data, timeout=3, capture_output=True)
            if (result.returncode, result.stdout) != expected:
                raise ValueError((name, word, expected, result.returncode, result.stdout))
            traps += result.returncode == 2
            digest.update(data + bytes([result.returncode]) + result.stdout)
        rows[name] = dict(runs=len(words), traps=traps, guards=code.count(GUARD),
                          expected_guards=guards, results=digest.hexdigest())
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        report = check(Path(sys.argv[1]).resolve(), Path(directory))
        if sys.argv[2:] != ["--baseline"]:
            for name, row in report["cases"].items():
                if row["guards"] != row["expected_guards"]:
                    raise ValueError((name, row))
        print(json.dumps(report))
