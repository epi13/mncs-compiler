#!/usr/bin/env python3
"""Compare executable payloads from the Gen 8 VM and standalone compiler."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vm-artifact", type=Path, required=True)
    ap.add_argument("--native-artifact", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    vm = json.loads(a.vm_artifact.read_text())
    native = json.loads(a.native_artifact.read_text())
    fields = sorted(set(vm) | set(native))
    equal = {k: vm.get(k) == native.get(k) for k in fields}
    src = {k: vm["source"].get(k) == native["source"].get(k)
           for k in sorted(set(vm["source"]) | set(native["source"]))}
    payload_equal = all(v for k,v in equal.items() if k not in ("artifact_id", "source"))
    report = {"schema_version":"mncs-compiler.gen8-native-payload-parity/1",
        "generated_at_utc":datetime.now(timezone.utc).isoformat(),
        "vm_artifact_sha256":sha(a.vm_artifact), "native_artifact_sha256":sha(a.native_artifact),
        "vm_artifact_id":vm["artifact_id"], "native_artifact_id":native["artifact_id"],
        "top_level_equal":equal, "source_fields_equal":src,
        "payload_equal":payload_equal,
        "passed":payload_equal and all(v for k,v in src.items() if k != "lowering_refs")}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps({k:report[k] for k in ("payload_equal","passed")}))
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
