"""Exercise the real Store binding codec against disposable provider grants."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from build import build, HERE
from mncs_store.embedded import EmbeddedStore


def seq(data):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in data]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bindings = root / "bindings"
        stage = root / "staging/0000000000000000-0000000000000001"
        generations = root / "generations"
        for directory in (bindings, stage, generations):
            directory.mkdir(parents=True, mode=0o700)

        def call(exe, name, data, expected):
            with tempfile.TemporaryDirectory(dir=root) as workspace:
                inputs = root / "args"
                inputs.write_text(json.dumps([seq(bytes(exe)), seq(os.fsencode(workspace)),
                                              seq(name.encode()), seq(data)]))
                cmd = ["mncs-gen10", "call", HERE / "publish.mncs", "--library",
                       args.vm / "src", "--library", args.library, "--module",
                       "mncs.compiler.live.publish", "--function", "publish", "--args", inputs,
                       "--grant-process", f"process_capability={exe}",
                       "--grant-fs", f"fs_root={workspace}", "--step-budget", "10000000"]
                reply = subprocess.run(cmd, stdout=subprocess.PIPE, timeout=45)
                if reply.returncode:
                    raise ValueError(reply.stdout[-900:])
                result = json.loads(reply.stdout)["call"]
                code = result["returned"][0]["integer"]["value"]
                if code != expected or (expected == 102 and result.get("effects")):
                    raise ValueError((name, code, expected))
                print(len(name), name, code, flush=True)

        # Only exercise the existing codec. No production session or HEAD.
        store = object.__new__(EmbeddedStore)
        store.path = root
        store._path_str = str(root)
        store._dir_fds = {}
        store._closed = False
        records = {}
        store._write_immutable = lambda path, data: records.update({path.name: data})
        schema = b"mncs-lab.experiment-record/1"
        key = b"LAB-EXP-001"
        bid = hashlib.sha256(schema + b"\0" + key).digest()
        logical = hashlib.sha256(b"mncs.store.logical.v1\0" + bid).digest()[:12]
        data = hashlib.sha256(b"payload").digest()
        create = root / "create"
        build(bindings, create)
        for versioned in (False, True):
            rep = hashlib.sha256(bytes([versioned])).digest()
            store._write_binding(domain_schema=schema, domain_identity=key, binding_id=bid,
                                 logical_id=logical, content_id=data, representation_root=rep,
                                 generation=1, physical_version=versioned)
            name, raw = records.popitem()
            call(create, name, raw, 0)
            if store._read_binding(bid, rep if versioned else None) != (schema,key,logical,data,rep,1):
                raise ValueError("Store readback")
            call(create, name, b"replacement", 5)
            if (bindings / name).read_bytes() != raw:
                raise ValueError("collision replaced original")
        for fd in store._dir_fds.values():
            os.close(fd)
        store._closed = True
        for name in ("abc", "0"*64, "1"*65, "z"*255):
            call(create, name, b"X", 0)
        for name in ("../escape", "staging/test", ".", ".."):
            call(create, name, b"X", 102)
        source = stage / "generation.stage"
        source.write_bytes(b"generation fixture")
        move = root / "move"
        build(generations, move, source)
        (generations / "existing").write_bytes(b"old")
        call(move, "existing", b"", 5)
        call(move, "0000000000000001", b"", 0)
        if (source.exists() or (generations / "0000000000000001").read_bytes() != b"generation fixture"
                or (generations / "existing").read_bytes() != b"old"):
            raise ValueError("generation move")
        print("Store readback and staged move passed")


if __name__ == "__main__":
    main()
