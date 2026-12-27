"""Construct a static filter in one native-language call without the files compiler."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from check import HERE, ROOT, PINS, BRANCH, EXPECTED, qualify, seq


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("stdlib", type=Path)
    parser.add_argument("name", choices=PINS | BRANCH)
    parser.add_argument("--application", action="store_true",
                        help="use the grant-free source application and exclusive output transport")
    parser.add_argument("--wrong-pin", action="store_true")
    args = parser.parse_args()
    if args.wrong_pin and (not args.application or args.name == "checked"):
        parser.error("--wrong-pin requires --application and an otherwise supported operation")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        name = args.name
        stem = "native_branch" if name in BRANCH else "native_chain"
        source = ROOT / "tests/fixtures" / (stem+".mncs")
        target = f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}"
        if args.application:
            output = root / "filter"
            pin = "0"*64 if args.wrong_pin else (PINS | BRANCH)[name]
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
        values = [source.name.encode(), source.read_bytes(), target.encode(), bytes.fromhex((PINS | BRANCH)[name])]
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
