#!/usr/bin/env python3
"""Verify the Gen 8 standalone C11 compiler against its frozen source closure."""
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import compiler_succession as cs
import qualify_native_c11_compiler as native

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = "839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e"
REVISION = "b33b101fdb286fb14143aef0f78253d0dac47684"
ART_SHA = "3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--artifact", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    work = ROOT / ".build/campaign-artifacts/gen8-native"
    work.mkdir(parents=True, exist_ok=True)
    closure = cs.freeze_compiler_closure(sealing_compiler_revision=REVISION)
    assert closure["manifest_sha256"] == EXPECTED and sha(a.artifact) == ART_SHA
    vm = str(Path(native.hosted.BATCH.single_emit.VM_BIN).resolve())
    def admit(path):
        r = subprocess.run([vm, "admit", "--artifact", str(path)], capture_output=True, text=True)
        assert r.returncode == 0 and '"admitted"' in r.stdout, r.stderr[:500]
    def record(name, value):
        path = work / (name + ".json")
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, indent=2) + "\n")
        tmp.replace(path)
    def build(art, label):
        c, elf = work / (label + ".c"), work / (label + ".elf")
        info = native._build_native_compiler_elf(art, c, elf)
        record(label + "-build", {k:v for k,v in info.items() if k != "emitter"})
        return elf, info
    def compile_self(elf, info, label):
        out = work / (label + ".artifact.json")
        result = native._run_native_compiler_elf(
            elf, info["emitter"], info["entry_id"], closure["sources"],
            closure["selected_source_index"], closure["target_callable"],
            sealing_rev=REVISION, closure_digests=closure["closure_digests"],
            emitter_source_sha256=closure["emitter_source_sha256"],
            stage0_revision=closure["locked_stage0_revision"], out_art_path=out)
        admit(out)
        record(label + "-result", result)
        return out, result
    admit(a.artifact)
    print("Building Gen 8 standalone ELF", flush=True)
    elf1, b1 = build(a.artifact, "build1")
    print("Compiling frozen closure with Gen 8 ELF", flush=True)
    art2, r2 = compile_self(elf1, b1, "build2")
    print("Building and executing second standalone ELF", flush=True)
    elf2, b2 = build(art2, "build2")
    art3, r3 = compile_self(elf2, b2, "build3")
    obj = json.loads(art3.read_text())
    c3 = native.c11.C11Emitter(native.c11.decode_dag_ssa_module(obj)).emit_runtime_binary(obj["callables"][0]["semantic"])
    c3sha = hashlib.sha256(c3.encode()).hexdigest()
    checks = {
        "wire_equal": r2["wire_json_sha256"] == r3["wire_json_sha256"],
        "sealed_equal": r2["sealed_sha256"] == r3["sealed_sha256"],
        "artifact_id_equal": r2["artifact_id"] == r3["artifact_id"],
        "c11_source_equal": b2["c_sha256"] == c3sha,
        "input_c11_equal": b1["c_sha256"] == b2["c_sha256"],
        "canonical_vm_admission": True,
    }
    report = {"schema_version":"mncs-compiler.native-gen8-fixed-point/v1",
        "generated_at_utc":datetime.now(timezone.utc).isoformat(),
        "generation":"gen8_839a18e71119", "input_artifact_sha256":ART_SHA,
        "manifest_sha256":EXPECTED, "module_count":len(closure["sources"]),
        "total_pages":closure["total_pages"], "sealing_compiler_revision":REVISION,
        "backend_id":native.c11.BACKEND_ID,
        "build1":{k:v for k,v in b1.items() if k != "emitter"},
        "build2":{k:v for k,v in b2.items() if k != "emitter"},
        "first_self_compile":r2, "second_self_compile":r3,
        "build3_c11_sha256":c3sha, "checks":checks, "passed":all(checks.values())}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(checks), flush=True)
    return 0 if report["passed"] else 1

if __name__ == "__main__":
    raise SystemExit(main())
