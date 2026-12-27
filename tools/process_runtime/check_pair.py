"""Qualify a real two-child MNCS owner on the Fedora user bus."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from check import build, seq

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("vm", type=Path)
parser.add_argument("library", type=Path)
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    exe = root / "rendezvous"
    build(exe, "rendezvous.c")
    for cancel in (False, True):
        work = root / str(cancel)
        work.mkdir(mode=0o700)
        inputs = root / "args"
        inputs.write_text(json.dumps([seq(bytes(exe)), seq(bytes(work)), {"boolean":{"value":cancel}}]))
        cmd = ["mncs-gen10", "call", args.vm / "tests/live/rendezvous.mncs",
               "--library", args.vm / "src", "--library", args.library,
               "--module", "mncs.vm.live.rendezvous", "--function", "run", "--args", inputs,
               "--grant-process", f"process_capability={exe}", "--step-budget", "10000000"]
        reply = subprocess.run(cmd, capture_output=True, timeout=45)
        if reply.returncode:
            raise ValueError((reply.stdout[-800:], reply.stderr[-300:]))
        call = json.loads(reply.stdout)["call"]
        fields = dict(call["returned"][0]["record"]["fields"])
        events = [e["provenance"] for e in call["effects"]]
        print(events, flush=True)
        assert fields["admitted"]["integer"]["value"] == 2
        assert fields["cleaned"]["boolean"]["value"]
        assert sum("process_reap" in e for e in events) == 2
        if cancel:
            assert sum("process_cancel" in e for e in events) == 2
        else:
            assert fields["complete"]["boolean"]["value"]
            for child, tag in (("first", b"A"), ("second", b"B")):
                obs = dict(fields[child]["record"]["fields"])
                assert obs["stdout"] == seq(tag) and obs["stderr"] == seq(tag.lower())
                assert obs["success"]["boolean"]["value"]
