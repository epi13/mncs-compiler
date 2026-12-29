"""Exercise the real Gen-10 process provider on a Linux user systemd session."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli, library = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
source = Path(__file__).resolve().with_name("process_input.mncs")
with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp) / "copy.json"
    app.write_text(json.dumps(dict(
        schema_version="mncs.native-application/1", application_identity="proofs.process-input",
        source=str(source), module="proofs.process_input", entry_function="run", profile="0.19",
        libraries=[str(library)], required_capabilities=["copier"], stdin_limit=4096)))
    command = [cli, "run-app", app, "--cache-dir", tmp]
    packet = bytes(range(256)) * 17
    for size, granted, chunked in [
        (1158, False, False), (1158, True, False), (1158, True, True),
        (4096, True, True), (4097, True, False),
    ]:
        data = packet[:size]
        grants = ["--grant-process", "copier=/usr/bin/cat"] if granted else []
        args = ["--", "/usr/bin/cat"] + (["chunks"] if chunked else [])
        result = subprocess.run(command + grants + args, input=data,
                                capture_output=True, timeout=120)
        admitted = granted and size <= 4096
        expected = data if admitted else b""
        if admitted and chunked:
            expected += bytes([255, 0, 13]) + data
        if not granted and b"missing explicit grants for: copier" not in result.stderr:
            raise SystemExit(("missing grant diagnostic", result.stderr[-700:]))
        if size > 4096 and b"stdin exceeds the 4096-byte bound" not in result.stderr:
            raise SystemExit(("capacity diagnostic", result.stderr[-700:]))
        if result.returncode != (0 if admitted else 2) or result.stdout != expected:
            raise SystemExit((size, granted, result.returncode, len(result.stdout), result.stderr[-700:]))
        print(size, granted, chunked, len(result.stdout), flush=True)
