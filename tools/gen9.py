"""Bounded transport from MNCS source to a sealed native ELF and canonical VM."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

from native_vm_artifact import package_native_vm_artifact

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "evidence/gen9-native-20261225/receipt.json"
GEN10 = ROOT / "evidence/gen10-native/receipt.json"
GEN10_SEED = ROOT / ".build/gen10/stage3.elf"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def u64(n):
    return struct.pack("<Q", n)


def sequence(raw):
    return u64(len(raw)) + raw


def project_bytes(sources, target):
    """Encode the compiler's ProjectSnapshot, pages, root index and SemanticIdentity."""
    name = target.encode()
    if not 0 < len(name) <= 512 or not 1 <= len(sources) <= 64:
        raise ValueError("invalid target or project size")
    fingerprint = hashlib.sha256()
    descriptors = bytearray()
    pages = []
    seen = set()
    for label, raw in sources:
        key = label.encode()
        if not 0 < len(key) <= 256 or key in seen or not 0 < len(raw) <= 1024 * 1024:
            raise ValueError("invalid source size or duplicate project identity")
        seen.add(key)
        fingerprint.update(len(raw).to_bytes(8, "big"))
        fingerprint.update(raw)
        chunks = [raw[i:i + 1024] for i in range(0, len(raw), 1024)]
        descriptors.extend(u64(len(chunks)) + u64(len(pages)) + sequence(key) * 2
                           + u64(1024) + u64(len(raw)))
        pages.extend(chunks)
    if len(pages) > 4096:
        raise ValueError("project exceeds 4096 pages")
    return (sequence(fingerprint.hexdigest().encode()) + u64(len(sources)) + descriptors
            + u64(len(pages)) + b"".join(map(sequence, pages)) + u64(len(sources) - 1)
            + sequence(name.ljust(512, b"\0")) + u64(len(name)) + b"\1")


def decode(node):
    if "disc" in node and node.keys() <= {"disc", "payload"}:
        return {"$v": int(node["disc"]), "$p": node.get("payload", {})}
    return node


def build(sources, target, compiler, vm, output, *, producer_identity=None,
          test_declaration=None, gen10=False):
    receipt = json.loads(RECEIPT.read_bytes())
    if not receipt["passed"] or not all(receipt["checks"].values()):
        raise ValueError("Gen 9 has no native fixed point")
    producer = receipt["builds"][2]["compiler"]
    binary = compiler.read_bytes()
    if gen10 or compiler.resolve() == GEN10_SEED:
        proof = json.loads(GEN10.read_bytes())
        first, second = proof["stages"]
        if (proof["schema"] != "mncs.compiler.gen10-rebuild/1"
                or proof["parent_sha256"] != producer["elf_sha256"] or first != second):
            raise ValueError("inconsistent Gen 10 lineage")
        if digest(binary) != first["elf_sha256"]:
            raise ValueError("unrecognized Gen 10 compiler")
        revision = proof["revision"]
    elif digest(binary) != producer["elf_sha256"]:
        raise ValueError("unrecognized Gen 9 compiler")
    else:
        revision = receipt["revision"]
    if test_declaration is not None and test_declaration["callable"] != target:
        raise ValueError("test declaration and target differ")
    payload = project_bytes(sources, target)
    closure = [(key, digest(raw)) for key, raw in sources]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = folder / "compiler"
        exe.write_bytes(binary)
        exe.chmod(0o500)
        request, result = folder / "input", folder / "result"
        request.write_bytes(payload)
        subprocess.run([exe, request, result], check=True, timeout=180)
        wire = json.loads(result.read_bytes(), object_hook=decode)["value"]
        artifact = package_native_vm_artifact(
            wire, sources[-1][1], allow_multi_module=True, closure_source_digests=closure,
            producer_identity=producer_identity, test_declaration=test_declaration,
            compiler_revision=revision, producer_entry=producer["entry_id"],
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context")
        if not any(item["semantic"] == target for item in artifact["callables"]):
            raise ValueError("emitted artifact lacks the requested callable")
        binding = next((item.get("test_binding") for item in artifact["callables"]
                        if item["semantic"] == target), None)
        if test_declaration is not None and not binding:
            raise ValueError("compiler omitted test binding")
        raw = json.dumps(artifact, sort_keys=True, separators=(",", ":")).encode()
        product = folder / "artifact.json"
        product.write_bytes(raw)
        admission = json.loads(subprocess.check_output(
            [vm, "admit", "--artifact", product], timeout=60))
        if admission.get("status") != "admitted" or admission["artifact_id"] != artifact["artifact_id"]:
            raise ValueError("canonical VM did not admit the emitted identity")
        with output.open("xb") as stream:
            stream.write(raw)
        return dict(artifact_id=artifact["artifact_id"], sha256=digest(raw),
                    compiler_sha256=digest(binary), closure=closure, target=target,
                    **({"test_binding": binding} if binding else {}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=ROOT / ".build/gen9/stage3.elf")
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--target", required=True, help="Fully qualified mncs:0.2:function identity")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("sources", type=Path, nargs="+", help="Dependency order, root last")
    args = parser.parse_args()
    sources = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(args.sources)]
    print(json.dumps(build(sources, args.target, args.compiler, args.vm, args.output)))


if __name__ == "__main__":
    main()
