"""Reconstruct native Gen-10 successors from their pinned source closures."""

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


def indexed_sources(sources):
    """Overlay only the nominal table and its two SSA readers on divmod."""
    updated = []
    for label, data in sources:
        if label == "05_decl.mncs":
            current = (gen9.ROOT / "src/compiler/decl.mncs").read_bytes()
            start, end = b"record NB64 {", b"record NB64Rev {"
            data = data[:data.index(start)] + current[current.index(start):current.index(end)] + data[data.index(end):]
        if label == "07_ssa.mncs":
            current = (gen9.ROOT / "src/compiler/ssa.mncs").read_bytes()
            for var in (b"st", b"vctx"):
                old = var + b".nom_index.buckets[start % 64]"
                new = b"decl.nb64_get(" + var + b".nom_index, start % 64)"
                if data.count(old) != 1 or current.count(new) != 1:
                    raise ValueError("nominal reader drift")
                data = data.replace(old, new)
        updated.append((label, data))
    return updated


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


def self_inputs(seed, vm, std, checkout=False):
    """Bind the installed producer and every source before any compilation."""
    producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
    identity = gen9.digest(seed.read_bytes())
    if identity == gen9.CHECKOUT_SHA256:
        gen9.check_checkout_lineage(producer)
        proof = json.loads(gen9.CHECKOUT.read_bytes())
    elif identity == gen9.PAGED_SHA256:
        gen9.check_paged_lineage(producer)
        proof = json.loads(gen9.PAGED.read_bytes())
    elif identity == gen9.DIVMOD_SHA256:
        gen9.check_rebuild(producer, "divmod", gen9.DIVMOD,
                           gen9.DIVMOD_RECEIPT_SHA256, gen9.DIVMOD_SHA256)
        proof = json.loads(gen9.DIVMOD.read_bytes())
    else:
        raise ValueError("expected pinned Gen 10 producer")
    expected = proof["stages"][1]
    if gen9.digest(vm.read_bytes()) != proof["vm_sha256"]:
        raise ValueError("expected pinned VM")
    if checkout or identity == gen9.CHECKOUT_SHA256:
        if checkout and identity != gen9.PAGED_SHA256:
            raise ValueError("checkout construction requires the paged-index parent")
        # Only the ordered ABI labels come from the pinned receipt. Freeze
        # the live source bytes once for every generation of this run.
        labels = [label for label, _ in expected["closure"]]
        sources = [(label, ((std if i < 3 else gen9.ROOT / "src/compiler")
                            / label[3:]).read_bytes())
                   for i, label in enumerate(labels[:-1])]
        sources.append((labels[-1], (gen9.ROOT / "bootstrap" / labels[-1]).read_bytes()))
        if not checkout and [[k, gen9.digest(v)] for k, v in sources] != expected["closure"]:
            raise ValueError("Gen 10 checkout self-rebuild source drift")
        return proof, sources, expected
    sources = sources_for(json.loads(gen9.GEN10.read_bytes()), std, divmod=True)
    if identity == gen9.PAGED_SHA256:
        sources = indexed_sources(sources)
    if [[name, gen9.digest(raw)] for name, raw in sources] != expected["closure"]:
        raise ValueError("Gen 10 self-rebuild source drift")
    return proof, sources, expected


def rebuild(seed, vm, std, work, integer=False, divmod=False, self_rebuild=False, paged_index=False, checkout=False):
    base = gen9.GEN10
    if self_rebuild or paged_index or checkout:
        proof, sources, expected = self_inputs(seed, vm, std, checkout)
        entry = expected["target"]
        base = gen9.DIVMOD
        schema = "mncs.compiler.divmod-self-rebuild/1"
        if expected["elf_sha256"] == gen9.CHECKOUT_SHA256:
            if paged_index:
                raise ValueError("paged-index construction requires the divmod parent")
            base = gen9.CHECKOUT
            schema = "mncs.compiler.checkout-self-rebuild/1"
        elif expected["elf_sha256"] == gen9.PAGED_SHA256:
            if paged_index:
                raise ValueError("paged-index construction requires the divmod parent")
            base = gen9.PAGED
            schema = "mncs.compiler.paged-index-self-rebuild/1"
            if checkout:
                schema = "mncs.compiler.checkout-rebuild/1"
        elif paged_index:
            sources = indexed_sources(sources)
            schema = "mncs.compiler.paged-index-rebuild/1"
    else:
        proof = json.loads(gen9.GEN10.read_bytes())
        if (
            gen9.digest(seed.read_bytes()) != proof["parent_sha256"]
            or gen9.digest(vm.read_bytes()) != proof["vm_sha256"]
        ):
            raise ValueError("expected pinned Gen 9 and VM")
        sources = sources_for(proof, std, integer, divmod)
        entry = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]["entry_id"]
        variant = "divmod" if divmod else "integer" if integer else "decimal"
        schema = f"mncs.compiler.{variant}-rebuild/1"
    work.mkdir(parents=True, exist_ok=False)
    stages = []
    names = ["first", "second", "third"] if checkout else ["first", "second"]
    for index, name in enumerate(names):
        folder = work / name
        folder.mkdir()
        if (paged_index or checkout) and name == "first":
            result = gen9.build(sources, entry, seed, vm, folder / "compiler.json", gen10=True)
        elif self_rebuild:
            compiler = seed if name == "first" else work / "first/stage3.elf"
            result = gen9.build(sources, entry, compiler, vm, folder / "compiler.json", gen10=True)
            if json.loads(json.dumps(result)) != {k: expected[k] for k in result}:
                raise ValueError("Gen 10 self-rebuild artifact drift")
        elif name == "first":
            result = gen9.build(sources, entry, seed, vm, folder / "compiler.json")
        else:
            result = build_child(
                work / names[index - 1] / "stage3.elf", sources, entry, vm, folder, stages[-1]["elf_sha256"]
            )
        print(name, "admitted", result["artifact_id"], flush=True)
        result.update(emit(folder, entry))
        if self_rebuild and json.loads(json.dumps(result)) != expected:
            raise ValueError("Gen 10 self-rebuild output drift")
        (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
        print(name, result["elf_sha256"], flush=True)
        stages.append(result)
    for key in ("closure", "target", "c_sha256", "elf_sha256"):
        if stages[0][key] != stages[1][key]:
            raise ValueError("fixed point mismatch: " + key)
    if checkout and stages[1] != stages[2]:
        raise ValueError("successor receipt mismatch")
    receipt = dict(
        schema=schema,
        base=gen9.digest(base.read_bytes()),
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
    variants.add_argument("--self-rebuild", action="store_true")
    variants.add_argument("--paged-index", action="store_true")
    variants.add_argument("--checkout", action="store_true",
                          help="compile current sources and compare two successive rebuilds")
    variants.add_argument("--transport", action="store_true",
                          help="reproduce the native helper set from checked MNCS sources")
    args = vars(parser.parse_args())
    if args.pop("transport"):
        from bootstrap_gen9 import renew_transport
        renew_transport(args["seed"], args["vm"], args["std"], args["work"])
    else:
        rebuild(**args)
