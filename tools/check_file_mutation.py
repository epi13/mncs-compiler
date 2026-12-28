"""Exercise Gen-10 Unix status calls through a fresh CLI for every mutation."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/gen10_fs_mutate.mncs"


def argument(x):
    if isinstance(x, bytes):
        return {"sequence": {"values": [{"byte": {"value": b}} for b in x]}}
    return {"integer": {"value": x, "type": {"bits": 64, "signed": False}}}


def check(cli):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        args = Path(tmp) / "args.json"
        old = Path(tmp) / "old.mncs"
        old.write_text(fixture.read_text().replace("mncs 0.19;", "mncs 0.18;"))
        rejected = subprocess.run([cli, "abi", old], stdout=subprocess.PIPE, timeout=60)
        assert rejected.returncode != 0
        assert [d["code"] for d in json.loads(rejected.stdout)["diagnostics"]] == ["MNE131"] * 3

        def call(fn, expected, *values, grant=True):
            args.write_text(json.dumps(list(map(argument, values))))
            cmd = [cli, "call", fixture, "--module", "gen10.file_mutation.v1",
                   "--function", fn, "--args", args]
            if grant:
                cmd += ["--grant-fs", f"fs_root={root}"]
            run = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=60)
            record = json.loads(run.stdout)["call"]
            if isinstance(expected, str):
                assert run.returncode and record["status"] == expected, record
                return
            assert run.returncode == 0 and record["status"] == "returned", record
            assert record["returned"] == [argument(expected)], record
            event, = record["effects"]
            assert event["kind"] == "fs_write" and event["capability"] == "fs_root"
            assert ("status:durable " in event["provenance"]) == (expected == 0)

        name = b"\xff" * 64
        file = root / os.fsdecode(name)
        file.write_bytes(b"abcdefgh")
        call("write", "unsupported", name, 8, 0, b"x", grant=False)
        call("write", 7, name, 9, 0, b"x")
        call("shrink", 7, name, 7, 1)
        call("retire", 7, name, 0)
        call("write", 9, name, 8, 2**64 - 1, b"x")
        call("shrink", 9, name, 8, 9)
        assert file.read_bytes() == b"abcdefgh"
        call("write", 0, name, 8, 2, b"\x00\xff")
        assert file.read_bytes() == b"ab\x00\xffefgh"
        call("write", 0, name, 8, 8, bytes(range(64)))
        assert file.read_bytes() == b"ab\x00\xffefgh" + bytes(range(64))
        call("shrink", 0, name, 72, 4)
        assert file.read_bytes() == b"ab\x00\xff"
        outside = Path(tmp) / "outside"
        outside.write_bytes(b"safe")
        (root / "link").symlink_to(outside)
        (root / "dir").mkdir()
        os.link(outside, root / "shared")
        for fn, extra in [("write", [0, b"evil"]), ("shrink", [0]), ("retire", [])]:
            for bad in [b"link", b"dir", b"shared"]:
                call(fn, 8, bad, 4, *extra)
            call(fn, "invalid_request", b"../outside", 4, *extra)
            call(fn, 1, b"absent", 4, *extra)
        assert outside.read_bytes() == b"safe" and (root / "link").is_symlink()
        assert (root / "shared").samefile(outside) and (root / "dir").is_dir()
        call("shrink", 0, name, 4, 0)
        assert file.read_bytes() == b""
        call("retire", 0, name, 0)
        assert not file.exists()
        call("retire", 1, name, 0)
        print("Verified positioned write, shrink, deletion, retry and refusal paths")


if __name__ == "__main__":
    check(sys.argv[1])
