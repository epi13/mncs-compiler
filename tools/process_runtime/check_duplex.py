"""Two live producers sharing a single MNCS session and private workspace."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from check import build, seq


def run(args, root, exe, a, b, cancel=False, broken=False):
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        inputs = root / "args"
        inputs.write_text(json.dumps([seq(bytes(exe)), seq(tmp.encode()), seq(a), seq(b),
                                      {"boolean":{"value":cancel}}]))
        cmd = ["mncs-gen10", "call", args.vm / "tests/live/duplex.mncs",
               "--library", args.vm / "src", "--library", args.library,
               "--module", "mncs.vm.live.duplex", "--function", "exercise", "--args", inputs,
               "--grant-process", f"process_capability={exe}", "--grant-fs", f"fs_root={tmp}",
               "--step-budget", "40000000"]
        reply = subprocess.run(cmd, capture_output=True, timeout=65)
        if reply.returncode:
            raise ValueError((reply.stdout[:1200],reply.stderr[:400]))
        call = json.loads(reply.stdout)["call"]
        fields = dict(call["returned"][0]["record"]["fields"])
        events = [e["provenance"] for e in call["effects"]]
        status = fields["error"]["integer"]["value"]
        print("status", status, "effects", len(events), events[-2:], flush=True)
        if status != (11 if broken else 8 if cancel else 0) or not fields["cleaned"]["boolean"]["value"]:
            raise ValueError([(p.name,p.stat().st_size) for p in Path(tmp).iterdir()])
        assert sum("process_reap" in e for e in events) == 2
        assert sum("process_cancel" in e for e in events) == (2 if cancel or broken else 0)
        return [dict(fields[k]["record"]["fields"]) for k in ("left","right")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        inputs = root / "bounds.json"
        inputs.write_text("[]")
        result = subprocess.check_output([
            "mncs-gen10", "call", args.vm / "tests/live/duplex.mncs",
            "--library", args.vm / "src", "--library", args.library,
            "--module", "mncs.vm.live.duplex", "--function", "argument_bounds",
            "--args", inputs, "--step-budget", "10000000"], timeout=65)
        assert json.loads(result)["call"]["returned"][0]["boolean"]["value"]
        build(root / "child", "duplex.c")
        exe = root / "pair"
        build(exe,"bind.c","-DMNCS_LIVE","-DMNCS_PAIR","-DMNCS_PROMPT",f'-DMNCS_PROGRAM="{root}/child"')
        results = run(args,root,exe,b"A",b"B")
        for obs, tag, code in zip(results,(b"A",b"B"),(17,0)):
            assert obs["stdout"] == seq(tag*4096) and obs["stderr"] == seq(tag.lower()*4096)
            assert obs["code"]["byte"]["value"] == code and obs["windows"]["integer"]["value"] == 9
        for obs in run(args,root,exe,b"C",b"C",True):
            assert obs["stdout"] == seq(b"C") and obs["rounds"]["integer"]["value"] == 0
        truncated, early = run(args,root,exe,b"T",b"E")
        assert truncated["stdout"] == seq(b"T"*4096)
        assert truncated["stdout_truncated"]["boolean"]["value"]
        assert not truncated["stderr_truncated"]["boolean"]["value"]
        assert early["stdout"] == seq(b"E") and early["code"]["byte"]["value"] == 127
        assert not early["stdout_truncated"]["boolean"]["value"]
        broken = root / "broken"
        build(broken, "broken_lane.c")
        run(args, root, broken, b"A", b"B", broken=True)
