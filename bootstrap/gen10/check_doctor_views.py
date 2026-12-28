"""Run the pre-padding Doctor discovery consumer and probe its nested host ABI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import quote


def record(kind, signature, **fields):
    identity = "mncs:0.2:record-type:doctor.discovery.v1::" + kind + "::" + quote(signature, safe="")
    return {"record": dict(type_identity=identity, name=kind, fields=sorted(fields.items()))}


def text(data, length=None):
    return record("TextView", "bytes:[byte; up_to 64];length:u64;",
                  bytes={"sequence": {"values": [{"byte": {"value": b}} for b in data]}},
                  length={"integer": {"value": len(data) if length is None else length, "type": {"bits": 64, "signed": False}}})


def case(name, prefix, suffix, extension, expected, length=None):
    view = record("NameView", "prefix:TextView;suffix:TextView;", prefix=text(prefix), suffix=text(suffix))
    value = record("FileClassInput", "extension:TextView;name:NameView;", name=view, extension=text(extension, length))
    variants = ["Ignore", "Source", "ForgeManifest", "WorkspaceManifest", "ManifestJson", "Cargo"]
    return dict(id=name, request=dict(schema_version="0.1", arguments=[value], step_budget=65536,
                target=dict(module="doctor.discovery.v1", function="file_class")),
                expected=[{"finite": dict(discriminant=variants.index(expected),
                           type_identity="mncs:0.2:finite-type:doctor.discovery.v1::FileClass",
                           variant_identity="mncs:0.2:finite-variant:doctor.discovery.v1::FileClass::"+expected)}])

extra = [
    case("clamp-to-view", b"", b"", b"mncs", "Source", 64),
    case("logical-prefix", b"", b"", b"mncsX", "Source", 4),
    case("empty", b"", b"", b"", "Ignore"),
    case("mixed", b"x", b"xyz", b"MnCs", "Source"),
    case("max-suffix", b"p", b"z"*54 + b".mncs.json", b"mncs", "ManifestJson"),
    case("forge", b"mncs-forge.toml", b"unused", b"", "ForgeManifest"),
    case("workspace", b"mncs-workspace.toml", b"", b"", "WorkspaceManifest"),
    case("cargo", b"Cargo.toml", b"q"*64, b"mncs", "Cargo"),
    case("zero-byte", b"x"*64, b"y", b"mncs\0", "Ignore"),
]


def verify(rows, cases):
    expected = {c["id"]: c["expected"] for c in cases}
    if len(rows) != len(cases) or {r["case_id"] for r in rows} != expected.keys():
        raise SystemExit("Missing or duplicate Doctor cases")
    for row in rows:
        if (row["status"] != "returned" or row["expectation_met"] is not True
                or row["returned"] != expected[row["case_id"]]):
            raise SystemExit(f"Doctor result mismatch: {row}")


def main(cli, doctor, stdlib, commons):
    root = Path(doctor).resolve()
    libraries = [root / "mncs", Path(stdlib).resolve() / "library",
                 Path(commons).resolve() / "src/mncs_commons/mesh"]
    env = dict(os.environ, MNCS_LIBRARY_PATH=os.pathsep.join(map(str, libraries)))
    env.pop("MNCS_STDLIB_BUNDLE", None)
    family = root / "mncs/doctor_family.mncs"
    discovery = root / "mncs/doctor/discovery.mncs"
    if "record TextView { bytes: [byte; up_to 64], length: u64 }" not in discovery.read_text():
        raise SystemExit("Expected original unpadded Doctor views")
    corpus = root / "fixtures/backend/family-corpus.json"
    cases = json.loads(corpus.read_bytes())["cases"]
    original, = [c for c in cases if c["id"] == "discovery"]
    if len(cases) != 10 or original["expected"] != next(c["expected"] for c in extra if c["id"] == "mixed"):
        raise SystemExit("Changed Doctor corpus or FileClass.Source oracle")
    with tempfile.TemporaryDirectory() as tmp:
        inputs = Path(tmp) / "nested.json"
        inputs.write_text(json.dumps(dict(schema_version="0.1", name="doctor-views", cases=extra)))
        for backend in ("mncs-research-bytecode", "mncs-portable-wasm-mvp", "mncs-c11",
                        "mncs-cranelift", "mncs-llvm-ir"):
            out = Path(tmp) / backend
            report = json.loads(subprocess.check_output([
                cli, "experiment", "run", family, "--backend", backend,
                "--corpus", corpus, "--output-dir", out,
            ], env=env, timeout=900))
            artifact = out / "backend-artifact.json"
            if (report["status"] not in ("PASS", "UNKNOWN")
                    or report["backend"]["name"] != backend or report["artifact"]["status"] != "PASS"
                    or report["artifact"] != json.loads(artifact.read_bytes())):
                raise SystemExit(f"Unexpected backend artifact for {backend}")
            verify(report["cases"], cases)
            rows = json.loads(subprocess.check_output([
                cli, "experiment", "execute", artifact, inputs,
            ], env=env, timeout=900))
            verify(rows, extra)
            print(backend, "10 family and 9 nested cases matched, experiment", report["status"],
                  report["artifact"]["bytes_sha256"], flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
