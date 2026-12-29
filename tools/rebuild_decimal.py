"""Reconstruct native Gen-10 successors from their pinned source closures."""

import argparse
import json
from pathlib import Path
import subprocess

import gen9
import bootstrap_sources
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module


def sources_for(proof, std, integer=False, divmod=False):
    integer = integer or divmod
    sources = []
    for label, data in bootstrap_sources.historical(proof, std, gen10=True):
        path = "src/compiler/" + label[3:]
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
    # A locally built child is not a globally trusted seed. Compile the
    # same bytes whose digest was recorded at the end of the previous stage.
    data = exe.read_bytes()
    if gen9.digest(data) != expected:
        raise ValueError("rebuild child changed")
    return gen9._compile_snapshot(
        sources, entry, data, vm, folder / "compiler.json", entry,
        "sha256:" + expected, compile_timeout=300, admission_timeout=120,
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
    if identity == gen9.PROVIDER_STACK_SHA256:
        gen9.check_provider_stack_lineage(producer)
        proof = json.loads(gen9.PROVIDER_STACK.read_bytes())
    elif identity == gen9.SUBNORMAL_SHA256:
        gen9.check_subnormal_lineage(producer)
        proof = json.loads(gen9.SUBNORMAL.read_bytes())
    elif identity == gen9.ROW_INDEX_SHA256:
        gen9.check_row_index_lineage(producer)
        proof = json.loads(gen9.ROW_INDEX.read_bytes())
    elif identity == gen9.CHECKOUT_SHA256:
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
    if checkout or identity in (gen9.CHECKOUT_SHA256, gen9.ROW_INDEX_SHA256, gen9.SUBNORMAL_SHA256, gen9.PROVIDER_STACK_SHA256):
        if checkout and identity != gen9.PAGED_SHA256:
            raise ValueError("checkout construction requires the paged-index parent")
        # Only the ordered ABI labels come from the pinned receipt. Freeze
        # the live source bytes once for every generation of this run.
        labels = [label for label, _ in expected["closure"]]
        sources = [(label, ((std if i < 3 else gen9.ROOT / "src/compiler")
                            / label[3:]).read_bytes())
                   for i, label in enumerate(labels[:-1])]
        sources.append((labels[-1], (gen9.ROOT / "bootstrap" / labels[-1]).read_bytes()))
        if identity in (gen9.ROW_INDEX_SHA256, gen9.SUBNORMAL_SHA256, gen9.PROVIDER_STACK_SHA256):
            sources = row_index_sources(sources)
        if identity in (gen9.SUBNORMAL_SHA256, gen9.PROVIDER_STACK_SHA256):
            sources = subnormal_sources(sources)
        if identity == gen9.PROVIDER_STACK_SHA256:
            sources = provider_stack_sources(sources)
        if not checkout and [[k, gen9.digest(v)] for k, v in sources] != expected["closure"]:
            raise ValueError("Gen 10 checkout self-rebuild source drift")
        return proof, sources, expected
    sources = sources_for(json.loads(gen9.GEN10.read_bytes()), std, divmod=True)
    if identity == gen9.PAGED_SHA256:
        sources = indexed_sources(sources)
    if [[name, gen9.digest(raw)] for name, raw in sources] != expected["closure"]:
        raise ValueError("Gen 10 self-rebuild source drift")
    return proof, sources, expected


def row_index_sources(sources):
    """Keep the verified checkout reproducible while building its successor."""
    parent = json.loads(gen9.CHECKOUT.read_bytes())["stages"][1]["closure"]
    if [[label, gen9.digest(data)] for label, data in sources] != parent:
        raise ValueError("row-index parent source drift")
    fragment = (gen9.ROOT / "bootstrap/nominal_rows.mncs.inc").read_bytes()
    result = []
    for label, data in sources:
        if label == "05_decl.mncs":
            start = data.index(b"record NB64Build")
            end = data.index(b"fn nominal_identity_at_ctx", start)
            data = data[:start] + fragment + data[end:]
            if gen9.digest(data) != "033930f27a62081b1f629dcdb23056d28f4c8c6d727ce3bf6f771d687bc6a0cd":
                raise ValueError("row-index successor source drift")
        result.append((label, data))
    return result


def subnormal_sources(sources):
    """Preserve the historical lexer bytes for all earlier seed replays."""
    anchor = b"        if shift_i >= 64 {"
    fragment = (gen9.ROOT / "bootstrap/subnormal.mncs.inc").read_bytes()
    if sum(raw.count(anchor) for name, raw in sources if name.endswith("decl_lex.mncs")) != 1:
        raise ValueError("expected one binary64 underflow boundary")
    if any(fragment in raw for name, raw in sources if name.endswith("decl_lex.mncs")):
        raise ValueError("subnormal fragment already applied")
    return [(name, raw.replace(anchor, fragment + anchor)
             if name.endswith("decl_lex.mncs") else raw) for name, raw in sources]


def binary32_sources(sources):
    """Apply the typed scalar extension only to the verified subnormal closure."""
    parent = json.loads(gen9.SUBNORMAL.read_bytes())["stages"][1]["closure"]
    if [[name, gen9.digest(data)] for name, data in sources] != parent:
        raise ValueError("binary32 parent source drift")
    proof = json.loads(gen9.SUBNORMAL.with_name("binary32-rebuild.json").read_bytes())
    return bootstrap_sources.restore(sources, "binary32", proof["stages"][0]["closure"])


def provider_stack_sources(sources):
    """Only indices below 64 enter the 128-slot provider search stack."""
    parent = json.loads(gen9.SUBNORMAL.read_bytes())["stages"][1]["closure"]
    bootstrap_sources.pin(sources, parent, "provider stack parent")
    expected = [[name, "0922f6cba31dcb0914c898ce375fc44b4e7294f4af78cfac9c2bd36fa4f435b0" if name == "08_project.mncs" else digest]
                for name, digest in parent]
    return bootstrap_sources.restore(sources, "provider-stack", expected)


def rebuild(seed, vm, std, work, integer=False, divmod=False, self_rebuild=False, paged_index=False, checkout=False, row_index=False, subnormal=False, binary32=False, provider_stack=False):
    base = gen9.GEN10
    if self_rebuild or paged_index or checkout or row_index or subnormal or binary32 or provider_stack:
        proof, sources, expected = self_inputs(seed, vm, std, checkout)
        entry = expected["target"]
        base = gen9.DIVMOD
        schema = "mncs.compiler.divmod-self-rebuild/1"
        if provider_stack:
            if expected["elf_sha256"] != gen9.SUBNORMAL_SHA256:
                raise ValueError("provider stack construction requires the subnormal parent")
            sources = provider_stack_sources(sources)
            base = gen9.SUBNORMAL
            schema = "mncs.compiler.provider-stack-rebuild/1"
        elif binary32:
            if expected["elf_sha256"] != gen9.SUBNORMAL_SHA256:
                raise ValueError("binary32 construction requires the subnormal parent")
            sources = binary32_sources(sources)
            base = gen9.SUBNORMAL
            schema = "mncs.compiler.binary32-rebuild/1"
        elif subnormal:
            if expected["elf_sha256"] != gen9.ROW_INDEX_SHA256:
                raise ValueError("subnormal construction requires the row-index parent")
            sources = subnormal_sources(sources)
            base = gen9.ROW_INDEX
            schema = "mncs.compiler.subnormal-rebuild/1"
        elif row_index:
            if expected["elf_sha256"] != gen9.CHECKOUT_SHA256:
                raise ValueError("row-index construction requires the checkout parent")
            sources = row_index_sources(sources)
            base = gen9.CHECKOUT
            schema = "mncs.compiler.row-index-rebuild/1"
        elif expected["elf_sha256"] == gen9.PROVIDER_STACK_SHA256:
            if not self_rebuild:
                raise ValueError("provider stack seed requires --self-rebuild")
            base = gen9.PROVIDER_STACK
            schema = "mncs.compiler.provider-stack-self-rebuild/1"
        elif expected["elf_sha256"] == gen9.SUBNORMAL_SHA256:
            if not self_rebuild:
                raise ValueError("subnormal seed requires --self-rebuild")
            base = gen9.SUBNORMAL
            schema = "mncs.compiler.subnormal-self-rebuild/1"
        elif expected["elf_sha256"] == gen9.ROW_INDEX_SHA256:
            if not self_rebuild:
                raise ValueError("row-index seed requires --self-rebuild")
            base = gen9.ROW_INDEX
            schema = "mncs.compiler.row-index-self-rebuild/1"
        elif expected["elf_sha256"] == gen9.CHECKOUT_SHA256:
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
    names = ["first", "second", "third"] if checkout or row_index or subnormal or binary32 or provider_stack else ["first", "second"]
    for index, name in enumerate(names):
        folder = work / name
        folder.mkdir()
        if (paged_index or checkout or row_index or subnormal or binary32 or provider_stack) and name == "first":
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
    if (checkout or row_index or subnormal or binary32 or provider_stack) and stages[1] != stages[2]:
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
    for key in ("seed", "vm", "work"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--std", type=Path, default=gen9.ROOT / "bootstrap/stdlib",
                        help="override the pinned bootstrap library (exact source bytes required)")
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--integer", action="store_true")
    variants.add_argument("--divmod", action="store_true")
    variants.add_argument("--self-rebuild", action="store_true")
    variants.add_argument("--paged-index", action="store_true")
    variants.add_argument("--checkout", action="store_true",
                          help="compile current sources and compare two successive rebuilds")
    variants.add_argument("--row-index", action="store_true",
                          help="build the row-directory successor from the pinned checkout")
    variants.add_argument("--subnormal", action="store_true",
                          help="build the binary64 underflow successor from the row-index parent")
    variants.add_argument("--provider-stack", action="store_true",
                          help="build the byte-index provider stack from the subnormal parent")
    variants.add_argument("--binary32", action="store_true",
                          help="build the typed binary32 successor from the subnormal parent")
    variants.add_argument("--transport", action="store_true",
                          help="reproduce the native helper set from checked MNCS sources")
    variants.add_argument("--source-transport", action="store_true",
                          help="construct the initial C11 helpers from source before full renewal")
    parser.add_argument("--transport-dir", type=Path,
                        help="use only the complete set of verified helper executables in this directory")
    args = vars(parser.parse_args())
    directory = args.pop("transport_dir")
    prime = args.pop("source_transport")
    if args.pop("transport") or prime:
        if directory is not None:
            parser.error("--transport-dir consumes an existing renewal and cannot produce one")
        from bootstrap_gen9 import renew_transport
        renew_transport(args["seed"], args["vm"], args["std"], args["work"], source_transport=prime)
    else:
        from bootstrap_gen9 import use_transport
        with use_transport(directory):
            rebuild(**args)
