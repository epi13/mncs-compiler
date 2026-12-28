"""Live byte challenges and direct provider budget boundaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from check import build, seq


def run(vm, library, root, work, raw, target, allow, entry):
    args = root / "args"
    args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(target)),
                                seq(bytes(work)), {"boolean": {"value": allow}}]))
    cmd = ["mncs-gen10", "call", vm / "tests/live/bound.mncs", "--library",
           vm / "src", "--library", library, "--module", "mncs.vm.live.bound",
           "--function", entry, "--args", args, "--step-budget", "100000000",
           "--grant-process", f"process_capability={target}"]
    reply = subprocess.run(cmd, capture_output=True, timeout=180)
    if reply.returncode:
        raise ValueError((reply.stdout[:2400],reply.stderr[:600]))
    call = json.loads(reply.stdout)["call"]
    values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
    events = call.get("effects", [])
    trace = [e["provenance"] for e in events]
    assert all(e["target"] == str(target) for e in events)
    return values, trace

compiler, vm, library = [Path(x).resolve() for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    target = root / "progress"
    build(target, "progress.c")
    # Abandon both handles after two successful release cycles.
    source = (vm / "tests/live/rounds.mncs").read_text()
    body, marker, _ = source.partition("    let second:")
    assert marker and "i up_to 4" in body
    early = root / "stop.mncs"
    early.write_text(body.replace("i up_to 4", "i up_to 2") + "    return previous;\n}\n")
    image = root / "stop.bin"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.rounds::collect", image,
                    library / "std/process.mncs", early], check=True)
    raw = image.read_bytes()
    assert raw[8:40].hex() == "9708241b7f5ade833af820953f56905ef7b6d17e89ff45d435556a043a1727a9"
    work = root / "abandoned"
    work.mkdir(mode=0o700)
    values, trace = run(vm, library, root, work, raw, target, True, "progress")
    print("abandoned", values, trace, flush=True)
    assert values == [7, 14]
    assert sum("process_observe:status=Running" in e for e in trace) == 4
    assert sum("process_cancel:" in e for e in trace) == 2
    assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 2
    assert sorted(p.name for p in work.glob("reply-*")) == ["reply-a0", "reply-a1", "reply-b0", "reply-b1"]

    image = root / "rounds.bin"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.rounds::collect", image,
                    library / "std/process.mncs", vm / "tests/live/rounds.mncs"], check=True)
    raw = image.read_bytes()
    assert raw[8:40].hex() == "9e6d5bdb6d721c6a73ddc8593254085ee29ebe527ca95dc41ba98e53412d6190"
    work = root / "rounds"
    work.mkdir(mode=0o700)
    values, trace = run(vm, library, root, work, raw, target, True, "progress")
    print("rounds", values, trace, flush=True)
    assert values == [0, 20, 1024]
    assert sum("process_observe:status=Running" in e for e in trace) == 8
    assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 2
    for side in "ab":
        for i in range(4):
            assert (work / f"reply-{side}{i}").stat().st_size == 1

    image = root / "progress.bin"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.progress::collect", image,
                    library / "std/process.mncs", vm / "tests/live/progress.mncs"], check=True)
    raw = image.read_bytes()
    assert raw[8:40].hex() == "90fa5d6c16ff44b269f6ad092cfad8cbef5324df2362b6da718599dfafa8f06c"
    for allow in (True, False):
        work = root / str(allow)
        work.mkdir(mode=0o700)
        values, trace = run(vm, library, root, work, raw, target, allow, "progress")
        print(allow, values, trace, flush=True)
        assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 2
        if allow:
            assert values == [0, 8, 16706]
            assert sum("process_observe:status=Running" in e for e in trace) == 2
        else:
            assert values == [3, 8]
            assert sum("process_cancel:" in e for e in trace) == 2
        assert (work / "reply-a").exists() == allow
        assert (work / "reply-b").exists() == allow

    producer = root / "producer"
    build(producer, "producer.c")
    source = (vm / "tests/live/limit.mncs").read_text()
    for n, pin in ((4194304, "b334fd176c680ffb4436b226015e5396bcb2a77717987e375fea0e3cb2233eb4"),
                   (4194305, "fdd8a8161e3e5a68f315a90f32c0eadc5409b87e3c9ae2860848bb3bbfee7595")):
        fixture = root / "limit.mncs"
        fixture.write_text(source.replace("stdout_limit: 4194304", f"stdout_limit: {n}"))
        image = root / f"limit-{n}.bin"
        subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.limit::collect", image,
                        library / "std/process.mncs", fixture], check=True)
        raw = image.read_bytes()
        assert raw[8:40].hex() == pin
        work = root / str(n)
        work.mkdir(mode=0o700)
        values, trace = run(vm, library, root, work, raw, producer, True, "limit")
        print(n, values, len(trace), flush=True)
        if n == 4194304:
            assert values == [0, 1, 17, 1, 1024, 1024, 1, 1] and len(trace) == 1
        else:
            assert values == [7, 1] and not trace
