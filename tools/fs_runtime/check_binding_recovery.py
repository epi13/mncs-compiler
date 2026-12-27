"""Runnable Gen-10 recovery example. Only disposable Store roots are used."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from build import build, HERE
from check import seq
from mncs_store import EmbeddedStore
from mncs_store.session import StoreSession


def unpack(value):
    return bytes(x["byte"]["value"] for x in value["sequence"]["values"])


def call(args, grant, name, token=None):
    fn = "inspect" if token is None else "retire"
    with tempfile.TemporaryDirectory(dir=grant.parent) as tmp:
        cwd = Path(tmp) / "work"
        cwd.mkdir(mode=0o700)
        inputs = Path(tmp) / "args"
        values = [seq(bytes(grant)), seq(bytes(cwd)), seq(name)]
        if token is not None:
            values.append(seq(token))
        inputs.write_text(json.dumps(values))
        reply = subprocess.run(["mncs-gen10", "call", HERE / "recovery.mncs",
                                "--library", args.vm / "src", "--library", args.library,
                                "--module", "mncs.compiler.live.recovery", "--function", fn,
                                "--args", inputs, "--grant-process", f"process_capability={grant}",
                                "--grant-fs", f"fs_root={cwd}", "--step-budget", "10000000"],
                               stdout=subprocess.PIPE, timeout=60)
        if reply.returncode:
            raise ValueError(reply.stdout[-1500:])
        result = json.loads(reply.stdout)["call"]["returned"][0]
        if token is not None:
            return result["integer"]["value"]
        fields = dict(result["record"]["fields"])
        return (fields["status"]["integer"]["value"], unpack(fields["identity"]),
                unpack(fields["data"]))


def contention(disk):
    for name in ("meta", "publication.lock"):
        with (disk / name).open("rb") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            raise AssertionError(name)


def exercise(args, root, store):
    disk = store.path
    directory = disk / "bindings"
    grant, fault = root / "recover", root / "fault"
    build(directory, grant, recovery=True)
    build(directory, fault, recovery=True, test_sync_failure=True)

    def path(name):
        return directory / os.fsdecode(name)

    def inspect(name, expected):
        status, token, data = call(args, grant, name)
        assert status == 0 and data == expected and len(token) == 32, (status, len(data))
        print("inspected", len(name), len(data), flush=True)
        return token

    contention(disk)
    schema, key = b"test.domain/1", b"retained"
    bid = hashlib.sha256(schema + b"\0" + key).digest()
    logical = hashlib.sha256(b"mncs.store.logical.v1\0" + bid).digest()[:12]
    content = hashlib.sha256(b"payload").digest()
    old, new = hashlib.sha256(b"old").digest(), hashlib.sha256(b"new").digest()
    for generation, rep in enumerate((old, new), 1):
        store._write_binding(domain_schema=schema, domain_identity=key, binding_id=bid,
                             logical_id=logical, content_id=content, representation_root=rep,
                             generation=generation, physical_version=generation == 2)
    base = bid.hex().encode() + b".bind"
    version = base[:64] + b"-" + new.hex().encode() + b".bind"
    original = path(base).read_bytes()
    retained = inspect(base, original)
    orphan = inspect(version, path(version).read_bytes())
    assert call(args, grant, base, orphan) == 2
    assert call(args, fault, version, orphan) == 5
    assert not path(version).exists()
    assert call(args, fault, version, orphan) == 5
    assert call(args, grant, version, orphan) == 1
    assert call(args, grant, version)[0] == 1
    assert inspect(base, original) == retained
    contention(disk)
    fresh = b"c"*64 + b".bind"
    path(fresh).write_bytes(b"new")
    stale = inspect(fresh, b"new")
    (root / "foreign").write_bytes(b"new")
    os.replace(root / "foreign", path(fresh))
    assert call(args, grant, fresh, stale) == 2
    current = inspect(fresh, b"new")
    path(fresh).write_bytes(b"bad")
    assert call(args, grant, fresh, current) == 2
    path(fresh).unlink()
    path(fresh).write_bytes(b"verified")
    token = inspect(fresh, b"verified")
    assert call(args, grant, fresh, token) == 0
    assert call(args, grant, fresh, token) == 1
    for name, payload in [(b"x", b""), (b"\xff\n" + b"q"*253, bytes(range(256))*16)]:
        path(name).write_bytes(payload)
        assert call(args, grant, name, inspect(name, payload)) == 0
    for name in (b"", b".", b"..", b"../meta", b"x\x00y"):
        assert call(args, grant, name)[0] == 3
    path(b"link").symlink_to(path(base))
    os.mkfifo(path(b"fifo"))
    path(b"dir").mkdir()
    path(b"large").write_bytes(bytes(4097))
    for name in (b"link", b"fifo", b"dir", b"large"):
        code = 6 if name == b"large" else 4
        assert call(args, grant, name)[0] == code
        assert call(args, grant, name, retained) == code
    contention(disk)
    assert path(base).read_bytes() == original
    assert store._read_binding(bid) == (schema, key, logical, content, old, 1)
    path(b"alias").hardlink_to(path(base))
    assert call(args, grant, b"alias", retained) == 4
    path(b"alias").unlink()
    path(b"link").unlink()
    directory.rename(root / "held")
    directory.mkdir()
    try:
        path(base).write_bytes(original)
        assert call(args, grant, base, retained) == 2
        assert path(base).read_bytes() == original
    finally:
        path(base).unlink()
        directory.rmdir()
        (root / "held").rename(directory)
    print("binding recovery and lock contention passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("library", type=Path)
    options = parser.parse_args()
    session = StoreSession()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            disk = root / "store"
            with EmbeddedStore(disk, session=session) as store:
                with store._publication_lock():
                    exercise(options, root, store)
    finally:
        session.close()
