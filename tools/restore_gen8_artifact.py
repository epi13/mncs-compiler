#!/usr/bin/env python3
"""Pack or restore the content-addressed Generation 8 compiler custody artifact."""
import argparse
import gzip
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "artifacts/gen8/compiler.artifact.json.gz"
PROVENANCE = ROOT / "artifacts/gen8/compiler.artifact.provenance.json"
MANIFEST = ROOT / "artifacts/gen8/manifest.json"
REL = Path(".build/artifact-custody/compiler-succession/gen-839a18e71119-from-93a3e0c68825")
NAME = "vm_emit_4096_1024_gen_839a18e71119.artifact.json"
PROV_NAME = "vm_emit_4096_1024_gen_839a18e71119.artifact.provenance.json"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1048576), b""):
            h.update(block)
    return h.hexdigest()

def pack():
    art, prov = ROOT / REL / NAME, ROOT / REL / PROV_NAME
    p = json.loads(prov.read_text())
    assert sha(art) == p["artifact_sha256"]
    assert p["compiler_source_manifest_sha256"] == "839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e"
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    assert not MANIFEST.exists(), "archive manifest already exists"
    with art.open("rb") as src, ARCHIVE.open("wb") as dst:
        with gzip.GzipFile(filename="", mode="wb", fileobj=dst, mtime=0, compresslevel=6) as gz:
            shutil.copyfileobj(src, gz, 1048576)
    shutil.copyfile(prov, PROVENANCE)
    manifest = {"schema_version":"mncs.compiler.custody-archive/1",
        "artifact_sha256":sha(art), "artifact_id":p["artifact_id"],
        "artifact_bytes":art.stat().st_size, "compiler_source_manifest_sha256":p["compiler_source_manifest_sha256"],
        "archive_sha256":sha(ARCHIVE), "archive_bytes":ARCHIVE.stat().st_size,
        "provenance_sha256":sha(PROVENANCE), "custody_directory":str(REL),
        "artifact_name":NAME, "provenance_name":PROV_NAME}
    MANIFEST.write_text(json.dumps(manifest, indent=2)+"\n")
    return manifest

def restore(destination):
    m = json.loads(MANIFEST.read_text())
    assert m["schema_version"] == "mncs.compiler.custody-archive/1"
    assert m["custody_directory"] == str(REL) and m["artifact_name"] == NAME and m["provenance_name"] == PROV_NAME
    assert sha(ARCHIVE) == m["archive_sha256"] and sha(PROVENANCE) == m["provenance_sha256"]
    dest = destination / REL
    dest.mkdir(parents=True, exist_ok=True)
    art, prov = dest / NAME, dest / PROV_NAME
    for path, expected in ((art, m["artifact_sha256"]), (prov, m["provenance_sha256"])):
        if path.exists():
            assert sha(path) == expected, f"refusing to replace {path}"
    if not art.exists():
        fd, tmp = tempfile.mkstemp(dir=dest)
        try:
            with os.fdopen(fd, "wb") as out, gzip.open(ARCHIVE, "rb") as src:
                shutil.copyfileobj(src, out, 1048576)
            tmp = Path(tmp)
            assert tmp.stat().st_size == m["artifact_bytes"] and sha(tmp) == m["artifact_sha256"]
            tmp.replace(art)
        finally:
            Path(tmp).unlink(missing_ok=True)
    if not prov.exists():
        shutil.copyfile(PROVENANCE, prov)
    assert sha(art) == m["artifact_sha256"] and sha(prov) == m["provenance_sha256"]
    return str(art)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("pack", "restore"))
    p.add_argument("--destination", type=Path, default=ROOT)
    a = p.parse_args()
    print(json.dumps(pack() if a.action == "pack" else restore(a.destination), indent=2))

if __name__ == "__main__":
    main()
