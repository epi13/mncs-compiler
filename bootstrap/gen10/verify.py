"""Run against a fresh Lineage beb5f63 checkout with its native dependencies."""
import json
from pathlib import Path
import subprocess
import sys

expected = "sha256:33f893ac997516291d280a21ed05ea4460e3955023f5a4593ccc4add8829db6f"
exe = Path(sys.argv[1]).resolve(strict=True)
dest = Path("artifacts/g2-publication.json")
dest.parent.mkdir(exist_ok=True)
if dest.exists():
    raise FileExistsError(dest)
for phase in ("create", "replace"):
    if phase == "replace":
        dest.write_bytes(b'{"prior":true}')
    identity = subprocess.check_output([
        exe, "run-launcher", "bin/mncs-lineage", "specialist",
        "examples/specialist/g2.json", dest.as_posix(),
    ], text=True, timeout=600).strip()
    data = dest.read_bytes()
    if identity != expected or json.loads(data)["record_identity"] != expected:
        raise ValueError((phase, identity))
    if phase == "create":
        first = data
    elif data != first:
        raise ValueError("replacement differs from initial publication")
    if list(dest.parent.glob(".mncs-structured-*")):
        raise ValueError("staging file left behind")
    print(phase, dest, len(data), identity, flush=True)
