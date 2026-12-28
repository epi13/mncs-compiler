"""Exercise an ordered MNCS supervisor with up to sixteen real children."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from check import build, seq


def number(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("vm", type=Path)
parser.add_argument("library", type=Path)
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    exe = root / "group"
    build(exe, "group.c")
    for size, cancel, allowance, error in [
        (0, False, 12, 1), (4, False, 11, 2),
        (16, False, 48, 0), (16, False, 48, 3), (16, True, 48, 0),
        (4, False, 12, 0), (4, True, 12, 0),
        (1, False, 3, 0), (2, False, 6, 0), (3, False, 9, 0),
    ]:
        work = root / f"{size}-{cancel}-{allowance}-{error}"
        work.mkdir(mode=0o700)
        inputs = root / "args"
        inputs.write_text(json.dumps([seq(bytes(exe)), seq(bytes(work)), number(size),
                                      {"boolean": {"value": cancel}}, number(allowance)]))
        cmd = ["mncs-gen10", "call", args.vm / "tests/live/group.mncs",
               "--library", args.vm / "src", "--library", args.library,
               "--module", "mncs.vm.live.group", "--function", "run", "--args", inputs,
               "--grant-process", f"process_capability={exe}", "--step-budget", "10000000"]
        if error == 3:
            cmd[cmd.index("run")] = "partial"
            inputs.write_text(json.dumps([seq(bytes(exe)), seq(bytes(work))]))
        reply = subprocess.run(cmd, capture_output=True, timeout=65)
        if reply.returncode:
            raise ValueError((reply.stdout[:700], reply.stderr[:300]))
        call = json.loads(reply.stdout)["call"]
        fields = dict(call["returned"][0]["record"]["fields"])
        events = [e["provenance"] for e in call.get("effects", [])]
        print(size, cancel, allowance, fields["error"], events, flush=True)
        n = 15 if error == 3 else 0 if error else size
        assert fields["admitted"] == number(n) and fields["error"] == number(error)
        assert fields["cleaned"]["boolean"]["value"]
        assert fields["complete"]["boolean"]["value"] == (not cancel and not error)
        expected = ["process:start:"]*n + ["process_cancel:"]*(n if cancel else 0) + ["process_reap:"]*n
        if error == 3:
            expected = ["process:start:"]*17 + ["process_cancel:"]*15 + ["process_reap:"]*15
            expected += ["process_cancel:", "process_reap:"]
            assert "has_handle=false" in events[16] and "ResourceExhausted" in events[16]
            assert all("cleanup=Some(true)" in e for e in events if "process_reap:" in e)
        assert len(events) == len(expected) and all(k in e for k,e in zip(expected, events))
        rows = fields["observations"]["sequence"]["values"]
        assert len(rows) == n
        for i, row in enumerate(rows):
            obs = dict(row["record"]["fields"])
            assert obs["launcher_reaped"]["boolean"]["value"]
            assert obs["cleanup_complete"]["boolean"]["value"]
            if cancel or error:
                assert obs["cancellation_requested"]["boolean"]["value"]
            else:
                assert not obs["stdout_truncated"]["boolean"]["value"]
                assert not obs["stderr_truncated"]["boolean"]["value"]
                assert obs["stdout"] == seq(bytes([65+i])*1024)
                assert obs["stderr"] == seq(bytes([97+i])*1024)
                assert obs["exit_code"]["integer"]["value"] == (17 if i == 2 else 0)
                assert obs["success"]["boolean"]["value"] == (i != 2)
