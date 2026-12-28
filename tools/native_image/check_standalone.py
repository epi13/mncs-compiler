"""Execute the standalone constructor and independently check each resulting ELF."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

from check import EXPECTED, IMAGES, ROOT, fixture, qualify

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("constructor", type=Path)
args = parser.parse_args()
constructor = args.constructor.resolve(strict=True)


def invoke(source, target, pin, output, expected):
    result = subprocess.run([constructor, source, target, pin, output], env={"PATH": ""},
                            cwd=output.parent, capture_output=True, timeout=90)
    if result.returncode != expected or result.stdout:
        raise ValueError((source, target, result.returncode, result.stderr[:512]))
    if expected and output.exists():
        raise ValueError("refusal published output")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name, pin in IMAGES.items():
        stem = fixture(name)
        source = ROOT / "tests/fixtures" / (stem + ".mncs")
        target = f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}"
        output = root / (name + ".elf")
        invoke(source, target, pin, output, 0)
        if output.stat().st_mode & 0o777 != 0o500:
            raise ValueError("unexpected ELF permissions")
        qualify(name, output.read_bytes(), root)
        result = subprocess.run([constructor, source, target, pin, output], env={"PATH": ""},
                                cwd=root, capture_output=True, timeout=5)
        if result.returncode != 2 or hashlib.sha256(output.read_bytes()).hexdigest() != EXPECTED[name]:
            raise ValueError("existing output was not preserved")
    failed = root / "failed"
    invoke(source, target, "0"*64, failed, 4)
    invoke(source, target, "G"*64, failed, 3)
    invoke(source, target + "_missing", pin, failed, 4)
    for data, status in ((b"", 2), (bytes(1025), 2), (b"bad source", 4)):
        invalid = root / "invalid.mncs"
        invalid.write_bytes(data)
        invoke(invalid, target, pin, failed, status)
    if list(root.glob("*.tmp.*")):
        raise ValueError("temporary output leaked")
    print("exclusive publication and malformed inputs PASS")
