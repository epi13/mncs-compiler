"""Exercise exact narrowing and guard retention on real Linux AMD64 leaves."""
import json
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check_binary32 import GUARD, request


def check(compiler, root):
    def build(body):
        path = root / "request"
        path.write_bytes(request("fn test(a: f32) -> (result: f32) { " + body + " }"))
        return subprocess.check_output([compiler, path], env={"PATH": ""}, timeout=30)

    cases = {}
    words = (0, 0x80000000, 1, 0x80000001, 0x00800000, 0x3f800000, 0xbf800000,
             0x7f7fffff, 0xff7fffff, 0x7f800000, 0xff800000, 0x7fc00001)
    for literal, expected in (("0.0", 0), ("-0.0", 0x80000000), ("1.0", 0x3f800000),
                              ("-1.0", 0xbf800000), ("0.5", 0x3f000000),
                              ("1.401298464324817e-45", 1),
                              ("1.1754943508222875e-38", 0x00800000),
                              ("3.4028234663852886e38", 0x7f7fffff)):
        cases["return " + literal + ";"] = (1, lambda x, w=expected: struct.pack("<I", w))
    for op, literal, guards, oracle in (
        ("*", "0.5", 1, lambda x: x * 0.5),
        ("*", "-1.0", 1, lambda x: -x),
        ("/", "2.0", 1, lambda x: x / 2.0),
        ("/", "0.5", 2, lambda x: x * 2.0),
        ("/", "-0.0", 2, lambda x: x / 0.0),
    ):
        cases[f"let c: f32 = {literal}; return a {op} c;"] = (
            guards, lambda x, f=oracle: struct.pack("<f", f(x)))

    rows = {}
    for body, (guards, evaluate) in cases.items():
        code = build(body)
        if not code.startswith(b"\x7fELF") or code.count(GUARD) != guards:
            raise ValueError((body, len(code), code.count(GUARD), guards))
        exe = root / "leaf"
        exe.write_bytes(code)
        exe.chmod(0o700)
        traps = 0
        digest = sha256()
        for word in words:
            data = struct.pack("<I", word)
            expected = (2, b"")
            if word & 0x7fffffff < 0x7f800000:
                try:
                    expected = (0, evaluate(struct.unpack("<f", data)[0]))
                except (ZeroDivisionError, OverflowError):
                    pass
            run = subprocess.run([exe], input=data, capture_output=True, timeout=3)
            if (run.returncode, run.stdout) != expected:
                raise ValueError((body, word, expected, run.returncode, run.stdout))
            traps += run.returncode == 2
            digest.update(data + bytes([run.returncode]) + run.stdout)
        rows[body] = dict(guards=guards, runs=len(words), traps=traps, results=digest.hexdigest())
    refused = ["0.1", "1.0000000000000002", "16777217.0", "1e-46", "3.5e38", "1e400", "1"]
    for token in refused:
        if build("return " + token + ";"):
            raise ValueError(token)
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows, refused=refused)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(check(Path(sys.argv[1]).resolve(), Path(directory))))
