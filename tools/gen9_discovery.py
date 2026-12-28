"""Gen 9 declaration transport. The MNCS frontend owns the byte spans and edits."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

import gen9
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module

ROOT = gen9.ROOT
PROOF = ROOT / "evidence/gen9-native-20261225/discovery.json"
TARGET = "mncs:0.2:function:mncs.compiler.discovery.v1::discover"
# Discovery stays pinned to its own qualification across compiler generations.
SCANNER_SEED = ROOT / ".build/gen9/stage3.elf"
# Never retry a rejected successor with an older compiler.
GEN10_COMPILER = next(
    (p for p in (gen9.CHECKOUT_SEED, gen9.PAGED_SEED, gen9.DIVMOD_SEED, gen9.INTEGER_SEED, gen9.DECIMAL_SEED) if p.exists() or p.is_symlink()),
    gen9.GEN10_SEED,
)
SEED = {"9": SCANNER_SEED, "10": GEN10_COMPILER}[os.environ.get("MNCS_COMPILER_GENERATION", "9")]


def materialize(vm, std, *, seed=None):
    return materialize_scanner(vm, std, PROOF, "discover", TARGET, seed=seed)


def materialize_scanner(vm, std, receipt, executable, target, *, seed=None):
    # Current-source scanner receipts are tied to one producer each.
    # The Gen 9 provider explicitly retains its original qualification.
    selected = SEED if seed is None else seed
    current = selected in (gen9.CHECKOUT_SEED, gen9.PAGED_SEED)
    producer = selected if current else SCANNER_SEED
    if current:
        checkout = selected == gen9.CHECKOUT_SEED
        receipt = gen9.PAGED.with_name(("checkout-" if checkout else "") + receipt.name)
        expected = gen9.CHECKOUT_SHA256 if checkout else gen9.PAGED_SHA256
        if gen9.digest(producer.read_bytes()) != expected:
            raise ValueError("unrecognized Gen 10 scanner producer")
    proof = json.loads(receipt.read_bytes())
    if proof["target"] != target:
        raise ValueError("scanner target drift")
    if current and proof["compiler_sha256"] != expected:
        raise ValueError("scanner producer drift")
    exe = producer.with_name(executable)
    sources = []
    for i, (label, expected) in enumerate(proof["closure"]):
        raw = ((std if i < 3 else ROOT / "src/compiler") / label[3:]).read_bytes()
        if i >= 3 and not current and receipt in (PROOF, PROOF.with_name("function_span.json")) and gen9.digest(raw) != expected:
            # Both historical scanners were qualified independently of later lexer revisions.
            raw = subprocess.check_output([
                "git", "show", "1ef66ad463a376e28b3636dfc6a6b4b71da1cbca:src/compiler/" + label[3:]
            ], cwd=ROOT)
        if gen9.digest(raw) != expected:
            raise ValueError("stale scanner source " + label)
        sources.append((label, raw))
    if not exe.exists() or gen9.digest(exe.read_bytes()) != proof["elf_sha256"]:
        with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
            product = Path(tmp) / "discovery.json"
            result = gen9.build(sources, target, producer, vm, product, gen10=current)
            if result["sha256"] != proof["sha256"]:
                raise ValueError("scanner artifact drift")
            c = Path(tmp) / (executable + ".c")
            # Gen 9 scanners used the original arithmetic templates but
            # already required the strict trailing-byte check in the driver.
            module = decode_dag_ssa_module(json.loads(product.read_bytes()))
            c.write_text(C11Emitter(module, bootstrap_compat=not current).emit_runtime_binary(
                target, strict_input=True))
            binary = c.with_suffix("")
            subprocess.run(["gcc", "-std=c11", "-O1", c, "-lm", "-o", binary],
                           check=True, timeout=180)
            if gen9.digest(binary.read_bytes()) != proof["elf_sha256"]:
                raise ValueError("scanner executable drift")
            binary.replace(exe)
    return exe


def _pages(raw):
    return gen9.u64((len(raw) + 1023) // 1024) + b"".join(
        gen9.sequence(raw[i:i+1024]) for i in range(0, len(raw), 1024))


def scan_pages(raw, exe, suffix=b""):
    if len(raw) > 1048576:
        raise ValueError("invalid source size")
    with tempfile.TemporaryDirectory() as tmp:
        request, result = Path(tmp) / "in", Path(tmp) / "out"
        request.write_bytes(_pages(raw)
                            + gen9.u64(len(raw)) + suffix)
        subprocess.run([exe, request, result], check=True, timeout=30)
        try:
            value = json.loads(result.read_bytes())["value"]
        except RecursionError as error:
            raise ValueError("inventory exceeds JSON transport depth") from error
    return value


def discover(raw, exe, *, locations=None):
    info, lowered, _ = _index(raw, exe, locations, [], 0, 0, b"")
    return info, lowered


def _index(raw, exe, locations, prior, ordinal, used, target):
    from bootstrap_gen9 import run_tool


    if not raw:
        raise ValueError("invalid source size")
    value = scan_pages(raw, exe)
    if not value["ok"]:
        raise ValueError(f"declaration discovery refused source at byte {value['offset']}")
    module = raw[value["first"]:value["last"]].decode()
    profile = raw[value["version_start"]:value["version_end"]].decode()
    node = value["rows"]
    items, imports = [], []
    lowered = bytearray(raw)
    while node["disc"] == 1:
        item, node = node["payload"]["item"], node["payload"]["rest"]
        start, end = item["start"], item["end"]
        name = raw[item["name_start"]:item["name_end"]].decode()
        if item["kind"] == 28:
            imports.append(name)
            continue
        declaration = item.pop("declaration_pos")
        body = item.pop("body_pos")
        if locations is not None:
            locations[start] = declaration
            locations[item["body"]] = body
        patch = bytes(item.pop("replacement"))
        if item["kind"] == 100:
            if raw[start:start+4] != b"test" or len(patch) != 4:
                raise ValueError("invalid test lowering span")
            lowered[start:start+4] = patch
        items.append(dict(item, name=name, callable=f"mncs:0.2:function:{module}::{name}"))
    if node["disc"] != 0:
        raise ValueError("incomplete inventory")
    items.reverse()
    spans = b"".join(struct.pack("<5Q", row["end"], row["kind"], row["name_end"],
                                 row["name_start"], row["start"]) for row in items)
    request = (_pages(raw) + _pages(module.encode()) + gen9.u64(len(prior))
               + b"".join(_pages(info["module"].encode()) for info in prior)
               + struct.pack("<3Q", ordinal, used, len(items)) + spans + gen9.sequence(target))
    result = run_tool("source_inventory", request)
    if result["error"]:
        raise ValueError({1: "invalid inventory spans", 2: "source closure exceeds Gen 9 page limit",
                          3: "duplicate module " + module}[result["error"]])
    for item, digest in zip(items, result["hashes"], strict=True):
        item["declaration_sha256"] = bytes(digest).hex()
    info = dict(module=module, profile=profile, imports=imports[::-1], declarations=items,
                source_sha256=bytes(result["source_label"][3:67]).decode("ascii"))
    return info, bytes(lowered), result


def snapshot(paths, exe, *, offset=0, root_locations=None):
    return selected_snapshot(paths, exe, None, offset=offset, root_locations=root_locations)[:2]


def selected_snapshot(paths, exe, target, *, offset=0, root_locations=None):
    if not 0 <= offset < 64 or not 1 <= len(paths) <= 64 - offset:
        raise ValueError("invalid closure size")
    inventory, sources = [], []
    name = target.encode() if target is not None else b""
    if len(name) > 512:
        raise ValueError("invalid target size")
    pages = 0
    for i, path in enumerate(paths, offset):
        if not path.is_file():
            raise ValueError("expected regular source file")
        with path.open("rb") as stream:
            raw = stream.read(1048577)
        root = i == offset + len(paths) - 1
        info, lowered, result = _index(raw, exe, root_locations if root else None,
                                       inventory, i, pages, name if root else b"")
        pages = result["pages"]
        sources.append((bytes(result["source_label"]).decode("ascii"), lowered))
        inventory.append(info)
    selected = result["selected"]
    test = inventory[-1]["declarations"][selected - 1] if result["test_binding"] else None
    return inventory, sources, selected, test


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--std", type=Path, required=True)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(snapshot(args.sources, materialize(args.vm, args.std))[0]))


if __name__ == "__main__":
    main()
