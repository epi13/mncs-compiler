"""Replay branch-local binary32 magnitude proofs on executable leaves."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check_binary32 import GUARD, request


def cases():
    for name, first, second in (
        ("closed", "a <= 4.0", "a >= -4.0"),
        ("reverse", "a >= -4.0", "a <= 4.0"),
        ("swapped", "lo <= a", "hi >= a"),
    ):
        prefix = "let lo: f32 = -4.0; let hi: f32 = 4.0; " if name == "swapped" else ""
        yield name, prefix + f"if {first} {{ if {second} {{ return a * a; }} return a; }} return a;", \
            lambda a, b: a*a if -4 <= a <= 4 else a, 2
    yield "early", "if a <= -4.0 { return a; } if a >= 4.0 { return a; } return a * a;", \
        lambda a, b: a*a if -4 < a < 4 else a, 2
    yield "one-sided", "if a <= 4.0 { return a * a; } return a;", \
        lambda a, b: a*a if a <= 4 else a, 3
    yield "opposite", "if a >= -4.0 { return a * a; } return a;", \
        lambda a, b: a*a if a >= -4 else a, 3
    yield "siblings", "if a == 4.0 { return a * a; } return a * a;", lambda a, b: a*a, 3
    yield "unequal", "if a != -4.0 { return a * a; } return a * a;", lambda a, b: a*a, 3
    yield "positive", "if a >= 4.0 { return b / a; } return a;", \
        lambda a, b: b/a if a >= 4 else a, 2
    yield "negative", "if a <= -4.0 { return b / a; } return a;", \
        lambda a, b: b/a if a <= -4 else a, 2
    yield "weak", "if a >= 0.5 { return b / a; } return a;", \
        lambda a, b: b/a if a >= 0.5 else a, 3
    yield "zero", "if a <= 4.0 { return b / a; } return a;", \
        lambda a, b: b/a if a <= 4 else a, 3


def check(compiler, root, baseline):
    rows = {}
    values = (0, 1, 0x3f000000, 0x407fffff, 0x40800000, 0x40800001,
              0x7f7fffff, 0x7f800000, 0x7fc00001)
    words = [x | sign for x in values for sign in (0, 0x80000000)]
    for name, body, evaluate, guards in cases():
        source = "fn test(a: f32, b: f32) -> (result: f32) { " + body + " }"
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
        for x in words:
            for y in words:
                data = struct.pack("<II", x, y)
                expected = (2, b"")
                if max(x & 0x7fffffff, y & 0x7fffffff) < 0x7f800000:
                    try:
                        expected = (0, struct.pack("<f", evaluate(*struct.unpack("<ff", data))))
                    except (ZeroDivisionError, OverflowError):
                        pass
                result = subprocess.run([exe], input=data, timeout=3, capture_output=True)
                if (result.returncode, result.stdout) != expected:
                    raise ValueError((name, x, y, expected, result.returncode, result.stdout))
                traps += result.returncode == 2
                digest.update(data + bytes([result.returncode]) + result.stdout)
        rows[name] = dict(runs=len(words)**2, traps=traps, guards=code.count(GUARD),
                          expected_guards=guards, results=digest.hexdigest())
    return dict(compiler_sha256=sha256(compiler.read_bytes()).hexdigest(), cases=rows)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(check(Path(sys.argv[1]).resolve(), Path(directory),
                               sys.argv[2:] == ["--baseline"])))
