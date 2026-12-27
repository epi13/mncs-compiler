"""Linux x86-64 opt-in execution check for the MNCS direct leaf emitter."""
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def emit(work, function, *values):
    inputs = work / "args"
    args = [{"boolean": {"value": v}} if isinstance(v, bool) else
            {"integer": {"type": {"bits": 64, "signed": False}, "value": v}}
            for v in values]
    inputs.write_text(json.dumps(args))
    result = subprocess.check_output([
        "mncs-gen10", "call", ROOT / "src/compiler/elf64_leaf.mncs",
        "--library", ROOT / "src", "--module", "mncs.compiler.elf64_leaf.v1",
        "--function", function, "--args", inputs, "--step-budget", "10000000"])
    seq = json.loads(result)["call"]["returned"][0]["sequence"]["values"]
    return bytes(b["byte"]["value"] for b in seq)


def main():
    mask = (1 << 64) - 1
    inputs = [0, 1, 2, 7, 31, 32, 63, 64, 65, 127, 128, 255, 256, 1 << 63, mask-1, mask]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for op, name in [(9, "shl"), (10, "shr")]:
            obj = work / (name + ".o")
            obj.write_bytes(emit(work, "object", 3, op, 2, 64, False))
            lib = work / (name + ".so")
            subprocess.run(["ld", "-shared", "-o", lib, obj], check=True)
            fn = getattr(ctypes.CDLL(str(lib)), "mncs_u64_" + name)
            fn.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
            fn.restype = ctypes.c_uint64
            for a in inputs:
                for b in inputs:
                    expected = (a << (b % 64)) & mask if op == 9 else a >> (b % 64)
                    if fn(a, b) != expected:
                        raise ValueError((name, a, b))
            for a, b in [(259, 65), (mask, 64), (1 << 63, 63)]:
                exe = work / f"{name}-{b}"
                exe.write_bytes(emit(work, "executable", op, a, b))
                exe.chmod(0o500)
                if subprocess.run([exe], timeout=3).returncode != fn(a, b) & 255:
                    raise ValueError(("exit", name, a, b))
            print(name, "256 full-width cases and 3 static executables passed")


if __name__ == "__main__":
    main()
