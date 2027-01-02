"""Compile MNCS sources and compare the resulting Linux AMD64 filters bitwise."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import math
import operator
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RAW_SOURCE_APP = ROOT / "tools/raw_source/app.json"
SOURCE = ROOT / "tests/fixtures/native_binary64.mncs"
TARGET = "mncs:0.2:function:mncs.compiler.live.native_binary64::"


def resolve_stdlib_library():
    sibling = ROOT.parent / "mncs-stdlib" / "library"
    if sibling.is_dir():
        return sibling
    stdlib_root = os.environ.get("MNCS_STDLIB_ROOT")
    if stdlib_root:
        candidate = Path(stdlib_root) / "library"
        if candidate.is_dir():
            return candidate
    for entry in os.environ.get("MNCS_LIBRARY_PATH", "").split(os.pathsep):
        if entry and Path(entry).is_dir():
            return Path(entry)
    return sibling


def eager(a):
    value = 1 / a
    return value if not math.isfinite(value) or a >= 1 else 1.


def computed(a, b):
    value = a * b
    return value < 1 if math.isfinite(value) else math.nan


def checked_inverse(x):
    # The intermediate result traps before an inverse could hide overflow.
    return 1. / x if math.isfinite(x) else math.nan


# Number of exponent tests, including all input checks.
CASES = {
    "unit_scale": (lambda a, b: (a / a) * b, 2, 3),
    "unit_divisor": (lambda a, b: b / (a / a), 2, 3),
    "large_product": (lambda a: checked_inverse(a * a) if a >= 1 else a, 1, 2),
    "large_quotient": (lambda a, b: b / (2. / (a / a)), 2, 3),
    "unit_product": (lambda a, b: b / ((a / a) * 1.), 2, 3),
    "unrelated_ratio": (lambda a, b: checked_inverse(a / b), 2, 4),
    "lazy": (lambda a: 1. / a if a >= 1 else 1., 1, 1),
    "fallthrough": (lambda a: 1. if 1 > a else 1. / a, 1, 1),
    "unguarded_join": (lambda a: 1. / a, 1, 2),
    "guarded_join": (lambda a, b: b if a < 1 else b / a, 2, 2),
    "branch_foreign": (lambda a, b: 1. / b if a >= 1 else a, 2, 3),
    "lazy_overflow": (lambda a: a if a > 1 else a * 2, 1, 2),
    "branch_bool": (lambda a, b: a < b if a == 0 else a >= b, 2, 2),
    "nested": (lambda a, b: b / a if a >= 1 and b > a else b, 2, 2),
    "equal": (operator.eq, 2, 2), "unequal": (operator.ne, 2, 2),
    "less": (operator.lt, 2, 2), "at_most": (operator.le, 2, 2),
    "greater": (operator.gt, 2, 2), "at_least": (operator.ge, 2, 2),
    "minimum": (lambda a, b: a if a < b else b, 2, 2),
    "guarded": (lambda a: 1 / (a if a >= 1 else 1), 1, 1),
    "reversed": (lambda a: 1 / (1 if 1 > a else a), 1, 1),
    "eager": (eager, 1, 2),
    "foreign": (lambda a, b: 1 / (b if a >= 1 else 1), 2, 3),
    "tiny": (lambda a: 1 / (a if a > 0 else 1), 1, 2),
    "invert": (operator.neg, 1, 1),
    "computed": (computed, 2, 3),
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
        expected = (0, struct.pack("<Q" if type(value) is bool else "<d", value)) if math.isfinite(value) else (2, b"")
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


def check_diamond(root, emit, rows):
    """Join block 1 follows blocks 2 and 3 in execution order, not ID order."""
    def block(*words):
        return struct.pack("<12H", *words, *([0] * (12-len(words))))

    def op(code, dst, x=0, y=0, pred=0, bits=0):
        ty = 17 if code == 28 else 3082
        return struct.pack("<12HQ", code, dst, x, y, 0, pred, 0, 0, 0, 0, 0, ty, bits)

    def lower(body):
        pin = sha256(body).digest()
        return pin, emit(b"MNCSFP01"+pin+body, pin)

    header = struct.pack("<6H7H", 1, 5, 3, 8, 1, 0, 0, 1, 64, 0, 5, 0, 0)
    blocks = (block(0, 1, 0, 2, 2, 2, 2, 3, 0, 2, 2, 2)
              + block(8, 2, 2, 1, 0, 266)
              + block(4, 2, 2, 0, 1, 0, 1, 0, 4, 2)
              + block(6, 2, 2, 0, 1, 0, 1, 0, 6, 2)
              + block(0, 0, 3, 0, 3))
    code = (op(26, 1, bits=0x3ff0000000000000) + op(28, 2, 0, 1, 6)
            + op(27, 10, 9, 8, 4))
    for safe in (True, False):
        # The false edge passes either one or the original unbounded divisor.
        args = struct.pack("<8HQQQ", 0, 1, 0, 1, 4, 5, 7 if safe else 6, 7, 0, 43, 0)
        body = header + blocks + code + args
        pin, elf = lower(body)
        guards = elf.count(bytes.fromhex("4889c248d1e248c1ea3581faff070000"))
        if guards != (1 if safe else 2):
            raise ValueError("lost or unsound merge fact")
        name = "diamond_safe" if safe else "diamond_unknown"
        exe = root / name
        exe.write_bytes(elf)
        exe.chmod(0o500)
        runs, traps = check(exe, lambda a: 1. / (1. if safe and a < 1 else a), 1)
        rows[name] = dict(pin=pin.hex(), elf=sha256(elf).hexdigest(),
                          guards=guards, runs=runs, traps=traps)

    # The true transfer swaps slots 0 and 1 in place. A sequential copy
    # would lose the original divisor before reading the second input.
    swapped = bytearray(body)
    struct.pack_into("<H", swapped, len(header)+2*24, 0)
    struct.pack_into("<8H", swapped, len(header)+len(blocks)+len(code), 1, 0, 0, 1, 1, 0, 7, 7)
    pin, elf = lower(swapped)
    if not elf:
        raise ValueError("parallel copy rejected")
    exe = root / "swapped"
    exe.write_bytes(elf)
    exe.chmod(0o500)
    runs, traps = check(exe, lambda a: 1. / a if a >= 1. else 1., 1)
    rows["swapped"] = dict(pin=pin.hex(), elf=sha256(elf).hexdigest(),
                           guards=elf.count(bytes.fromhex("4889c248d1e248c1ea3581faff070000")),
                           runs=runs, traps=traps)

    # Reseal a cycle, missing input, wrong arity, wrong condition type,
    # conflicting incoming types, duplicate instruction and failure edge.
    start = len(header)
    args_at = start + len(blocks) + len(code)
    for pos, value in [(start+2*24+12, 2), (args_at, 63), (start+18, 1),
                       (start+10, 0), (args_at+4, 2), (start+24+4, 0),
                       (start+12, 4)]:
        bad = bytearray(body)
        struct.pack_into("<H", bad, pos, value)
        if lower(bad)[1]:
            raise ValueError(("invalid branch accepted", pos, value))


def run(root, compiler, emitter, direct):
    compiler_pin = None if direct else sha256(compiler.read_bytes()).hexdigest()
    stdlib_library = None if direct else resolve_stdlib_library()
    mncs_cli = None if direct else (shutil.which("mncs-gen10") or "mncs-gen10")

    def compile_case(name, source=SOURCE):
        if direct:
            path = root / (name + ".image")
            command = [compiler, TARGET+name, path, source]
            result = subprocess.run(command, capture_output=True, timeout=120,
                                    env={"PATH": ""})
            if source == SOURCE and name not in CASES:
                if result.returncode != 1 or path.exists():
                    raise ValueError((name, result))
                return None
            result.check_returncode()
            return path.read_bytes()
        with tempfile.TemporaryDirectory(dir=root) as stage_dir:
            stage = Path(stage_dir)
            (stage / "00").write_bytes(source.read_bytes())
            path = stage / "image"
            command = [
                mncs_cli, "run-app", str(RAW_SOURCE_APP),
                "--library", str(ROOT / "src"),
                "--library", str(stdlib_library),
                "--step-budget", "128000000",
                "--grant-fs", "fs_root=.",
                "--grant-process", f"process_capability={compiler}",
                "--grant-process", "link_file=/usr/bin/ln",
                "--grant-sha256", f"producer={compiler}",
                "--",
                str(compiler), compiler_pin, "fp", TARGET + name, source.name,
            ]
            result = subprocess.run(command, cwd=stage, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=120)
            if source == SOURCE and name not in CASES:
                if result.returncode != 1 or path.exists() or b"image refused" not in result.stderr:
                    raise ValueError((name, result))
                return None
            result.check_returncode()
            return path.read_bytes()

    def emit(image, pin):
        req = root / "request"
        req.write_bytes(struct.pack("<Q", len(image))+image+struct.pack("<Q", 32)+pin)
        return subprocess.check_output([emitter, req], timeout=30, env={"PATH": ""})

    rows = {}
    check_diamond(root, emit, rows)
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
        if name in ("equal", "minimum"):
            # Rewrite the result contract, comparison type, operand or predicate
            # without leaving a digest mismatch to mask a type-check failure.
            changes = [(len(image)-16, 43 if name == "equal" else 44),
                       (136, 3082), (124, 7), (118, 2)]
            if name == "minimum":
                changes.extend([(150, 0), (152, 2), (154, 2)])
            for offset, word in changes:
                bad = bytearray(image)
                struct.pack_into("<H", bad, offset, word)
                bad[8:40] = sha256(bad[40:]).digest()
                if emit(bad, bad[8:40]):
                    raise ValueError((name, offset, "invalid comparison admitted"))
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
    # Compile all predicate, operand-order and selected-arm combinations.
    # The other arm is 1.0, so the selected divisor is at least one iff
    # the variable arm proves that lower bound, including equality.
    predicates = [("==", operator.eq), ("!=", operator.ne), ("<", operator.lt),
                  ("<=", operator.le), (">", operator.gt), (">=", operator.ge)]
    source = root / "matrix.mncs"
    for i, (symbol, predicate) in enumerate(predicates):
        for reverse in (False, True):
            for yes in (False, True):
                name = f"guard_{i}_{int(reverse)}_{int(yes)}"
                left, right = ("1.0", "a") if reverse else ("a", "1.0")
                arms = "a, 1.0" if yes else "1.0, a"
                source.write_text(
                    "mncs 0.19; module mncs.compiler.live.native_binary64;\n"
                    f"fn {name}(a: f64) -> (result: f64) {{ "
                    f"return 1.0 / select({left} {symbol} {right}, {arms}); }}\n")
                image = compile_case(name, source)
                # Mirror every unit literal and reseal the payload to test
                # upper bounds at -1, including the equality predicates.
                original = image
                for negative in (False, True):
                    key = name + ("_negative" if negative else "")
                    bound = -1. if negative else 1.
                    image = bytearray(original)
                    for pos in range(114, len(image)-24, 32):
                        if image[pos] == 26:
                            if struct.unpack_from("<d", image, pos+24)[0] != 1.:
                                raise ValueError("expected unit literal")
                            struct.pack_into("<d", image, pos+24, bound)
                    image[8:40] = sha256(image[40:]).digest()
                    pin = sha256(image[40:]).digest()
                    code = emit(image, pin)
                    lower = ((i == 0) == yes if i < 2 else (predicate(2., 1.) != reverse) == (yes != negative))
                    guards = code.count(bytes.fromhex("4889c248d1e248c1ea3581faff070000"))
                    if guards != 2 - int(lower):
                        raise ValueError((name, guards, lower))
                    exe = root / key
                    exe.write_bytes(code)
                    exe.chmod(0o500)

                    def oracle(a):
                        condition = predicate(bound, a) if reverse else predicate(a, bound)
                        return bound / (a if condition == yes else bound)

                    runs, traps = check(exe, oracle, 1)
                    rows[key] = dict(pin=pin.hex(), elf=sha256(code).hexdigest(),
                                      guards=guards, runs=runs, traps=traps)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("emitter", type=Path)
    parser.add_argument("--direct", action="store_true", help="use the linked files reader")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp), args.compiler.resolve(), args.emitter.resolve(), args.direct), indent=2))
