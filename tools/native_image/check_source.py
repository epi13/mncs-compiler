"""Construct a static filter in one native-language call without the files compiler."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from check import HERE, ROOT, IMAGES, fixture, qualify, seq


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("stdlib", type=Path)
    parser.add_argument("name", choices=IMAGES)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        name = args.name
        stem = fixture(name)
        source = ROOT / "tests/fixtures" / (stem+".mncs")
        target = f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}"
        modules = root / "lib/mncs/compiler"
        modules.mkdir(parents=True)
        shutil.copyfile(HERE / "successor/mncs/compiler/native_image.mncs", modules / "native_image.mncs")
        values = [source.name.encode(), source.read_bytes(), target.encode(), bytes.fromhex(IMAGES[name])]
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
