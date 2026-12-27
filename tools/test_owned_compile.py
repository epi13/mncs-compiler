"""Opt-in Fedora qualification with an explicit compiler grant and private root."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = "mncs:0.2:function:mncs.vm.live.children::pair"
PIN = "f2b86df55b23d74bc681b7e43da81c03a9f9aecabf839950f60d5f59498163e6"


def sequence(value):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in str(value).encode()]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "library", "children"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    compiler, library, children = (p.resolve(strict=True) for p in
                                   (args.compiler, args.library, args.children))
    process = library / "std/process.mncs"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        expected = work / "reference"
        pin = subprocess.check_output([compiler, TARGET, expected, process, children], env={})
        if pin.strip().decode() != PIN or expected.stat().st_size <= 1024:
            raise ValueError("unqualified reference")
        root = work / "run"
        root.mkdir(mode=0o700)
        inputs = work / "args"
        inputs.write_text(json.dumps(list(map(sequence, (compiler, root, TARGET, process, children)))))
        command = ["mncs-gen10", "call", ROOT / "tests/fixtures/gen10_owned_compile.mncs",
                   "--library", library, "--module", "mncs.compiler.live.owned",
                   "--function", "compile", "--args", inputs,
                   "--grant-process", f"process_capability={compiler}",
                   "--grant-fs", f"fs_root={root}", "--step-budget", "10000000"]
        call = json.loads(subprocess.check_output(command, timeout=45))["call"]
        image = bytes(x["byte"]["value"] for x in call["returned"][0]["sequence"]["values"])
        if image != expected.read_bytes() or image != (root / "image").read_bytes():
            raise ValueError("capture mismatch")
        trace = [e["provenance"] for e in call["effects"]]
        if not ("status=Running" in trace[1] and "path:go " in trace[2]
                and "status=Exited:cleanup=Some(true)" in trace[3]):
            raise ValueError("missing readiness or cleanup")
        replay = json.loads(subprocess.check_output(command, timeout=45))["call"]
        if len(replay["effects"]) != 1 or replay["returned"] != [sequence(chr(1))]:
            raise ValueError("reused workspace accepted")
        print(json.dumps(dict(pin=PIN, size=len(image), steps=call["steps"], trace=trace,
                              refused_reuse=True)))


if __name__ == "__main__":
    main()
