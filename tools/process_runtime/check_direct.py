"""Compiled standard process capture through the process grant alone."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from check import build, seq, capture_pin

compiler, vm, library = [Path(x).resolve() for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    producer = root / "producer"
    build(producer, "producer.c")
    source = (vm / "tests/live/direct.mncs").read_text()
    fixture = root / "direct.mncs"
    for case, expected in (("echo", [0, 1, 255]), ("three", [0, 1, 1002]), ("budget", [6, 1]), ("denied", [3, 1])):
        target = Path("/usr/bin/cat") if case == "echo" else producer
        module = "echo" if case == "echo" else "direct"
        allow = case != "denied"
        text = source
        pin = "a2e266d0d9be68c2b5a850152f767fc55bd2e2b300e6a1a2b4c3dc87c7b0b547"
        if case == "echo":
            text = (vm / "tests/live/echo.mncs").read_text()
            pin = "e2f29379bcbb527f28832bd5ebcc1249b00ef9f12e57e3549a0ec1f9ab25c383"
        if case == "budget":
            text = text.replace("stderr_limit: 1025", "stderr_limit: 4096")
            pin = "6c33945c7fce3176cbbfd82ce38a9661639597cabdb553b751fb01145e661a6b"
        fixture.write_text(text)
        image = root / (case + ".image")
        subprocess.run([compiler, f"mncs:0.2:function:mncs.vm.live.{module}::collect", image,
                        library / "std/process.mncs", fixture], check=True)
        raw = image.read_bytes()
        tagged = capture_pin(raw, pin)
        work = root / case
        work.mkdir(mode=0o700)
        args = root / "args"
        args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(target)),
                                    seq(bytes(work)), {"boolean": {"value": allow}}]))
        cmd = ["mncs-gen10", "call", vm / "tests/live/bound.mncs", "--library",
               vm / "src", "--library", library, "--module", "mncs.vm.live.bound",
               "--function", "automatic" if tagged else "direct", "--args", args, "--step-budget", "100000000",
               "--grant-process", f"process_capability={target}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=180)
        if reply.returncode:
            raise ValueError((reply.stdout[:2400],reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = call.get("effects", [])
        print(case, values, len(events), flush=True)
        assert not list(work.iterdir())
        assert values == expected
        if expected[0] == 0:
            assert len(events) == 1 and events[0]["target"] == str(target)
        else:
            assert not events
