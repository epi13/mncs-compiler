"""Compile MNCS sources and compare the resulting Linux AMD64 filters bitwise."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import math
import operator
import random
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "tests/fixtures/native_binary64.mncs"
TARGET = "mncs:0.2:function:mncs.compiler.live.native_binary64::"
# Number of exponent tests, including all input checks.
CASES = {
    "add": (operator.add, 2, 3), "sub": (operator.sub, 2, 3),
    "mul": (operator.mul, 2, 3), "div": (operator.truediv, 2, 3),
    "half": (lambda a: a * 0.5, 1, 1), "scale": (lambda a: a / 2, 1, 1),
    "cancel": (lambda a: a - a, 1, 1), "chain": (lambda a, b: (a + b) * 0.5, 2, 3),
    "ratio": (lambda a: a / a, 1, 2), "reciprocal": (lambda a: 1 / a, 1, 2),
    "constant": (lambda: 0.75, 0, 0),
}


def sample(arity):
    if not arity:
        yield ()
        return
    rng = random.Random(141)
    values = [0., -0., 5e-324, -5e-324, sys.float_info.min, -sys.float_info.min,
              0.5, -1., 1., math.nextafter(1., 2.), 2., sys.float_info.max,
              -sys.float_info.max, math.inf, -math.inf, math.nan]
    for a in values:
        if arity == 1:
            yield (a,)
        else:
            for b in values:
                yield a, b
    for _ in range(64):
        yield struct.unpack("<" + "d"*arity, rng.randbytes(8*arity))


def check(exe, fn, arity):
    traps = runs = 0
    for args in sample(arity):
        try:
            value = fn(*args) if all(map(math.isfinite, args)) else math.nan
        except ZeroDivisionError:
            value = math.nan
        expected = (0, struct.pack("<d", value)) if math.isfinite(value) else (2, b"")
        result = subprocess.run([exe], input=struct.pack("<" + "d"*arity, *args),
                                capture_output=True, timeout=3, env={"PATH": ""})
        if (result.returncode, result.stdout) != expected:
            raise ValueError((exe.name, args, expected, result))
        runs += 1
        traps += expected[0] == 2
    if arity:
        short = subprocess.run([exe], input=bytes(8*arity-1), capture_output=True, timeout=3)
        if (short.returncode, short.stdout) != (1, b""):
            raise ValueError("short input accepted")
    return runs, traps


def run(root, compiler, emitter, direct):
    def compile_case(name):
        path = root / (name + ".image")
        command = [compiler, TARGET+name, path, SOURCE]
        if not direct:
            command[:0] = [ROOT / "tools/compile_sources.sh", "--binary64"]
        result = subprocess.run(command, capture_output=True, timeout=120,
                                env={"PATH": ""} if direct else None)
        if name not in CASES:
            if result.returncode != 1 or path.exists() or (not direct and b"image refused" not in result.stderr):
                raise ValueError((name, result))
            return None
        result.check_returncode()
        return path.read_bytes()

    def emit(image, pin):
        req = root / "request"
        req.write_bytes(struct.pack("<Q", len(image))+image+struct.pack("<Q", 32)+pin)
        return subprocess.check_output([emitter, req], timeout=30, env={"PATH": ""})

    rows = {}
    for name, (fn, arity, checks) in CASES.items():
        image = compile_case(name)
        pin = sha256(image[40:]).digest()
        if image[:8] != b"MNCSFP01" or pin != image[8:40]:
            raise ValueError("invalid binary64 image")
        code = emit(image, pin)
        if not code or code.count(bytes.fromhex("4889c248d1e248c1ea3581faff070000")) != checks:
            raise ValueError((name, "incorrect finite guards", len(code)))
        exe = root / name
        exe.write_bytes(code)
        exe.chmod(0o500)
        runs, traps = check(exe, fn, arity)
        rows[name] = dict(pin=pin.hex(), elf=sha256(code).hexdigest(), guards=checks,
                          runs=runs, traps=traps)
        if emit(image, bytes(32)) or emit(b"MNCSVM01"+image[8:], pin):
            raise ValueError("wrong pin or profile admitted")
        if name in ("add", "constant"):
            # Reseal well-sized corruptions to exercise semantic admission.
            changes = [(114, 26), (116, 0), (118, 63), (124, 5), (136, 1027)] if name == "add" else [
                (144, 0x7ff0), (144, 0x7ff8)]
            for offset, word in changes:
                bad = bytearray(image)
                struct.pack_into("<H", bad, offset, word)
                bad[8:40] = sha256(bad[40:]).digest()
                if emit(bad, bad[8:40]):
                    raise ValueError((name, offset, "invalid image admitted"))
    for name in ("wrong", "mixed", "trig"):
        compile_case(name)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("emitter", type=Path)
    parser.add_argument("--direct", action="store_true", help="use the linked files reader")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp), args.compiler.resolve(), args.emitter.resolve(), args.direct), indent=2))
