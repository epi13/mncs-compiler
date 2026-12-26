"""Rebuild Gen 9 using only an admitted native seed, source snapshots, GCC and VM."""
import argparse
import json
from pathlib import Path
import subprocess
from gen9 import ROOT, RECEIPT, build, digest
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module


def sources_for(receipt, std):
    sources = []
    for index, row in enumerate(receipt["sources"]):
        label = row["source_id"]
        path = (ROOT / "bootstrap" / label if index == len(receipt["sources"]) - 1 else
                (std if index < 3 else ROOT / "src/compiler") / label[3:])
        data = path.read_bytes()
        if digest(data) != row["sha256"]:
            raise ValueError("Gen 9 source changed: " + label)
        sources.append((label, data))
    return sources


def rebuild(seed, vm, std, work):
    receipt = json.loads(RECEIPT.read_bytes())
    expected = receipt["builds"][2]["compiler"]
    sources = sources_for(receipt, std)
    work.mkdir(parents=True, exist_ok=False)
    results = []
    for stage in ("first", "second"):
        folder = work / stage
        folder.mkdir()
        product = folder / "compiler.artifact.json"
        result = build(sources, expected["entry_id"], seed, vm, product)
        artifact = json.loads(product.read_bytes())
        emitter = C11Emitter(decode_dag_ssa_module(artifact))
        c = folder / "stage3.c"
        c.write_text(emitter.emit_runtime_binary(expected["entry_id"]))
        result["c_sha256"] = digest(c.read_bytes())
        if result["c_sha256"] != expected["c_sha256"]:
            raise ValueError("compiler C11 payload drift")
        seed = folder / "stage3.elf"
        subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra",
                        "-Wno-unused-function", "-Werror", c, "-o", seed, "-lm"],
                       check=True, timeout=300)
        result["elf_sha256"] = digest(seed.read_bytes())
        if result["elf_sha256"] != expected["elf_sha256"]:
            raise ValueError("local ELF differs from the qualified seed")
        results.append(result)
        print(stage, result["sha256"], flush=True)
        del artifact, emitter
    if results[0] != results[1]:
        raise ValueError("Gen 9 native compiler did not converge")
    proof = dict(schema="mncs.compiler.native-rebuild/1", stages=results,
                 vm_sha256=digest(vm.read_bytes()), manifest=receipt["manifest"],
                 gcc=subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0])
    (work / "proof.json").write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("seed", "vm", "std", "work"):
        parser.add_argument("--" + name, required=True, type=Path)
    rebuild(**vars(parser.parse_args()))
