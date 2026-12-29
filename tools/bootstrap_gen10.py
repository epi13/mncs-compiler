"""Construct the verified subnormal Gen-10 ELF without an installed compiler."""
import argparse
import json
from pathlib import Path

import bootstrap_gen9
import bootstrap_sources
import gen9
import rebuild_decimal as driver


def inputs():
    producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
    gen9.check_subnormal_lineage(producer)
    parent = json.loads(gen9.DIVMOD.read_bytes())
    divmod = parent["stages"][0]
    latest = json.loads(gen9.SUBNORMAL.read_bytes())
    if latest["vm_sha256"] != parent["vm_sha256"]:
        raise ValueError("inconsistent bootstrap VM")
    expected = latest["stages"][1]
    sources = bootstrap_sources.checkout(gen9.ROOT / "bootstrap/stdlib")
    old = bootstrap_sources.restore(sources, "divmod", divmod["closure"])
    current = driver.subnormal_sources(driver.row_index_sources(sources))
    bootstrap_sources.pin(current, expected["closure"], "subnormal")
    return latest["vm_sha256"], old, divmod, current, expected


def bridge(parent, expected):
    # Divmod expands repeated operands, so its admitted artifact differs
    # from the self-build even though both lower to the same C and ELF.
    return dict(expected, compiler_sha256=parent["elf_sha256"],
                artifact_id="sha256:8edc3ebb86e10d7a339fb14319ec18346f367e7509aca584a42571919ad8c856",
                sha256="f2d22352d90c83bae6df7cfea070c32098b2b719ff22260c8556c476994d6bed")


def stage(folder, compiler, vm, sources, expected):
    folder.mkdir()
    entry = expected["target"]
    result = gen9.build(sources, entry, compiler, vm, folder / "compiler.json")
    print(folder.name, "admitted", result["artifact_id"], flush=True)
    result.update(driver.emit(folder, entry))
    result = json.loads(json.dumps(result))
    for field in expected:
        if result[field] != expected[field]:
            raise ValueError(f"{folder.name} drift in {field}")
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print(folder.name, result["elf_sha256"], flush=True)
    return result


def build(vm, work):
    vm_digest, old, parent, current, expected = inputs()
    if gen9.digest(vm.read_bytes()) != vm_digest:
        raise ValueError("expected pinned VM")
    work.mkdir(parents=True, exist_ok=False)
    seed = work / "gen9.elf"
    bootstrap_gen9.materialize(seed)
    if gen9.digest(seed.read_bytes()) != parent["compiler_sha256"]:
        raise ValueError("Gen 9 seed drift")
    print("Gen 9", parent["compiler_sha256"], flush=True)
    first = stage(work / "divmod", seed, vm, old, parent)
    second = stage(work / "subnormal", work / "divmod/stage3.elf", vm, current, bridge(parent, expected))
    third = stage(work / "self", work / "subnormal/stage3.elf", vm, current, expected)
    proof = dict(schema="mncs.compiler.cold-construction/1", vm_sha256=vm_digest,
                 patch_sha256=bootstrap_sources.PATCHES["divmod"],
                 stages=[first, second, third])
    (work / "proof.json").write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    build(args.vm, args.work)
