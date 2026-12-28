"""Sealed lifecycle result layouts with two directly granted live writers."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check import build, process_rows, seq

compiler, vm, library, cli = [Path(x).resolve(strict=True) for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    target = root / "progress"
    build(target, "progress.c", "-DROUND_BYTES=1152")
    source = vm / "tests/live/paged_rounds.mncs"
    for case in ("live", "denied", "unknown", "budget", "cancel"):
        work = root / case
        work.mkdir(mode=0o700)
        guest = root / "guest.mncs"
        text = source.read_text()
        if case == "budget":
            text = text.replace("stdout_limit: 4608", "stdout_limit: 12288")
        if case == "cancel":
            text = text.split("    // Neither writer")[0] + """
    let _x: proc.ProcessPagedObservation = proc.cancel_pages(a.handle);
    let _y: proc.ProcessPagedObservation = proc.cancel_pages(b.handle);
    let second: proc.ProcessPagedObservation = proc.reap_pages(b.handle);
    let first: proc.ProcessPagedObservation = proc.reap_pages(a.handle);
    if !first.cleanup_complete || !second.cleanup_complete { return 2; }
    return 1;
}
"""
        guest.write_text(text)
        image = work / "guest.bin"
        subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.paged_rounds::collect", image,
                        library / "std/process.mncs", guest], check=True)
        raw = bytearray(image.read_bytes())
        image.unlink()
        starts = process_rows(raw, 33)
        assert starts and all(raw[i] == 0 for i in starts)
        if case not in ("budget", "cancel"):
            assert raw[8:40].hex() == "3c5105695aa8a801e7633bdb6cd5dd067f44e892f20eea2accae34dbc1029ad4"
        for op in (35 if case == "cancel" else 34, 36):
            slots = process_rows(raw, op)
            assert slots and all(raw[i] == 9 for i in slots)
        if case == "unknown":
            raw[starts[0]] = 9
            raw[8:40] = sha256(raw[40:]).digest()
        args = root / "args"
        args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(target)),
                                    seq(bytes(work)), {"boolean": {"value": case != "denied"}}]))
        cmd = [cli, "call", vm / "tests/live/paged.mncs", "--library", vm / "src",
               "--library", vm / "profiles/paged", "--library", library,
               "--module", "mncs.vm.live.paged", "--function", "progress", "--args", args,
               "--step-budget", "100000000", "--grant-process", f"process_capability={target}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=600)
        if reply.returncode:
            raise ValueError((reply.stdout[-1400:], reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = call.get("effects", [])
        trace = [e["provenance"] for e in events]
        print(case, raw[8:40].hex(), values, len(events), flush=True)
        assert all(e["target"] == str(target) for e in events)
        if case == "live":
            assert values == [0, 20, 4608]
            assert sum("process_observe:status=Running" in e for e in trace) == 8
            assert len(list(work.glob("reply-*"))) == 8
        elif case == "cancel":
            assert values == [0, 6, 1]
            assert sum("process_cancel:" in e for e in trace) == 2
        elif case == "denied":
            assert values == [3, 8] and not list(work.glob("reply-*"))
            assert sum("process_cancel:" in e for e in trace) == 2
        else:
            assert not events and not list(work.iterdir())
            assert values == ([6, 1] if case == "budget" else [7, 1])
            continue
        assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 2
