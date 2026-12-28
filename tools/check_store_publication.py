"""Linux filesystem oracle for Store P2-004. Run with the patched CLI and Platform src."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

fixtures = Path(__file__).resolve().parents[1] / "tests/fixtures"


def check(cli, library):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "root"
        root.mkdir()
        args = Path(work) / "args.json"
        args.write_text("[]")
        head = root / "head"
        head.write_bytes((1).to_bytes(8, "little"))

        def call(source="gen10_store_publish", module="gen10.store_publish", fn="publish"):
            result = subprocess.run([
                cli, "call", fixtures / (source + ".mncs"), "--module", module,
                "--function", fn, "--args", args, "--library", library,
                "--grant-fs", f"fs_root={root}", "--step-budget", "32000000",
            ], stdout=subprocess.PIPE, timeout=180)
            return result.returncode, json.loads(result.stdout)["call"]

        def snapshot():
            return {p.name: p.read_bytes() for p in root.iterdir()}

        def publish(expected, writes):
            code, record = call()
            assert code == 0 and record["status"] == "returned", record.get("failure_reason")
            assert record["returned"] == [{"integer": {"value": expected,
                    "type": {"bits": 64, "signed": False}}}]
            events = [e["provenance"] for e in record["effects"] if e["kind"] == "fs_write"]
            assert [e.split(" op:")[1].split(" sha256:")[0].split(" gen:")[0]
                    for e in events] == writes, events
            assert all("dirsync:ok" in e for e in events if " op:fs_sync_at " in e)

        replace = ["fs_create_file path:tmp", "fs_sync_at path:tmp",
                   "fs_rename_at from:tmp to:head", "fs_sync_at path:head"]
        publish(0, ["fs_create_file path:a", "fs_sync_at path:a",
                    "fs_create_file path:b", "fs_sync_at path:b"] + replace)
        expected = {"a": b"A\0B", "b": b"\0\xff", "head": (2).to_bytes(8, "little")}
        assert snapshot() == expected
        publish(2, replace)
        assert snapshot() == expected

        # The raw exclusive primitive still refuses collisions outside MNCS.
        code, record = call("gen10_fs_create", "gen10.effect_probe.v1", "create")
        assert code != 0 and record["status"] == "invalid_request"
        assert "entry already exists" in record["failure_reason"]
        assert snapshot() == expected
        for foreign in (b"A\0C", b"A\0B" + bytes(62)):
            (root / "a").write_bytes(foreign)
            before = snapshot()
            publish(13, [])
            assert snapshot() == before
        print("Store P2-004: publication, retry, collision refusal and two mismatch controls verified")


if __name__ == "__main__":
    check(*sys.argv[1:])
