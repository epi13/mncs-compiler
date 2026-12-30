"""Construct the verified Gen-10 ELF without an installed compiler."""
import argparse
import json
from pathlib import Path

import bootstrap_gen9
import bootstrap_sources
import gen9
import rebuild_decimal as driver


def inputs(provider_stack=False):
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
    if provider_stack:
        gen9.check_provider_stack_lineage(producer)
        latest = json.loads(gen9.PROVIDER_STACK.read_bytes())
        if latest["vm_sha256"] != parent["vm_sha256"]:
            raise ValueError("inconsistent provider-stack VM")
        current = driver.provider_stack_sources(current)
        expected = latest["stages"][1]
        bootstrap_sources.pin(current, expected["closure"], "provider stack")
    return latest["vm_sha256"], old, divmod, current, expected


def bridge(parent, expected):
    # Divmod expands repeated operands, so its admitted artifact differs
    # from the self-build even though both lower to the same C and ELF.
    if expected["elf_sha256"] == gen9.PROVIDER_STACK_SHA256:
        return dict(expected, compiler_sha256=parent["elf_sha256"],
                    artifact_id="sha256:c020e684fd253d2c3acce0ffb7ed9440e03062536d6133b6df034e6e6e040df4",
                    sha256="402e743ac098a7e5a025b5786067aaca79c965a7c9ab3a05dcd7a929b41ba9a1")
    return dict(expected, compiler_sha256=parent["elf_sha256"],
                artifact_id="sha256:8edc3ebb86e10d7a339fb14319ec18346f367e7509aca584a42571919ad8c856",
                sha256="f2d22352d90c83bae6df7cfea070c32098b2b719ff22260c8556c476994d6bed")


def stage(folder, compiler, vm, sources, expected):
    folder.mkdir()
    entry = expected["target"]
    result = gen9.build(sources, entry, compiler, vm, folder / "compiler.json")
    print(folder.name, "admitted", result["artifact_id"], flush=True)
    result = json.loads(json.dumps(result))
    for field in ("artifact_id", "sha256", "compiler_sha256", "closure", "target"):
        if result[field] != expected[field]:
            raise ValueError(f"{folder.name} drift in {field}")
    result.update(driver.emit(folder, entry))
    for field in ("c_sha256", "elf_sha256"):
        if result[field] != expected[field]:
            raise ValueError(f"{folder.name} drift in {field}")
    (folder / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
    print(folder.name, result["elf_sha256"], flush=True)
    return result


def materialize(vm, work, vm_digest, parent):
    if gen9.digest(vm.read_bytes()) != vm_digest:
        raise ValueError("expected pinned VM")
    work.mkdir(parents=True, exist_ok=False)
    seed = work / "gen9.elf"
    bootstrap_gen9.materialize(seed)
    if gen9.digest(seed.read_bytes()) != parent["compiler_sha256"]:
        raise ValueError("Gen 9 seed drift")
    print("Gen 9", parent["compiler_sha256"], flush=True)
    return seed


def finish(vm, work, vm_digest, first, current, expected):
    compact = expected["elf_sha256"] == gen9.PROVIDER_STACK_SHA256
    variant = "provider-stack" if compact else "subnormal"
    second = stage(work / variant, work / "divmod/stage3.elf", vm, current, bridge(first, expected))
    third = stage(work / "self", work / variant / "stage3.elf", vm, current, expected)
    proof = dict(schema="mncs.compiler.cold-construction/1", vm_sha256=vm_digest,
                 patch_sha256=bootstrap_sources.PATCHES["divmod"],
                 stages=[first, second, third])
    if compact:
        proof["provider_stack_patch_sha256"] = bootstrap_sources.PATCHES["provider-stack"]
    (work / "proof.json").write_text(json.dumps(proof, indent=2) + "\n")


def paged_inputs():
    producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
    gen9.check_paged_lineage(producer)
    base = json.loads(gen9.DIVMOD.read_bytes())
    proof = json.loads(gen9.PAGED.read_bytes())
    if proof["vm_sha256"] != base["vm_sha256"]:
        raise ValueError("inconsistent paged-index VM")
    parent = base["stages"][0]
    sources = bootstrap_sources.checkout(gen9.ROOT / "bootstrap/stdlib")
    old = bootstrap_sources.restore(sources, "divmod", parent["closure"])
    current = driver.indexed_sources(old)
    for expected in proof["stages"]:
        bootstrap_sources.pin(current, expected["closure"], "paged-index")
    return proof["vm_sha256"], old, parent, current, proof["stages"]


# Exact outputs of the admitted specialization helper for divmod's Nat tuples.
# No other requests are accepted until the helper is rebuilt.
COLD_SPECIALIZATIONS = {
    (64,): ("__spec_4dd6cbd1", "value:64", ("64",)),
    (1024,): ("__spec_62591ec4", "value:1024", ("1024",)),
    (1024, 1024): ("__spec_3c0ffe82", "value:1024|value:1024", ("1024", "1024")),
    (4096, 1024): ("__spec_4425f19e", "value:4096|value:1024", ("4096", "1024")),
}


def verify_specializations():
    from native_vm_artifact import _live_specialization

    for values, expected in COLD_SPECIALIZATIONS.items():
        if _live_specialization.__wrapped__(values) != expected:
            raise ValueError("rebuilt specialization helper disagrees with divmod")


# Gen 9 and divmod have the same nominal graph. The cycle solver itself
# contains records only, so it can be built without a recursive query.
COLD_GRAPH = "4abd01f529cf10a69ea1c2a02819f68081c56036a7aa0df4fd1c86da9932899e"
COLD_NONRECURSIVE = frozenset((10, 16, 32, 43, 71, 87, 90, 106, 113))


class ColdCycles:
    graph = None

    def __call__(self, adj, roots):
        edges = sorted((node, sorted(deps)) for node, deps in adj.items())
        raw = json.dumps([edges, roots], separators=(",", ":")).encode()
        if gen9.digest(raw) != COLD_GRAPH:
            raise ValueError("unexpected cold nominal graph")
        result = {root for i, root in enumerate(roots) if i not in COLD_NONRECURSIVE}
        self.graph = (dict(edges), tuple(roots), result.copy())
        return result

    def verify(self):
        from mncs_c11_backend import _bootstrap_cycles, _recursive_roots

        if self.graph is None or _bootstrap_cycles.get() is not None:
            raise ValueError("cold cycle replay requires a captured graph and live solver")
        adj, roots, expected = self.graph
        if _recursive_roots(adj, roots) != expected:
            raise ValueError("rebuilt cycle solver disagrees with compiler layout")


def build_paged(vm, work):
    _build(vm, work, paged=True)


def build(vm, work, provider_stack=False):
    _build(vm, work, provider_stack=provider_stack)


def _build(vm, work, *, paged=False, provider_stack=False):
    from mncs_c11_backend import _bootstrap_cycles

    cycles = ColdCycles()
    token = _bootstrap_cycles.set(cycles)
    try:
        _build_cold(vm, work, cycles, paged, provider_stack)
    finally:
        _bootstrap_cycles.reset(token)


def _build_cold(vm, work, cycles, paged, provider_stack):
    from native_vm_artifact import _bootstrap_specializations

    vm_digest, old, parent, current, expected = paged_inputs() if paged else inputs(provider_stack)
    helpers = work / "helpers"
    token = bootstrap_gen9._archive_root.set(helpers)
    try:
        seed = materialize(vm, work, vm_digest, parent)
        for name in bootstrap_gen9.COLD_PARENTS:
            proof = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
            bootstrap_gen9._materialize_helper(name, proof)
    finally:
        bootstrap_gen9._archive_root.reset(token)
    renewed = bootstrap_gen9._SourceTransport(helpers, bootstrap_gen9.COLD_PARENTS)
    token = bootstrap_gen9._renewed.set(renewed)
    try:
        spec_token = _bootstrap_specializations.set(COLD_SPECIALIZATIONS)
        try:
            bootstrap_gen9._prime_source(seed, vm, gen9.ROOT / "bootstrap/stdlib",
                                         helpers, renewed, cold=True)
            from native_vm_artifact import _bootstrap_plans

            # Use live instructions while divmod builds the type helper.
            types = bootstrap_gen9._plan_bootstrap(cold=True)["artifact_type"]
            plan_token = _bootstrap_plans.set(dict(artifact_type=types, artifact_instruction=None))
            try:
                first = stage(work / "divmod", seed, vm, old, parent)
                bootstrap_gen9._prime_helper("artifact_type", work / "divmod/stage3.elf", vm,
                                             gen9.ROOT / "bootstrap/stdlib", helpers, renewed, gen10=True)
            finally:
                _bootstrap_plans.reset(plan_token)
            bootstrap_gen9._verify_plans({"artifact_type": types})
            bootstrap_gen9._prime_helper("specialization", work / "divmod/stage3.elf", vm,
                                         gen9.ROOT / "bootstrap/stdlib", helpers, renewed, gen10=True)
        finally:
            _bootstrap_specializations.reset(spec_token)
        verify_specializations()
        bootstrap_gen9._prime_helper("artifact_digest", work / "divmod/stage3.elf", vm,
                                     gen9.ROOT / "bootstrap/stdlib", helpers, renewed, gen10=True)
        renewed.cold_digest.unlink()
        renewed.cold_digest = None
        from mncs_c11_backend import _bootstrap_cycles
        live = _bootstrap_cycles.set(None)
        try:
            bootstrap_gen9._prime_helper("c11_cycles", seed, vm, gen9.ROOT / "bootstrap/stdlib",
                                         helpers, renewed, gen10=False)
            cycles.verify()
            # Replace the entire bootstrap transport before constructing the
            # successor. Each helper is admitted by the VM and emitted by
            # the running transport without bootstrap C11 projections.
            directory = work / "renewed"
            directory.mkdir()
            bootstrap_gen9._renew_tools(work / "divmod/stage3.elf", vm,
                                       gen9.ROOT / "bootstrap/stdlib", directory, renewed)
            with bootstrap_gen9.use_transport(directory):
                if not paged:
                    return finish(vm, work, vm_digest, first, current, expected)
                bridge_stage, self_stage = expected
                second = stage(work / "paged-index", work / "divmod/stage3.elf", vm, current, bridge_stage)
                third = stage(work / "self", work / "paged-index/stage3.elf", vm, current, self_stage)
        finally:
            _bootstrap_cycles.reset(live)
    finally:
        bootstrap_gen9._renewed.reset(token)
    proof = dict(schema="mncs.compiler.cold-paged-index/1", vm_sha256=vm_digest,
                 patch_sha256=bootstrap_sources.PATCHES["divmod"],
                 stages=[first, second, third])
    (work / "proof.json").write_text(json.dumps(proof, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    variants = parser.add_mutually_exclusive_group()
    variants.add_argument("--paged-index", action="store_true",
                          help="reconstruct the source image producer from divmod")
    variants.add_argument("--provider-stack", action="store_true",
                        help="build the compact provider stack directly from divmod")
    args = parser.parse_args()
    if args.paged_index:
        build_paged(args.vm, args.work)
    else:
        build(args.vm, args.work, args.provider_stack)
