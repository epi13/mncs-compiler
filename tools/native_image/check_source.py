"""Construct a static filter in one native-language call without the files compiler."""
import argparse
import hashlib
import json
import random
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from check import HERE, ROOT, PINS, seq

EXPECTED = {
    "mix": "db96be292bd0dab367bb9dcbc926a343dc895ea3e220a27b83674a76b0d56ddd",
    "reuse": "e86b0dd196e82fbd93b7c0fc817c1b5d15f0be991e319e2ce2572ef38091e3b8",
}


def qualify(name, code, folder):
    if name == "checked":
        if code:
            raise ValueError("checked arithmetic admitted")
        print("checked refused", flush=True)
        return
    digest = hashlib.sha256(code).hexdigest()
    if digest != EXPECTED[name]:
        raise ValueError((name, len(code), digest))
    exe = folder / name
    exe.write_bytes(code)
    exe.chmod(0o500)
    mask = (1 << 64) - 1
    words = [0, 1, 2, 19, 37, 255, 256, 65535, 2**32, 2**63-1, 2**63, mask]
    pairs = [(a, b) for a in words for b in words]
    rng = random.Random(20)
    pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(1024))
    for a, b in pairs:
        value = (a+b)*37-a if name == "mix" else ((a-b)**2+b+19)*(a-b)
        out = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
        if out != struct.pack("<Q", value & mask):
            raise ValueError((a, b, out))
    for n in range(16):
        short = subprocess.run([exe], input=bytes(n), capture_output=True, timeout=3)
        if short.returncode != 1 or short.stdout:
            raise ValueError(("short record admitted", n))
    print(name, len(code), digest, len(pairs), "16 short records refused", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("stdlib", type=Path)
    parser.add_argument("name", choices=PINS)
    parser.add_argument("--application", action="store_true",
                        help="use the grant-free source application and exclusive output transport")
    parser.add_argument("--wrong-pin", action="store_true")
    args = parser.parse_args()
    if args.wrong_pin and (not args.application or args.name == "checked"):
        parser.error("--wrong-pin requires --application and an otherwise supported operation")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        name = args.name
        source = ROOT / "tests/fixtures/native_chain.mncs"
        target = "mncs:0.2:function:mncs.compiler.live.native_chain::" + name
        if args.application:
            output = root / "filter"
            pin = "0"*64 if args.wrong_pin else PINS[name]
            command = [HERE / "construct.sh", args.vm, args.stdlib, source, target, pin, output]
            result = subprocess.run(command, capture_output=True, timeout=1200)
            if result.stdout:
                raise ValueError("transport emitted unexpected stdout")
            if args.wrong_pin or name == "checked":
                if result.returncode != 4 or result.stderr != b"E" or output.exists():
                    raise ValueError((result.returncode, result.stderr[:500]))
                print("foreign pin refused" if args.wrong_pin else "checked refused")
                return
            if result.returncode:
                raise ValueError((result.returncode, result.stderr[:500]))
            qualify(name, output.read_bytes(), root)
            again = subprocess.run(command, capture_output=True, timeout=5)
            if again.returncode != 2 or hashlib.sha256(output.read_bytes()).hexdigest() != EXPECTED[name]:
                raise ValueError("existing output was not preserved")
            return
        modules = root / "lib/mncs/compiler"
        modules.mkdir(parents=True)
        shutil.copyfile(HERE / "emit.mncs", modules / "native_image.mncs")
        values = [source.name.encode(), source.read_bytes(), target.encode(), bytes.fromhex(PINS[name])]
        inputs = root / "args"
        inputs.write_text(json.dumps(list(map(seq, values))))
        cmd = ["mncs-gen10", "call", HERE / "source.mncs", "--library", root / "lib",
               "--library", ROOT / "src", "--library", args.vm / "src", "--library", args.stdlib,
               "--module", "mncs.compiler.native_source.v1", "--function", "construct",
               "--args", inputs, "--step-budget", "100000000"]
        call = json.loads(subprocess.check_output(cmd, timeout=900))["call"]
        code = bytes(b["byte"]["value"] for b in call["returned"][0]["sequence"]["values"])
        qualify(name, code, root)


if __name__ == "__main__":
    main()
