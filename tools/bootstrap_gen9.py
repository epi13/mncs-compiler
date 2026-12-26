"""Materialize the exact qualified native compiler without a Rust compiler checkout."""
import gzip
import json
from pathlib import Path
import subprocess
import tempfile

from gen9 import ROOT, RECEIPT, digest
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module


def materialize(destination):
    proof = json.loads((RECEIPT.parent / "isolated-rebuild.json").read_bytes())
    expected = json.loads(RECEIPT.read_bytes())["builds"][2]["compiler"]
    first, second = proof["stages"]
    if first != second or first["elf_sha256"] != expected["elf_sha256"]:
        raise ValueError("inconsistent native receipts")
    with gzip.open(ROOT / "artifacts/gen9/compiler.artifact.json.gz") as stream:
        raw = stream.read(81_000_001)
    if len(raw) > 81_000_000 or digest(raw) != first["sha256"]:
        raise ValueError("Gen 9 seed digest mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and digest(destination.read_bytes()) == first["elf_sha256"]:
        return
    artifact = json.loads(raw)
    emitter = C11Emitter(decode_dag_ssa_module(artifact))
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        source = Path(directory) / "stage3.c"
        source.write_text(emitter.emit_runtime_binary(expected["entry_id"]))
        if digest(source.read_bytes()) != expected["c_sha256"]:
            raise ValueError("Gen 9 C11 payload mismatch")
        exe = source.with_suffix(".elf")
        subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                        "-Werror", source, "-o", exe, "-lm"], check=True, timeout=300)
        if digest(exe.read_bytes()) != expected["elf_sha256"]:
            raise ValueError("this GCC/host build does not reproduce the qualified ELF")
        exe.replace(destination)


if __name__ == "__main__":
    path = ROOT / ".build/gen9/stage3.elf"
    materialize(path)
    print(path)
