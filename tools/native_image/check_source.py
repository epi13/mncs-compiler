"""Construct a static filter in one native-language call without the files compiler."""
import argparse
import hashlib
import json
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
    for a in words:
        for b in words:
            value = (a+b)*37-a if name == "mix" else ((a-b)**2+b+19)*(a-b)
            out = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
            if out != struct.pack("<Q", value & mask):
                raise ValueError((a, b, out))
    print(name, len(code), digest, len(words)**2, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("stdlib", type=Path)
    parser.add_argument("name", choices=PINS)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        modules = root / "lib/mncs/compiler"
        modules.mkdir(parents=True)
        shutil.copyfile(HERE / "emit.mncs", modules / "native_image.mncs")
        name = args.name
        source = ROOT / "tests/fixtures/native_chain.mncs"
        target = "mncs:0.2:function:mncs.compiler.live.native_chain::" + name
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
