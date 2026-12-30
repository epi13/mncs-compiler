"""Bounded transport from MNCS source to a sealed native ELF and canonical VM."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time

from native_vm_artifact import (EmitterRejection, _WireItems, artifact_bytes, artifact_digest,
                                package_native_vm_artifact, write_artifact)

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "evidence/gen9-native-20261225/receipt.json"
GEN10 = ROOT / "evidence/gen10-native/receipt.json"
GEN10_SEED = ROOT / ".build/gen10/stage3.elf"
DECIMAL = GEN10.with_name("decimal-rebuild.json")
DECIMAL_SEED = GEN10_SEED.with_name("decimal.elf")
DECIMAL_SHA256 = "d97e6ff65101e961f9d52ee7ab7b0c921ed56749cfbc13eaf8d24ec68318c6d0"
DECIMAL_RECEIPT_SHA256 = "62b75c18a45df05a4b7c2a9fd907885cd2b91dd484f51e77d09ae5973478a361"
PROVIDER_STACK = GEN10.with_name("provider-stack-rebuild.json")
PROVIDER_STACK_SEED = GEN10_SEED.with_name("provider-stack.elf")
PROVIDER_STACK_SHA256 = "1874d34d901159394f9644bbe8e7c132b135f2570df0bf54fc80fc77db3bf0de"
PROVIDER_STACK_RECEIPT_SHA256 = "3b6e25929444fb2ab8f856b645b8e47830adf6f86fe30d1d327289a76633701e"
SUBNORMAL = GEN10.with_name("subnormal-rebuild.json")
SUBNORMAL_SEED = GEN10_SEED.with_name("subnormal.elf")
SUBNORMAL_SHA256 = "7f89352986aadf453185d2645db5575d3b33c19616c2d4314073d05b0955f5fc"
SUBNORMAL_RECEIPT_SHA256 = "2ba11631397b605966d53ffd335b6b12a9ecec6b74a0c08733eb9d6d478c9cc7"
ROW_INDEX = GEN10.with_name("row-index-rebuild.json")
ROW_INDEX_SEED = GEN10_SEED.with_name("row-index.elf")
ROW_INDEX_SHA256 = "b83129128d1b6003154c8118747b358238ff3bc813baeed7f6735cf7398c13d8"
ROW_INDEX_RECEIPT_SHA256 = "c604474f084ee312bca1142efbcd275bad3c8dda7a026aa10e48793fe19ada9a"
CHECKOUT = GEN10.with_name("checkout-rebuild.json")
CHECKOUT_SEED = GEN10_SEED.with_name("checkout.elf")
CHECKOUT_SHA256 = "c4c797ec0d32fdd62114f13703a100c4503f4b2d47be540ab8f8a0aa4a603d7d"
CHECKOUT_RECEIPT_SHA256 = "079722bc17f946a1e5f962c87801484ac39d33f8c311bf9ff95fef20aba0c278"
PAGED = GEN10.with_name("paged-index-rebuild.json")
PAGED_SEED = GEN10_SEED.with_name("paged-index.elf")
PAGED_SHA256 = "deadbf9a4fcff244866feed5c5508586675cc7e900cf5eddfe713dd5f8aa204e"
PAGED_RECEIPT_SHA256 = "5af3386e0b0388c2ec79a97368b8e99cad6debc7d932d56c02bab4413f971770"
DIVMOD = GEN10.with_name("divmod-rebuild.json")
DIVMOD_SEED = GEN10_SEED.with_name("divmod.elf")
DIVMOD_SHA256 = "74539e1f056e6c5c77a741cfaff7613dc144ed9708705e4dfdd56f1e7cb35565"
DIVMOD_RECEIPT_SHA256 = "377985a0ca5b8d38854f2a7b9928fb4f2b33c809c39f321468486ef3aaf9ba46"
INTEGER = GEN10.with_name("integer-rebuild.json")
INTEGER_SEED = GEN10_SEED.with_name("integer.elf")
INTEGER_SHA256 = "3078fab7f73ba6776d16957baf6964a902cc8a3a9b5d895454e26610842d2f92"
INTEGER_RECEIPT_SHA256 = "720615d6ac211df698735b83a6aa226518e4fab1c6b9c70cf4d0ef5ce3f91eff"
TRANSPORT_TOOLS = ("project_wire", "specialization", "artifact_type", "artifact_layout", "artifact_digest", "c11_cycles", "artifact_identity", "artifact_dag", "artifact_compact", "source_inventory", "source_map", "artifact_walk", "artifact_decode", "artifact_json", "artifact_order", "artifact_schema", "artifact_symbol", "artifact_provenance", "artifact_instruction", "c11_schedule", "c11_arguments", "c11_argument_walk", "c11_integer", "c11_scalar", "c11_rule", "c11_constant", "c11_transfer", "c11_frame", "c11_declaration", "c11_register", "c11_codec_walk", "c11_driver", "c11_wire", "c11_schema", "c11_values", "c11_input", "project_input", "c11_body", "c11_render", "c11_codec_visit")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def u64(n):
    return struct.pack("<Q", n)


def sequence(raw):
    return u64(len(raw)) + raw


def project_bytes(sources, target):
    return project_snapshot(sources, target)[0]


def project_snapshot(sources, target):
    """Bind the emitted project and ordered source hashes to one native snapshot."""
    from bootstrap_gen9 import run_tool

    name = target.encode()
    if not 0 < len(name) <= 512 or not 1 <= len(sources) <= 64:
        raise ValueError("invalid target or project size")
    request = bytearray(u64(len(sources)))
    remaining = 4096
    for label, raw in sources:
        key = label.encode()
        if len(key) > 256 or len(raw) > 1048576:
            raise ValueError("invalid source size or duplicate project identity")
        count = (len(raw) + 1023) // 1024
        remaining -= count
        if remaining < 0:
            raise ValueError("project exceeds 4096 pages")
        request.extend(sequence(key) + u64(count))
        for start in range(0, len(raw), 1024):
            request.extend(sequence(raw[start:start + 1024]))
    result = run_tool("project_input", request + sequence(name))
    if result[0]:
        errors = {1: "invalid target or project size",
                  2: "invalid source size or duplicate project identity",
                  3: "project exceeds 4096 pages",
                  4: "source pages disagree with descriptors"}
        if len(result) != 2 or result[1] not in errors:
            raise ValueError("invalid project input diagnostic")
        raise ValueError(errors[result[1]])
    start = 1 + 32 * len(sources)
    if len(result) <= start:
        raise ValueError("incomplete native project input")
    return result[start:], [(label, result[1 + i * 32:33 + i * 32].hex())
                            for i, (label, _) in enumerate(sources)]


def decode(node):
    if "disc" in node and node.keys() <= {"disc", "payload"}:
        return {"$v": int(node["disc"]), "$p": node.get("payload", {})}
    return node


def read_wire(path, *, decode_record=decode):
    """Decode the private, read-only input to VM packaging in one pass."""
    empty = {"$v": 0, "$p": {}}
    values = {}

    def compact(node):
        # JSON supplies separate objects, with every tail decoded first.
        # Only the exact empty constructor starts a packed list. Never
        # append to the shared empty value or reinterpret ordinary arrays.
        if len(node) == 1:
            if node.get("disc") == 0:
                return empty
            index = node.get("value")
            if type(index) is int and 0 <= index < 4096:
                return values.setdefault(index, node)
        if len(node) == 2 and node.get("disc") == 1:
            payload = node.get("payload")
            if isinstance(payload, dict) and len(payload) == 2 and "head" in payload:
                tail = payload.get("tail")
                if tail is empty:
                    tail = _WireItems()
                if isinstance(tail, _WireItems):
                    tail.append(payload["head"])
                    return tail
        return decode_record(node)

    return json.loads(path.read_text(encoding="utf-8"), object_hook=compact)["value"]


def check_decimal_lineage(producer):
    check_rebuild(producer, "decimal", DECIMAL, DECIMAL_RECEIPT_SHA256, DECIMAL_SHA256)


def check_paged_lineage(producer):
    check_rebuild(producer, "divmod", DIVMOD, DIVMOD_RECEIPT_SHA256, DIVMOD_SHA256)
    parent = dict(elf_sha256=DIVMOD_SHA256, entry_id=producer["entry_id"])
    check_rebuild(parent, "paged-index", PAGED, PAGED_RECEIPT_SHA256, PAGED_SHA256,
                  base=DIVMOD)


def check_checkout_lineage(producer):
    check_paged_lineage(producer)
    parent = dict(elf_sha256=PAGED_SHA256, entry_id=producer["entry_id"])
    check_rebuild(parent, "checkout", CHECKOUT, CHECKOUT_RECEIPT_SHA256,
                  CHECKOUT_SHA256, base=PAGED)


def check_row_index_lineage(producer):
    check_checkout_lineage(producer)
    parent = dict(elf_sha256=CHECKOUT_SHA256, entry_id=producer["entry_id"])
    check_rebuild(parent, "row-index", ROW_INDEX, ROW_INDEX_RECEIPT_SHA256,
                  ROW_INDEX_SHA256, base=CHECKOUT)


def check_subnormal_lineage(producer):
    check_row_index_lineage(producer)
    parent = dict(elf_sha256=ROW_INDEX_SHA256, entry_id=producer["entry_id"])
    check_rebuild(parent, "subnormal", SUBNORMAL, SUBNORMAL_RECEIPT_SHA256,
                  SUBNORMAL_SHA256, base=ROW_INDEX)


def check_provider_stack_lineage(producer):
    check_subnormal_lineage(producer)
    parent = dict(elf_sha256=SUBNORMAL_SHA256, entry_id=producer["entry_id"])
    check_rebuild(parent, "provider-stack", PROVIDER_STACK, PROVIDER_STACK_RECEIPT_SHA256,
                  PROVIDER_STACK_SHA256, base=SUBNORMAL)


def check_rebuild(producer, name, path, receipt_digest, binary_digest, *, base=GEN10):
    raw = path.read_bytes()
    if digest(raw) != receipt_digest:
        raise ValueError(f"{name} rebuild receipt drift")
    proof = json.loads(raw)
    if name in ("checkout", "row-index", "subnormal", "provider-stack"):
        first, second, third = proof["stages"]
        if second != third:
            raise ValueError(f"inconsistent Gen 10 {name} successors")
    else:
        first, second = proof["stages"]
    if (proof["schema"] != f"mncs.compiler.{name}-rebuild/1"
            or proof["base"] != digest(base.read_bytes())
            or first["compiler_sha256"] != producer["elf_sha256"]
            or first["target"] != producer["entry_id"]
            or second["compiler_sha256"] != binary_digest
            or second["elf_sha256"] != binary_digest
            or any(first[k] != second[k] for k in ("target", "closure", "c_sha256", "elf_sha256"))):
        raise ValueError(f"inconsistent Gen 10 {name} lineage")


def build(sources, target, compiler, vm, output, *, producer_identity=None,
          test_declaration=None, gen10=False, retain_ssa=False):
    receipt = json.loads(RECEIPT.read_bytes())
    if not receipt["passed"] or not all(receipt["checks"].values()):
        raise ValueError("Gen 9 has no native fixed point")
    producer = receipt["builds"][2]["compiler"]
    binary = compiler.read_bytes()
    binary_digest = digest(binary)
    if compiler.absolute() == PROVIDER_STACK_SEED and binary_digest != PROVIDER_STACK_SHA256:
        raise ValueError("unrecognized Gen 10 provider stack compiler")
    if compiler.absolute() == SUBNORMAL_SEED and binary_digest != SUBNORMAL_SHA256:
        raise ValueError("unrecognized Gen 10 subnormal compiler")
    if compiler.absolute() == ROW_INDEX_SEED and binary_digest != ROW_INDEX_SHA256:
        raise ValueError("unrecognized Gen 10 row-index compiler")
    if compiler.absolute() == CHECKOUT_SEED and binary_digest != CHECKOUT_SHA256:
        raise ValueError("unrecognized Gen 10 checkout compiler")
    if compiler.absolute() == PAGED_SEED and binary_digest != PAGED_SHA256:
        raise ValueError("unrecognized Gen 10 paged-index compiler")
    if compiler.absolute() == DIVMOD_SEED and binary_digest != DIVMOD_SHA256:
        raise ValueError("unrecognized Gen 10 divmod compiler")
    if compiler.absolute() == INTEGER_SEED and binary_digest != INTEGER_SHA256:
        raise ValueError("unrecognized Gen 10 integer compiler")
    if compiler.absolute() == DECIMAL_SEED and binary_digest != DECIMAL_SHA256:
        raise ValueError("unrecognized Gen 10 decimal compiler")
    if binary_digest in (DECIMAL_SHA256, INTEGER_SHA256, DIVMOD_SHA256, PAGED_SHA256, CHECKOUT_SHA256, ROW_INDEX_SHA256, SUBNORMAL_SHA256, PROVIDER_STACK_SHA256):
        if binary_digest == PROVIDER_STACK_SHA256:
            check_provider_stack_lineage(producer)
        elif binary_digest == SUBNORMAL_SHA256:
            check_subnormal_lineage(producer)
        elif binary_digest == ROW_INDEX_SHA256:
            check_row_index_lineage(producer)
        elif binary_digest == CHECKOUT_SHA256:
            check_checkout_lineage(producer)
        elif binary_digest == PAGED_SHA256:
            check_paged_lineage(producer)
        elif binary_digest == DIVMOD_SHA256:
            check_rebuild(producer, "divmod", DIVMOD, DIVMOD_RECEIPT_SHA256, DIVMOD_SHA256)
        elif binary_digest == INTEGER_SHA256:
            check_rebuild(producer, "integer", INTEGER, INTEGER_RECEIPT_SHA256, INTEGER_SHA256)
        else:
            check_decimal_lineage(producer)
        # Use the exact executable identity, never the unmodified revision.
        revision = None
        producer_identity = "sha256:" + binary_digest
    elif gen10 or compiler.resolve() == GEN10_SEED:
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
    return _compile_snapshot(sources, target, binary, vm, output, producer["entry_id"],
                             producer_identity, revision, test_declaration, retain_ssa=retain_ssa)


def _run_compiler(exe, request, result, timeout):
    """Optionally serialize just the native producer across independent builds."""
    command = [exe, request, result]
    slot = os.environ.get("MNCS_BOOTSTRAP_SLOT")
    if slot is None:
        subprocess.run(command, check=True, timeout=timeout)
        return
    if not os.path.isabs(slot) or not sys.platform.startswith("linux"):
        raise ValueError("MNCS_BOOTSTRAP_SLOT requires an absolute Linux path")
    import fcntl

    fd = os.open(slot, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size:
            raise ValueError("MNCS_BOOTSTRAP_SLOT requires an empty regular file")
        deadline = time.monotonic() + (600 if timeout is None else timeout)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("timed out waiting for MNCS_BOOTSTRAP_SLOT")
                time.sleep(min(0.05, remaining))
        # The child shares the lock until it exits, even if the driver dies.
        # Close rather than unlock so another live holder keeps the lease.
        subprocess.run(command, check=True, timeout=timeout, pass_fds=(fd,))
    finally:
        os.close(fd)


def _compile_snapshot(sources, target, binary, vm, output, entry, producer_identity,
                      revision=None, test_declaration=None, *, compile_timeout=180,
                      admission_timeout=60, retain_ssa=False):
    """Compile already authenticated bytes and publish only the admitted artifact."""
    if test_declaration is not None and test_declaration["callable"] != target:
        raise ValueError("test declaration and target differ")
    payload, closure = project_snapshot(sources, target)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = folder / "compiler"
        exe.write_bytes(binary)
        exe.chmod(0o500)
        request, result = folder / "input", folder / "result"
        request.write_bytes(payload)
        _run_compiler(exe, request, result, compile_timeout)
        wire = read_wire(result)
        artifact = package_native_vm_artifact(
            wire, sources[-1][1], retain_ssa=retain_ssa, allow_multi_module=True, closure_source_digests=closure,
            producer_identity=producer_identity, test_declaration=test_declaration,
            compiler_revision=revision, producer_entry=entry,
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context")
        del wire
        if retain_ssa:
            artifact, module = artifact
        if not any(item["semantic"] == target for item in artifact["callables"]):
            raise ValueError("emitted artifact lacks the requested callable")
        binding = next((item.get("test_binding") for item in artifact["callables"]
                        if item["semantic"] == target), None)
        if test_declaration is not None and not binding:
            raise ValueError("compiler omitted test binding")
        identity = artifact["artifact_id"]
        fingerprint = artifact["source"]["selected_ssa_fingerprint"] if retain_ssa else None
        product = folder / "artifact.json"
        checksum = hashlib.sha256()
        with product.open("xb") as staged:
            def write_page(page):
                staged.write(page)
                checksum.update(page)

            write_artifact(artifact, write_page, sort_keys=True)
        del artifact
        admission = json.loads(subprocess.check_output(
            [vm, "admit", "--artifact", product], timeout=admission_timeout))
        if admission.get("status") != "admitted" or admission["artifact_id"] != identity:
            raise ValueError("canonical VM did not admit the emitted identity")
        if retain_ssa and artifact_digest(module) != fingerprint:
            raise ValueError("retained SSA differs from admitted fingerprint")
        with product.open("rb") as source:
            if hashlib.file_digest(source, "sha256").digest() != checksum.digest():
                raise ValueError("staged artifact changed during admission")
            source.seek(0)
            with output.open("xb") as stream:
                shutil.copyfileobj(source, stream)
        receipt = dict(artifact_id=identity, sha256=checksum.hexdigest(),
                       compiler_sha256=digest(binary), closure=closure, target=target,
                       **({"test_binding": binding} if binding else {}))
        return (receipt, module) if retain_ssa else receipt


def direct_comparison(preceding, span):
    """Extract explicit parameter annotations, never infer expression types."""
    name = r"[A-Za-z_][A-Za-z_0-9]*"
    comparison = re.fullmatch(rf"({name})\s*(==|!=)\s*({name})", span)
    if not comparison:
        return None
    # Only the first statement can refer directly to parameters without
    # tracking local bindings. Stay within the already disclosed excerpt.
    header = re.search(
        rf"(?m)^[ \t]*fn\s+{name}\s*\(([^()]*)\)\s*->\s*"
        rf"\(\s*{name}\s*:\s*bool\s*\)\s*\{{\s*return\s+\Z", preceding)
    if not header:
        return None
    types = {}
    for parameter in header[1].split(","):
        declaration = re.fullmatch(
            rf"\s*({name})\s*:\s*({name}|\[\s*{name}\s*;\s*(?:up_to\s+)?[0-9]+\s*\])\s*",
            parameter)
        if not declaration or declaration[1] in types:
            return None
        types[declaration[1]] = declaration[2]
    left, operator, right = comparison.groups()
    if left not in types or right not in types:
        return None
    return dict(operator=operator, operands=[
        dict(name=operand, declared_type=types[operand]) for operand in (left, right)])


def rejection_context(sources, detail):
    """Display bounded source evidence only when the span has one possible owner."""
    if len(sources) != 1 or not isinstance(detail, dict):
        return None
    source = sources[0][1]
    start, end = detail.get("source_start"), detail.get("source_end")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source):
        return None
    line_start = source.rfind(b"\n", 0, start) + 1
    # Include at most two preceding lines (often a parameter declaration).
    before = source[max(0, start - 512):start].rsplit(b"\n", 3)[-3:]
    try:
        context = dict(line=source.count(b"\n", 0, start) + 1,
                       byte_column=start - line_start + 1,
                       preceding=b"\n".join(before).decode(errors="replace"),
                       span=source[start:min(end, start + 256)].decode(),
                       truncated=end - start > 256)
        if not context["truncated"]:
            comparison = direct_comparison(context["preceding"], context["span"])
            if comparison:
                context["comparison"] = comparison
        return context
    except UnicodeDecodeError:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=ROOT / ".build/gen9/stage3.elf")
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--target", required=True, help="Fully qualified mncs:0.2:function identity")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("sources", type=Path, nargs="+", help="Dependency order, root last")
    parser.add_argument("--source-context", action="store_true",
                        help="Show local source excerpts on single-file emitter rejection")
    args = parser.parse_args()
    sources = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(args.sources)]
    try:
        result = build(sources, args.target, args.compiler, args.vm, args.output)
    except EmitterRejection as exc:
        print(exc, file=sys.stderr)
        if args.source_context:
            context = rejection_context(sources, exc.detail)
            if context:
                print(json.dumps(context, ensure_ascii=True), file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
