"""Exercise both file barriers across a real rename, including index changes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "files"
    root.mkdir()
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    target = root / "note.txt"
    for previous in (None, b"old contents with a longer tail"):
        if previous is not None:
            target.write_bytes(previous)
        output = subprocess.check_output([
            sys.argv[1], "call", Path(__file__).with_name("file_sync.mncs"),
            "--module", "proofs.file_sync", "--function", "save",
            "--args", args, "--grant-fs", f"fs_root={root}",
        ])
        effects = json.loads(output)["call"]["effects"]
        barriers = [e["provenance"] for e in effects if e["target"] == "file_sync"]
        assert len(barriers) == 2, effects
        for receipt, name in zip(barriers, ("write.tmp", "note.txt")):
            assert f"op:fs_sync_at path:{name} " in receipt, receipt
        assert list(root.iterdir()) == [target] and target.read_bytes() == b"Hello world"
