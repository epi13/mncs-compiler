"""Compile and run a standard ProcessCapture consumer against a live adapter."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from check import build, seq, capture_pin

PINS = {
    "full": "727a08bae4a02f0009c9c1615e208bb44d9e7c89e12cb3ad191ced28b806437b",
    "denied": "727a08bae4a02f0009c9c1615e208bb44d9e7c89e12cb3ad191ced28b806437b",
    "short": "772e98fbcad1461027b63a9049339cf164f1628e6dec5a5395abd87a25f388a4",
    "oversized": "385b79dd8777c9bc26fe28bbf712e115a0295ea5288e43919a29c24e9c79682f",
    "empty": "cb36008acfef11d1a90cda2658a96af2bbbe7c3e605cd0b4def832f8e97a0918",
    "overflow": "c8a758983cc0e206bbd1e38a42be6e0fc4e451323a0bcebb83de98733af6c9d3",
}

compiler, vm, library = [Path(x).resolve() for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    target, adapter = root / "target", root / "adapter"
    build(target, "producer.c")
    build(adapter, "bind.c", "-DMNCS_LIVE", f'-DMNCS_PROGRAM="{target}"')
    source = (vm / "tests/live/pages.mncs").read_text()
    fixture = root / "pages.mncs"
    for case, expected in (("full", [0, 1, 32767]), ("denied", [3, 1]),
                           ("short", [0, 1, 0]), ("oversized", [7, 1]),
                           ("empty", [0, 1, 0]), ("overflow", [0, 1, 0])):
        allow = case != "denied"
        text = source
        if case == "short":
            text = text.replace("stdout_limit: 4096", "stdout_limit: 1025").replace(
                "stderr_limit: 4096", "stderr_limit: 0")
            text = text.split("    if data.stdout.len")[0] + """    if data.stdout.len != 1 || data.stderr.len != 0 { return 1; }
    if !data.stdout_truncated || !data.stderr_truncated { return 2; }
    let out: [byte; up_to 4096] = data.stdout[0];
    if out.len != 1025 { return 3; }
    return out[1024] as u64;
}
"""
        if case == "oversized":
            text = text.replace("stdout_limit: 4096", "stdout_limit: 4097")
        if case == "empty":
            text = text.replace("stdin: [97]", "stdin: [120]").split("    if data.stdout.len")[0] + """    if data.stdout.len != 0 || data.stderr.len != 0 { return 1; }
    if data.stdout_truncated || data.stderr_truncated { return 2; }
    if !data.has_exit_code || data.exit_code != 127 { return 3; }
    return 0;
}
"""
        if case == "overflow":
            text = text.replace("stdin: [97]", "stdin: [98]").replace("out.len != 2048", "out.len != 4096")
            text = text.replace("if data.stdout_truncated || data.stderr_truncated", "if !data.stdout_truncated || !data.stderr_truncated")
            text = text.split("    return (out[2047]")[0] + "    return 0;\n}\n"
        fixture.write_text(text)
        image = root / (case + ".image")
        subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.pages::collect", image,
                        library / "std/process.mncs", fixture], check=True)
        raw = image.read_bytes()
        tagged = capture_pin(raw, PINS[case])
        work = root / case
        work.mkdir(mode=0o700)
        args = root / "args"
        args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(adapter)),
                                    seq(bytes(work)), {"boolean": {"value": allow}}]))
        cmd = ["mncs-gen10", "call", vm / "tests/live/bound.mncs", "--library",
               vm / "src", "--library", library, "--module", "mncs.vm.live.bound",
               "--function", "automatic_pages" if tagged else "pages", "--args", args, "--step-budget", "100000000",
               "--grant-process", f"process_capability={adapter}", "--grant-fs", f"fs_root={work}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=180)
        if reply.returncode:
            raise ValueError((reply.stdout[:1200],reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = [e["provenance"] for e in call.get("effects", []) if "process:" in e["provenance"]]
        print(case, values, events[-2:], flush=True)
        assert values == expected
        if expected[0] == 0:
            assert sum("process_reap" in e and "cleanup=Some(true)" in e for e in events) == 1
        else:
            assert not events and not list(work.iterdir())
