"""Materialize the exact qualified native compiler without a Rust compiler checkout."""
from contextvars import ContextVar
from functools import lru_cache
import gzip
import io
import json
from pathlib import Path
import subprocess
import tempfile

from gen9 import ROOT, RECEIPT, TRANSPORT_TOOLS, digest
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module


# These tools participate in emitting their own C. Only cold materialization
# uses their pinned C projections. Renewal always lowers the new VM artifact.
C_SEEDS = frozenset(("artifact_decode", "c11_render", "c11_codec_visit"))


# Scope renewed tools to this build. Never install them over the parent.
_renewed = ContextVar("renewed_transport", default=None)


def materialize(destination):
    proof = json.loads((RECEIPT.parent / "isolated-rebuild.json").read_bytes())
    expected = json.loads(RECEIPT.read_bytes())["builds"][2]["compiler"]
    first, second = proof["stages"]
    if first != second or any(first[k] != expected[k] for k in ("elf_sha256", "c_sha256")):
        raise ValueError("inconsistent native receipts")
    emit_seed(destination, "compiler", first, expected["entry_id"], "stage3", 81_000_000)


def run_tool(name, payload):
    """Use the admitted tool seed to avoid recursively compiling its own transport."""
    if name not in TRANSPORT_TOOLS:
        raise ValueError("unknown bootstrap tool")
    proof = json.loads((RECEIPT.parent / (name + ".json")).read_bytes())
    for index, (label, expected) in enumerate(proof["closure"]):
        if index == len(proof["closure"]) - 1:
            module = name
        elif label[3:] in ("artifact_digest.mncs", "project_wire.mncs", "artifact_admission.mncs", "scalar_ops.mncs", "c11_conversions.mncs", "c11_aggregate.mncs", "c11_flow.mncs", "c11_types.mncs", "c11_runtime.mncs", "c11_arguments.mncs", "c11_argument_walk.mncs", "c11_schema.mncs", "c11_values.mncs", "c11_wire.mncs", "c11_codec_walk.mncs", "c11_codec.mncs"):
            module = Path(label[3:]).stem
        else:
            continue  # External stdlib sources are checked at qualification.
        source = ROOT / "src/compiler" / (module + ".mncs")
        if label != f"{index:02d}_{source.name}" or digest(source.read_bytes()) != expected:
            raise ValueError(f"stale {module} source")
    if not proof["closure"]:
        raise ValueError(f"empty {name} closure")
    renewed = _renewed.get()
    if renewed is not None and name in renewed:
        destination = renewed[name]
        if digest(destination.read_bytes()) != proof["elf_sha256"]:
            raise ValueError(f"renewed {name} digest mismatch")
    else:
        destination = ROOT / ".build/gen9" / (name + ".elf")
        emit_seed(destination, name, proof, proof["target"], name, {"artifact_type": 4_194_304, "c11_integer": 2_000_000, "c11_scalar": 3_000_000, "c11_rule": 2_000_000, "c11_input": 2_000_000}.get(name, 1_000_000))
    with tempfile.TemporaryDirectory() as directory:
        request = Path(directory) / "input"
        request.write_bytes(payload)
        raw = subprocess.check_output([destination, request], timeout=30)
        if name in ("artifact_json", "project_input", "c11_render"):
            if not raw or raw[0] > 1:
                raise ValueError("invalid native byte page")
            return raw
        return json.loads(raw)["value"]


def _verify_seed(source, name, expected, limit):
    with gzip.open(source) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{name} seed exceeds {limit} bytes")
    if digest(raw) != expected:
        raise ValueError(f"{name} seed digest mismatch")
    return raw


@lru_cache(maxsize=len(TRANSPORT_TOOLS))
def _tool_seed(compressed, name, expected, limit):
    # Cache only verified immutable tool bytes. Replacing the compressed
    # artifact or changing its receipt or bound forces verification again.
    return _verify_seed(io.BytesIO(compressed), name, expected, limit)


def emit_seed(destination, name, proof, entry, stem, limit):
    # Installed transport is itself pinned. A cache miss still requires
    # the verified archive, and compiler materialization always checks it.
    if (name in TRANSPORT_TOOLS and destination.is_file()
            and digest(destination.read_bytes()) == proof["elf_sha256"]):
        return
    if name in C_SEEDS:
        source = _verify_seed(ROOT / "bootstrap" / (name + ".c.gz"),
                              name, proof["c_sha256"], 1_000_000)
        destination.parent.mkdir(parents=True, exist_ok=True)
        return render_seed(destination, name, proof, entry, stem, source, projections=True)
    path = ROOT / "artifacts/gen9" / (name + ".artifact.json.gz")
    if name in TRANSPORT_TOOLS and path.stat().st_size <= 2_000_000:
        raw = _tool_seed(path.read_bytes(), name, proof["sha256"], limit)
    else:
        raw = _verify_seed(path, name, proof["sha256"], limit)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and digest(destination.read_bytes()) == proof["elf_sha256"]:
        return
    render_seed(destination, name, proof, entry, stem, raw, projections=True)


def render_seed(destination, name, proof, entry, stem, raw, *, projections):
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        source = Path(directory) / (stem + ".c")
        if projections and name in C_SEEDS:
            source.write_bytes(raw)
        else:
            emitter = C11Emitter(decode_dag_ssa_module(json.loads(raw)),
                                 bootstrap_compat=name == "compiler", seed_name=name if projections else "")
            source.write_text(emitter.emit_runtime_binary(entry, byte_page=name in ("artifact_json", "project_input", "c11_render")))
        if digest(source.read_bytes()) != proof["c_sha256"]:
            raise ValueError(f"{name} C11 payload mismatch")
        exe = source.with_suffix(".elf")
        subprocess.run(["gcc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                        "-Werror", source, "-o", exe, "-lm"], check=True, timeout=300)
        if digest(exe.read_bytes()) != proof["elf_sha256"]:
            raise ValueError("this GCC/host build does not reproduce the qualified ELF")
        exe.replace(destination)


def tool_sources(proof, std):
    sources = []
    for label, expected in proof["closure"]:
        source = ROOT / "src/compiler" / label[3:]
        if not source.is_file():
            source = std / label[3:]
        raw = source.read_bytes()
        if digest(raw) != expected:
            raise ValueError(f"stale transport source: {label}")
        sources.append((label, raw))
    return sources


def renew_transport(seed, vm, std, work):
    """Rebuild all approved tools using the running generation as transport."""
    import gen9

    identity = digest(seed.read_bytes())
    producer = json.loads(RECEIPT.read_bytes())["builds"][2]["compiler"]
    if identity == gen9.ROW_INDEX_SHA256:
        gen9.check_row_index_lineage(producer)
    elif identity == gen9.CHECKOUT_SHA256:
        gen9.check_checkout_lineage(producer)
    elif identity == gen9.PAGED_SHA256:
        gen9.check_paged_lineage(producer)
    else:
        raise ValueError("expected pinned checkout or paged-index producer or row-index successor")
    if digest(vm.read_bytes()) != json.loads(gen9.PAGED.read_bytes())["vm_sha256"]:
        raise ValueError("expected pinned VM")
    work.mkdir(parents=True, exist_ok=False)
    renewed = {}
    token = _renewed.set(renewed)
    try:
        _renew_tools(seed, vm, std, work, renewed)
    finally:
        _renewed.reset(token)


def _renew_tools(seed, vm, std, work, renewed):
    import gen9

    # Neither helper needs itself. Build both before any consumer can
    # request them, removing two requirements from the initial transport.
    first = ("specialization", "c11_cycles")
    results = {}
    for name in first + tuple(n for n in TRANSPORT_TOOLS if n not in first):
        proof = json.loads((RECEIPT.parent / (name + ".json")).read_bytes())
        sources = tool_sources(proof, std)
        with tempfile.TemporaryDirectory() as tmp:
            artifact = Path(tmp) / "artifact.json"
            result = gen9.build(sources, proof["target"], seed, vm, artifact, gen10=True)
            render_seed(work / (name + ".elf"), name, proof, proof["target"], name,
                        artifact.read_bytes(), projections=False)
        renewed[name] = work / (name + ".elf")
        result.update(c_sha256=proof["c_sha256"], elf_sha256=proof["elf_sha256"])
        results[name] = result
        print(name, result["elf_sha256"], flush=True)
    results = {name: results[name] for name in TRANSPORT_TOOLS}
    (work / "proof.json").write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    path = ROOT / ".build/gen9/stage3.elf"
    materialize(path)
    print(path)
