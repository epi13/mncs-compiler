"""Build the experimental Gen-10 MNCSVM01 serializer from its pinned parent."""
import argparse
from contextlib import contextmanager, nullcontext, redirect_stdout
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import sys

from bootstrap_gen9 import use_transport
import gen9
import mncs_c11_backend as c11

ROOT = Path(__file__).resolve().parents[1]
TARGET = "mncs:0.2:function:mncs.compiler.full_image.v1::compile_image"


SOURCE_TARGET = "mncs:0.2:function:mncs.compiler.source_image.v1::compile_sources"


def closure(std, sources=False):
    labels = [s["source_id"] for s in json.loads(gen9.GEN10.read_bytes())["sources"]]
    src = ROOT / "src/compiler"
    files = [(label, ((std if i < 3 else src) / label[3:]).read_bytes())
             for i, label in enumerate(labels[:-1])]
    for name, base in [("10_encoding.mncs", std), ("10_sha256.mncs", std),
                       ("11_image_fields.mncs", src), ("12_full_image.mncs", src)]:
        files.append((name, (base / name[3:]).read_bytes()))
    if sources:
        for name in ("13_artifact_digest.mncs", "14_project_wire.mncs", "15_source_image.mncs"):
            files.append((name, (src / name[3:]).read_bytes()))
        from bootstrap_sources import apply_delta
        files = apply_delta(files, (ROOT / "bootstrap/gen10/stream-intent.patch").read_bytes())
        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-literals.patch").read_bytes())
        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-slots.patch").read_bytes())
        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-frame.patch").read_bytes())
        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-fields.patch").read_bytes())
    return files


PROJECT_TARGET = "mncs:0.2:function:mncs.compiler.native_source.v1::construct_project"
EMITTER_TARGET = "mncs:0.2:function:mncs.compiler.native_image.v1::emit"


def emitter_closure(std, vm_repo):
    modules = [
        (std, ("10_encoding", "10_sha256", "21_application")),
        (ROOT / "src/compiler", ("23_scalar_ops", "24_elf64_leaf")),
        (vm_repo / "src/vm", ("25_types", "26_bytecode", "27_dag", "28_loader")),
        (ROOT / "tools/native_image", ("29_emit",)),
    ]
    return [(label + ".mncs", (base / (label[3:] + ".mncs")).read_bytes())
            for base, labels in modules for label in labels]


def project_closure(std, vm_repo, binary64=False):
    files = closure(std, True)
    # Encoding and SHA-256 are shared by the compiler and VM.
    extras = emitter_closure(std, vm_repo)[2:]
    if binary64:
        base = ROOT / "tools/native_image"
        return files + extras + [(label, (base / label[3:]).read_bytes())
                                 for label in ("30_binary64.mncs", "31_binary64_source.mncs")]
    extras.insert(1, ("22_hex.mncs", (std / "hex.mncs").read_bytes()))
    return files + extras + [("30_source.mncs", (ROOT / "tools/native_image/source.mncs").read_bytes())]


def source_adapter_closure(std):
    # The standalone constructor and binary64 receipts retain their own
    # historical serializer. Only the general FILES adapter uses this pass.
    from bootstrap_sources import apply_delta
    return apply_delta(closure(std, True), (ROOT / "bootstrap/gen10/compact-blocks.patch").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "stdlib", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument("--archive-parents", action="store_true", help="derive parents privately from pinned archives and renew all helpers")
    transport.add_argument("--source-parents", type=Path, help="renew all helpers from 11 verified parents in a private directory")
    transport.add_argument("--transport", type=Path, help="require a complete verified source-built helper directory")
    parser.add_argument("--vm", type=Path, help="artifact admission runner for native builds")
    parser.add_argument("--cc", default="gcc")
    parser.add_argument("--raw", action="store_true", help="write the sealed bytes directly")
    parser.add_argument("--export-c", type=Path, help="retain the admitted translation unit for offline rebuilding")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sources", action="store_true", help="construct the snapshot from file descriptors and pages")
    mode.add_argument("--native-emitter", type=Path, metavar="VM_REPO",
                      help="build the scalar image-to-ELF stage")
    mode.add_argument("--native-project", type=Path, metavar="VM_REPO",
                      help="build the combined MNCS project-to-ELF constructor")
    parser.add_argument("--prove-ranges", action="store_true", help="prove unsigned arithmetic and index bounds across forward branches")
    parser.add_argument("--binary64", action="store_true", help="emit homogeneous binary64 filters")
    parser.add_argument("--predicate", action="store_true",
                        help="require a Boolean entry result for the native emitter")
    parser.add_argument("--check-project", action="store_true",
                        help="verify the full project through native SSA emission only")
    args = parser.parse_args()
    if args.binary64 and (not (args.native_emitter or args.sources or args.native_project) or args.prove_ranges or args.predicate):
        parser.error("--binary64 requires --sources, --native-emitter or --native-project and excludes other profiles")
    if args.prove_ranges and (args.predicate or not (args.native_project or args.native_emitter)):
        parser.error("--prove-ranges requires a u64 native project or emitter")
    if args.predicate and not args.native_emitter:
        parser.error("--predicate requires --native-emitter")
    if args.archive_parents and not args.vm:
        parser.error("--archive-parents requires --vm for helper admission")
    if args.source_parents is not None and not args.vm:
        parser.error("--source-parents requires --vm for helper admission")
    if args.check_project:
        if not args.native_project or args.export_c or args.raw:
            parser.error("--check-project requires --native-project and excludes --export-c and --raw")
    elif not args.vm:
        parser.error("--vm is required for artifact admission")
    if (args.native_project or args.native_emitter) and not (args.raw or args.check_project):
        parser.error("native stages require --raw")
    if args.native_project:
        target = ("mncs:0.2:function:mncs.compiler.binary64_source.v1::construct_project"
                  if args.binary64 else PROJECT_TARGET)
        files = project_closure(args.stdlib, args.native_project, args.binary64)
    elif args.native_emitter:
        target, files = EMITTER_TARGET, emitter_closure(args.stdlib, args.native_emitter)
        if args.binary64:
            files.append(("30_binary64.mncs", (ROOT / "tools/native_image/binary64.mncs").read_bytes()))
            target = "mncs:0.2:function:mncs.compiler.binary64.v1::emit"
        if args.predicate:
            target = EMITTER_TARGET + "_predicate"
    else:
        target = SOURCE_TARGET if args.sources else TARGET
        if args.binary64:
            target = SOURCE_TARGET.replace("::compile_sources", "::compile_binary64")
        if args.sources and not args.binary64:
            files = source_adapter_closure(args.stdlib)
        else:
            files = closure(args.stdlib, args.sources)
    if args.prove_ranges:
        target += "_proven"
    parent = json.loads((ROOT / "evidence/gen10-native/session-20261227.json").read_bytes())
    expected = parent["self_rebuild"]["sha256"]["candidate.elf"]
    binary = args.compiler.read_bytes()
    if gen9.digest(binary) == gen9.PROVIDER_STACK_SHA256:
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_provider_stack_lineage(producer)
        expected = gen9.PROVIDER_STACK_SHA256
    elif gen9.digest(binary) == gen9.SUBNORMAL_SHA256:
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_subnormal_lineage(producer)
        expected = gen9.SUBNORMAL_SHA256
    elif gen9.digest(binary) == gen9.ROW_INDEX_SHA256:
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_row_index_lineage(producer)
        expected = gen9.ROW_INDEX_SHA256
    elif gen9.digest(binary) == gen9.CHECKOUT_SHA256:
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_checkout_lineage(producer)
        expected = gen9.CHECKOUT_SHA256
    elif gen9.digest(binary) == gen9.PAGED_SHA256:
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_paged_lineage(producer)
        expected = gen9.PAGED_SHA256
    elif gen9.digest(binary) != expected:
        parser.error("compiler does not match the verified session parent")
    with image_transport(args), tempfile.TemporaryDirectory() as tmp:
        optimizer = None
        if args.native_project and not args.check_project:
            helper = Path(tmp) / "mask"
            stage = argparse.Namespace(**vars(args))
            stage.output, stage.export_c, stage.native_project = helper, None, None
            source = (ROOT / "src/compiler/parameter_liveness.mncs").read_bytes()
            receipt = build(stage, [("00_parameter_liveness.mncs", source)],
                            "mncs:0.2:function:mncs.compiler.parameter_liveness.v1::mask",
                            binary, expected)
            subprocess.run([sys.executable, "-B", ROOT / "tools/check_parameter_transport.py",
                            helper], check=True)
            optimizer = helper, receipt
        report = build(args, files, target, binary, expected, optimizer)
        if report:
            print(json.dumps(report))


@contextmanager
def image_transport(args):
    if args.source_parents is None and not args.archive_parents:
        with use_transport(args.transport):
            yield
        return

    from bootstrap_gen9 import SOURCE_PARENTS, archive_parents, renew_transport

    with tempfile.TemporaryDirectory() as tmp:
        helpers = Path(tmp) / "helpers"
        # Keep stdout reserved for the application build receipt.
        parents = archive_parents(SOURCE_PARENTS) if args.archive_parents else nullcontext(args.source_parents)
        with redirect_stdout(sys.stderr), parents as directory:
            renew_transport(args.compiler, args.vm, ROOT / "bootstrap/stdlib", helpers,
                            source_transport=True, parent_directory=directory)
        with use_transport(helpers):
            yield


def decode_image_record(node):
    """Keep fixed-width identifier and text buffers compact during SSA admission."""
    if ("bytes" in node and "len" in node and node.keys() <= {"bytes", "len", "valid"}
            and isinstance(node["bytes"], list)):
        node["bytes"] = bytes(node["bytes"])
    return gen9.decode(node)


def transfer_digest(path, destination=None):
    """Hash a private build product while optionally exporting it exclusively."""
    checksum = hashlib.sha256()
    with path.open("rb") as source, (
        destination.open("xb") if destination is not None else nullcontext()
    ) as output:
        while chunk := source.read(128 * 1024):
            checksum.update(chunk)
            if output is not None and output.write(chunk) != len(chunk):
                raise OSError("short build product write")
    return checksum.hexdigest()


def build(args, files, target, binary, expected, optimizer=None):
    request, hashes = gen9.project_snapshot(files, target)
    entry = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]["entry_id"]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        exe, wire, source = work / "parent", work / "wire", work / "source"
        exe.write_bytes(binary)
        exe.chmod(0o500)
        source.write_bytes(request)
        subprocess.run([exe, source, wire], check=True)
        value = json.loads(wire.read_bytes(), object_hook=decode_image_record)["value"]
        if not value["ok"]:
            error = value["error_detail"]
            name = error["callable"]
            detail = (value["error_code"], error["phase"], error["source_start"],
                      error["source_end"], bytes(name["bytes"][:name["len"]]))
            raise ValueError(f"compiler refused serializer: {detail}")
        if args.check_project:
            counts = {key: value[key] for key in ("function_count", "block_count", "instruction_count",
                                                  "record_type_count", "finite_type_count")}
            if not all(counts[key] > 0 for key in ("function_count", "block_count", "instruction_count")):
                raise ValueError("empty project emission")
            report = dict(target=target, parent=expected, closure=hashes, counts=counts,
                          stage="native-ssa", wire_sha256=transfer_digest(wire))
            with args.output.open("x") as stream:
                print(json.dumps(report, indent=2), file=stream)
            print(json.dumps(counts))
            return
        extra = {}
        if optimizer:
            from parameter_transport import project_parameters
            helper, receipt = optimizer
            removed = project_parameters(value, helper, work / "edges")
            extra.update(parameter_liveness=receipt, removed_parameters=removed)
        product = gen9.package_native_vm_artifact(
            value, files[-1][1], allow_multi_module=True, closure_source_digests=hashes,
            producer_identity="sha256:" + expected, producer_entry=entry,
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context")
        del value
        artifact = work / "image.json"
        with artifact.open("xb") as stream:
            gen9.write_artifact(product, stream.write, sort_keys=True)
        admission = json.loads(subprocess.check_output([args.vm, "admit", "--artifact", artifact]))
        if admission["status"] != "admitted" or admission["artifact_id"] != product["artifact_id"]:
            raise ValueError("serializer identity was not admitted")
        emitter = c11.C11Emitter(c11.decode_dag_ssa_module(product), bootstrap_compat=True, seed_name="full")
        artifact_id = product["artifact_id"]
        del product
        code = work / "full.c"
        code.write_text(emitter.emit_runtime_binary(target, raw_bytes=args.raw))
        del emitter
        translation_unit = transfer_digest(code, args.export_c)
        native = work / "full"
        subprocess.run([args.cc, "-std=c11", "-O1", code, "-o", native, "-lm"], check=True)
        native_digest = transfer_digest(native, args.output)
        args.output.chmod(0o700)
        return dict(**extra, artifact=artifact_id, sha256=native_digest,
                              parent=expected, closure=hashes, cc=args.cc, raw=args.raw, target=target,
                              translation_unit=translation_unit)


if __name__ == "__main__":
    main()
