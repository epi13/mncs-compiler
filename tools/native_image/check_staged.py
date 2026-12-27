"""Qualify the bounded compiler subprocess and emitter, serially on Linux."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from check import HERE, ROOT, PINS, BRANCH, qualify, seq

parser = argparse.ArgumentParser(description=__doc__)
for key in ("files", "vm", "library"):
    parser.add_argument(key, type=Path)
args = parser.parse_args()
files = args.files.resolve(strict=True)
if hashlib.sha256(files.read_bytes()).hexdigest() != "ac04715cf6552f16c6cae7551c6358468c46cfd6b5b0cc8882b6d0cd1bd5c8fb":
    raise ValueError("unexpected files compiler")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    modules = root / "lib/mncs/compiler"
    (modules / "live").mkdir(parents=True)
    shutil.copyfile(HERE / "emit.mncs", modules / "native_image.mncs")
    shutil.copyfile(ROOT / "tests/fixtures/gen10_owned_compile.mncs", modules / "live/owned.mncs")
    pins = PINS | BRANCH
    for index, name in enumerate((*pins, "mix")):
        work = root / str(index)
        work.mkdir(mode=0o700)
        stem = "native_branch" if name in BRANCH else "native_chain"
        target = f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}"
        source = ROOT / "tests/fixtures" / (stem+".mncs")
        pin = bytes.fromhex(pins[name]) if index < len(pins) else bytes(32)
        values = [bytes(files), bytes(work), target.encode(), bytes(source), pin]
        inputs = root / "args"
        inputs.write_text(json.dumps(list(map(seq, values))))
        cmd = ["mncs-gen10", "call", HERE / "staged.mncs", "--library", root / "lib",
               "--library", ROOT / "src", "--library", args.vm / "src", "--library", args.library,
               "--module", "mncs.compiler.staged_source.v1", "--function", "construct",
               "--args", inputs, "--step-budget", "10000000", "--grant-fs", f"fs_root={work}",
               "--grant-process", f"process_capability={files}"]
        result = subprocess.run(cmd, capture_output=True, timeout=90)
        if result.returncode:
            raise ValueError((result.stdout[:900], result.stderr[:500]))
        call = json.loads(result.stdout)["call"]
        trace = [e["provenance"] for e in call["effects"]]
        if not any("status=Exited:cleanup=Some(true)" in e for e in trace):
            raise ValueError(trace[:5])
        raw = (work / "image").read_bytes()
        if hashlib.sha256(raw[40:]).hexdigest() != pins[name]:
            raise ValueError("unexpected intermediate image")
        code = bytes(b["byte"]["value"] for b in call["returned"][0]["sequence"]["values"])
        if not any(pin):
            if code:
                raise ValueError("foreign pin accepted")
            print("foreign pin refused")
        else:
            qualify(name, code, root)
