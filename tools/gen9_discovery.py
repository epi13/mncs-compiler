"""Gen 9 declaration transport. The MNCS frontend owns the byte spans and edits."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

import gen9
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module

ROOT = gen9.ROOT
PROOF = ROOT / "evidence/gen9-native-20261225/discovery.json"
TARGET = "mncs:0.2:function:mncs.compiler.discovery.v1::discover"
# Discovery stays pinned to its own qualification across compiler generations.
SCANNER_SEED = ROOT / ".build/gen9/stage3.elf"
SEED = {"9": SCANNER_SEED, "10": gen9.GEN10_SEED}[os.environ.get("MNCS_COMPILER_GENERATION", "9")]


def materialize(vm, std):
    proof = json.loads(PROOF.read_bytes())
    exe = SCANNER_SEED.with_name("discover")
    sources = []
    for i, (label, expected) in enumerate(proof["closure"]):
        raw = ((std if i < 3 else ROOT / "src/compiler") / label[3:]).read_bytes()
        if gen9.digest(raw) != expected:
            raise ValueError("stale discovery source " + label)
        sources.append((label, raw))
    if not exe.exists() or gen9.digest(exe.read_bytes()) != proof["elf_sha256"]:
        with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
            product = Path(tmp) / "discovery.json"
            result = gen9.build(sources, TARGET, SCANNER_SEED, vm, product)
            if result["sha256"] != proof["sha256"]:
                raise ValueError("discovery artifact drift")
            c = Path(tmp) / "discover.c"
            c.write_text(C11Emitter(decode_dag_ssa_module(json.loads(
                product.read_bytes()))).emit_runtime_binary(TARGET))
            binary = c.with_suffix("")
            subprocess.run(["gcc", "-std=c11", "-O1", c, "-lm", "-o", binary],
                           check=True, timeout=180)
            if gen9.digest(binary.read_bytes()) != proof["elf_sha256"]:
                raise ValueError("discovery executable drift")
            binary.replace(exe)
    return exe


def discover(raw, exe):
    if not 0 < len(raw) <= 1048576:
        raise ValueError("invalid source size")
    pages = [raw[i:i+1024] for i in range(0, len(raw), 1024)]
    with tempfile.TemporaryDirectory() as tmp:
        request, result = Path(tmp) / "in", Path(tmp) / "out"
        request.write_bytes(gen9.u64(len(pages)) + b"".join(map(gen9.sequence, pages))
                            + gen9.u64(len(raw)))
        subprocess.run([exe, request, result], check=True, timeout=30)
        try:
            value = json.loads(result.read_bytes())["value"]
        except RecursionError as error:
            raise ValueError("inventory exceeds JSON transport depth") from error
    if not value["ok"]:
        raise ValueError(f"declaration discovery refused source at byte {value['offset']}")
    module = raw[value["first"]:value["last"]].decode()
    profile = raw[value["version_start"]:value["version_end"]].decode()
    node = value["rows"]
    items, imports, names = [], [], set()
    lowered = bytearray(raw)
    while node["disc"] == 1:
        item, node = node["payload"]["item"], node["payload"]["rest"]
        start, end = item["start"], item["end"]
        name = raw[item["name_start"]:item["name_end"]].decode()
        if item["kind"] == 28:
            imports.append(name)
            continue
        if name in names or not start < item["body"] < end <= len(raw):
            raise ValueError("duplicate or malformed declaration " + name)
        names.add(name)
        patch = bytes(item.pop("replacement"))
        if item["kind"] == 100:
            if raw[start:start+4] != b"test" or len(patch) != 4:
                raise ValueError("invalid test lowering span")
            lowered[start:start+4] = patch
        items.append(dict(item, name=name, callable=f"mncs:0.2:function:{module}::{name}",
                          declaration_sha256=gen9.digest(raw[start:end])))
    if node["disc"] != 0:
        raise ValueError("incomplete inventory")
    return dict(module=module, profile=profile, imports=imports[::-1],
                declarations=items[::-1], source_sha256=gen9.digest(raw)), bytes(lowered)


def snapshot(paths, exe, *, offset=0):
    if not 0 <= offset < 64 or not 1 <= len(paths) <= 64 - offset:
        raise ValueError("invalid closure size")
    inventory, sources = [], []
    modules = set()
    pages = 0
    for i, path in enumerate(paths, offset):
        if not path.is_file():
            raise ValueError("expected regular source file")
        with path.open("rb") as stream:
            raw = stream.read(1048577)
        pages += (len(raw)+1023)//1024
        if pages > 4096:
            raise ValueError("source closure exceeds Gen 9 page limit")
        info, lowered = discover(raw, exe)
        if info["module"] in modules:
            raise ValueError("duplicate module " + info["module"])
        modules.add(info["module"])
        # Bind original bytes even when an equal-width native edit was applied.
        label = f"{i:02d}_{info['source_sha256']}.mncs"
        sources.append((label, lowered))
        inventory.append(info)
    return inventory, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--std", type=Path, required=True)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(snapshot(args.sources, materialize(args.vm, args.std))[0]))


if __name__ == "__main__":
    main()
