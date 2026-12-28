"""Reproduce the binary64 parser correction on the archived Gen-10 closure."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import gen9
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module


def sources_for(proof, std, integer=False, divmod=False):
    integer = integer or divmod
    sources = []
    for index, row in enumerate(proof["sources"]):
        label = row["source_id"]
        path = (
            "bootstrap/" + label
            if index == len(proof["sources"]) - 1
            else "src/compiler/" + label[3:]
        )
        data = (
            (std / label[3:]).read_bytes()
            if index < 3
            else subprocess.check_output(
                ["git", "show", proof["revision"] + ":" + path], cwd=gen9.ROOT
            )
        )
        if gen9.digest(data) != row["sha256"]:
            raise ValueError("source drift: " + label)
        if label == "04_decl_lex.mncs":
            old = b"select(is_neg_exp, neg_exp10 as u64, exp10 as u64)"
            fixed = b"select(is_neg_exp, neg_exp10, exp10) as u64"
            if data.count(old) != 1 or fixed not in (gen9.ROOT / path).read_bytes():
                raise ValueError("decimal correction drift")
            data = data.replace(old, fixed)
            if divmod:
                current = (gen9.ROOT / path).read_bytes()
                start, end = b"fn is_threaded(", b"fn nonzero_val("
                if any(blob.count(marker) != 1 for blob in (current, data) for marker in (start, end)):
                    raise ValueError("literal dividend inference drift")
                data = data[:data.index(start)] + current[current.index(start):current.index(end)] + data[data.index(end):]
        if integer and label == "05_decl.mncs":
            current = (gen9.ROOT / path).read_bytes().splitlines()
            for marker in (
                b"    let negative: u64 = negative_payload(parsed.value);",
                b"        let node: Expr = Expr.Integer { start: tok.start,",
                b"    iterate i up_to 1024 carrying d: dlex.IntAcc",
            ):
                indices = [i for i, line in enumerate(current) if line.startswith(marker)]
                if len(indices) != 1 or data.count(marker) != 1:
                    raise ValueError("integer correction drift")
                guard = current[indices[0] - 1]
                if not guard.lstrip().startswith(b"if "):
                    raise ValueError("missing integer guard")
                data = data.replace(marker, guard + b"\n" + marker)
        if integer and label == "05_decl_prove.mncs":
            current = (gen9.ROOT / path).read_bytes()
            start, end = b"fn finish_int<", b"fn finish_int_f64<"
            data = data[:data.index(start)] + current[current.index(start):current.index(end)] + data[data.index(end):]
        sources.append((label, data))
    return sources


def build_child(exe, sources, entry, vm, folder, expected):
    # The first child is local to this rebuild. Never register an arbitrary
    # executable as a seed in order to compile the second stage.
    data = exe.read_bytes()
    if gen9.digest(data) != expected:
        raise ValueError("first child changed")
    request, closure = gen9.project_snapshot(sources, entry)
    with tempfile.TemporaryDirectory() as t:
        binary = Path(t) / "child"
        binary.write_bytes(data)
        binary.chmod(0o500)
        req = Path(t) / "request"
        req.write_bytes(request)
        wire = Path(t) / "wire"
        subprocess.run([binary, req, wire], check=True, timeout=300)
        result = json.loads(wire.read_bytes(), object_hook=gen9.decode)["value"]
    product = gen9.package_native_vm_artifact(
        result,
        sources[-1][1],
        allow_multi_module=True,
        closure_source_digests=closure,
        producer_identity="sha256:" + expected,
        producer_entry=entry,
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
    )
    path = folder / "compiler.json"
    raw = gen9.artifact_bytes(product, sort_keys=True)
    path.write_bytes(raw)
    admission = json.loads(subprocess.check_output([vm, "admit", "--artifact", path], timeout=120))
    if (
        admission.get("status") != "admitted"
        or admission.get("artifact_id") != product["artifact_id"]
    ):
        raise ValueError("child artifact admission failed")
    return dict(
        artifact_id=product["artifact_id"],
        sha256=gen9.digest(raw),
        compiler_sha256=expected,
        closure=closure,
        target=entry,
    )


def emit(folder, entry):
    artifact = json.loads((folder / "compiler.json").read_bytes())
    emitter = C11Emitter(decode_dag_ssa_module(artifact), bootstrap_compat=True)
    c = folder / "stage3.c"
    c.write_text(emitter.emit_runtime_binary(entry))
    exe = folder / "stage3.elf"
    subprocess.run(
        [
            "gcc",
            "-std=c11",
            "-O1",
            "-Wall",
            "-Wextra",
            "-Wno-unused-function",
            "-Werror",
            c,
            "-o",
            exe,
            "-lm",
        ],
        check=True,
        timeout=360,
    )
    return dict(c_sha256=gen9.digest(c.read_bytes()), elf_sha256=gen9.digest(exe.read_bytes()))


def rebuild(seed, vm, std, work, integer=False, divmod=False):
    proof = json.loads(gen9.GEN10.read_bytes())
    if (
        gen9.digest(seed.read_bytes()) != proof["parent_sha256"]
        or gen9.digest(vm.read_bytes()) != proof["vm_sha256"]
    ):
        raise ValueError("expected pinned Gen 9 and VM")
    sources = sources_for(proof, std, integer, divmod)
    entry = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]["entry_id"]
    work.mkdir(parents=True, exist_ok=False)
    stages = []
    for name in ["first", "second"]:
        folder = work / name
        folder.mkdir()
        if name == "first":
            result = gen9.build(sources, entry, seed, vm, folder / "compiler.json")
        else:
            result = build_child(
                work / "first/stage3.elf", sources, entry, vm, folder, stages[0]["elf_sha256"]
            )
        print(name, "admitted", result["artifact_id"], flush=True)
        result.update(emit(folder, entry))
        (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
        print(name, result["elf_sha256"], flush=True)
        stages.append(result)
    for key in ("closure", "target", "c_sha256", "elf_sha256"):
        if stages[0][key] != stages[1][key]:
            raise ValueError("fixed point mismatch: " + key)
    receipt = dict(
        schema="mncs.compiler.divmod-rebuild/1" if divmod else (
            "mncs.compiler.integer-rebuild/1" if integer else "mncs.compiler.decimal-rebuild/1"
        ),
        base=gen9.digest(gen9.GEN10.read_bytes()),
        vm_sha256=proof["vm_sha256"],
        gcc=subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0],
        stages=stages,
    )
    (work / "proof.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("seed", "vm", "std", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--integer", action="store_true")
    variants.add_argument("--divmod", action="store_true")
    rebuild(**vars(parser.parse_args()))
