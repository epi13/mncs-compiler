"""Materialize the exact qualified native compiler without a Rust compiler checkout."""
from contextlib import contextmanager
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
_archive_root = ContextVar("archive_root", default=None)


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
    if isinstance(renewed, _SourceTransport) and name not in renewed:
        if name == "artifact_schema" and renewed.schema_pages is not None:
            page = renewed.schema_pages.get(payload.hex())
            if page is None:
                raise ValueError("unrecognized bootstrap schema request")
            return page
        raise ValueError(f"source renewal requested unbuilt helper: {name}")
    if renewed is not None and name in renewed:
        destination = renewed[name]
        expected = proof["elf_sha256"]
        if (name == "artifact_digest" and isinstance(renewed, _SourceTransport)
                and destination == renewed.cold_digest):
            expected = COLD_DIGEST_ELF
        if digest(destination.read_bytes()) != expected:
            raise ValueError(f"renewed {name} digest mismatch")
    else:
        destination = _materialize_helper(name, proof)
    with tempfile.TemporaryDirectory() as directory:
        request = Path(directory) / "input"
        request.write_bytes(payload)
        raw = subprocess.check_output([destination, request], timeout=30)
        if name in ("artifact_json", "project_input", "c11_render"):
            if not raw or raw[0] > 1:
                raise ValueError("invalid native byte page")
            return raw
        value = json.loads(raw)["value"]
        if isinstance(renewed, _SourceTransport) and renewed.observe is not None:
            renewed.observe(name, payload, value)
        return value


def _materialize_helper(name, proof):
    directory = _archive_root.get() or ROOT / ".build/gen9"
    destination = directory / (name + ".elf")
    limit = {"artifact_type": 4_194_304, "c11_integer": 2_000_000, "c11_scalar": 3_000_000,
             "c11_rule": 2_000_000, "c11_input": 2_000_000}.get(name, 1_000_000)
    emit_seed(destination, name, proof, proof["target"], name, limit)
    return destination


@contextmanager
def archive_parents(names):
    """Materialize helper dependencies privately, including recursive C11 tools."""
    if _renewed.get() is not None or _archive_root.get() is not None:
        raise ValueError("archive construction inside active transport")
    if not names or not set(names) <= set(TRANSPORT_TOOLS):
        raise ValueError("invalid archive helper selection")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        token = _archive_root.set(directory)
        try:
            for name in names:
                proof = json.loads(RECEIPT.with_name(name + ".json").read_bytes())
                _materialize_helper(name, proof)
        finally:
            _archive_root.reset(token)
        yield directory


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


def render_seed(destination, name, proof, entry, stem, raw, *, projections, module=None):
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        source = Path(directory) / (stem + ".c")
        if projections and name in C_SEEDS:
            source.write_bytes(raw)
        else:
            if module is None:
                module = decode_dag_ssa_module(json.loads(raw))
            emitter = C11Emitter(module,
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


SOURCE_PARENTS = (
    "artifact_compact", "artifact_dag",
    "artifact_identity", "artifact_json",
    "artifact_order", "artifact_provenance", "artifact_symbol",
    "artifact_walk", "c11_codec_visit", "c11_render", "project_input",
)


class _SourceTransport(dict):
    """Closed helper set. Never materialize missing tools from archives."""

    cold_digest = None
    schema_pages = None
    observe = None

    def __init__(self, root, names=SOURCE_PARENTS):
        super().__init__()
        for name in names:
            path = root / (name + ".elf")
            proof = json.loads(RECEIPT.with_name(name + ".json").read_bytes())
            if not path.is_file() or digest(path.read_bytes()) != proof["elf_sha256"]:
                raise ValueError(f"missing or stale source transport parent: {name}")
            self[name] = path


@contextmanager
def use_transport(directory):
    """Use only the 40 verified helper executables for this build."""
    if directory is None:
        yield
        return
    token = _renewed.set(_SourceTransport(directory.resolve(), TRANSPORT_TOOLS))
    try:
        yield
    finally:
        _renewed.reset(token)


def renew_transport(seed, vm, std, work, *, source_transport=False, parent_directory=None):
    """Rebuild all approved tools using the running generation as transport."""
    import gen9

    identity = digest(seed.read_bytes())
    producer = json.loads(RECEIPT.read_bytes())["builds"][2]["compiler"]
    if identity == gen9.PROVIDER_STACK_SHA256:
        gen9.check_provider_stack_lineage(producer)
    elif identity == gen9.SUBNORMAL_SHA256:
        gen9.check_subnormal_lineage(producer)
    elif identity == gen9.ROW_INDEX_SHA256:
        gen9.check_row_index_lineage(producer)
    elif identity == gen9.CHECKOUT_SHA256:
        gen9.check_checkout_lineage(producer)
    elif identity == gen9.PAGED_SHA256:
        gen9.check_paged_lineage(producer)
    else:
        raise ValueError("expected pinned checkout or paged-index producer or row-index, subnormal or provider-stack successor")
    if digest(vm.read_bytes()) != json.loads(gen9.PAGED.read_bytes())["vm_sha256"]:
        raise ValueError("expected pinned VM")
    if parent_directory is not None and not source_transport:
        raise ValueError("explicit parents require source transport")
    parents = ROOT / ".build/gen9" if parent_directory is None else parent_directory.resolve()
    renewed = _SourceTransport(parents) if source_transport else {}
    work.mkdir(parents=True, exist_ok=False)
    token = _renewed.set(renewed)
    try:
        if source_transport:
            with tempfile.TemporaryDirectory(dir=work) as tmp:
                _prime_source(seed, vm, std, Path(tmp), renewed,
                              provider=identity in (gen9.PROVIDER_STACK_SHA256, gen9.SUBNORMAL_SHA256))
                _renew_tools(seed, vm, std, work, renewed)
        else:
            _renew_tools(seed, vm, std, work, renewed)
    finally:
        _renewed.reset(token)


# These helpers can be compiled and admitted before their C11 backends
# exist. Use only the existing cold projections for this temporary pass.
# Normal renewal then recompiles every helper without those projections.
SOURCE_EMITTERS = ("c11_schedule", "c11_integer", "c11_scalar", "c11_rule",
                   "c11_constant", "c11_transfer", "c11_frame", "c11_declaration",
                   "c11_register", "c11_driver", "c11_body")


ARTIFACT_TABLE_PINS = {
    "artifact_schema": "0850e5d4a12ea756da0ea95ed0d7843ac23315704850c3b0eb8b070da7fa5d35",
    "artifact_layout": "49a69cd466de7730395fe43f1931fc1e08470fbc91bcd530e354c4f00a61125d",
    "artifact_type": "eb1573c807e0e65487421fd055c2ec733b6214e28f785da34cf26083ce61d344",
    "artifact_instruction": "6f2b2eaab0f208da5c7f7fa0b476a548e2830d52b73acfc84b9e47b37762d2db",
}


def _schema_bootstrap():
    from mncs_c11_backend import _verified_catalogue

    return _verified_catalogue("artifact_schema", ARTIFACT_TABLE_PINS["artifact_schema"])["pages"]


def _layout_bootstrap():
    from mncs_c11_backend import _verified_catalogue

    return _verified_catalogue("artifact_layout", ARTIFACT_TABLE_PINS["artifact_layout"])["pages"]


COLD_TYPE_PIN = "d69868adb4c56c7f4866f86a2d0be9af18b60dd30c4d1052a63a23a87ad960b6"


PROVIDER_TYPE_PIN = "a383e7b8bccab332bb87e7ec584687584337f573b998ddc919039c95724b7a18"


def _plan_bootstrap(*, cold=False, provider=False):
    """Recover exact wire requests and immutable replies for temporary helpers."""
    from mncs_c11_backend import _verified_catalogue
    from native_vm_artifact import _REQUEST, _TYPE, _PLAN_REQUEST, _Plan

    plans = {"artifact_type": {}, "artifact_instruction": {}}
    types = _verified_catalogue("artifact_type", ARTIFACT_TABLE_PINS["artifact_type"])
    rows = types["rows"]
    if cold and provider:
        raise ValueError("conflicting type catalogues")
    if cold or provider:
        variant, pin = ("cold", COLD_TYPE_PIN) if cold else ("provider", PROVIDER_TYPE_PIN)
        raw = (ROOT / "bootstrap" / (variant + "_type.json")).read_bytes()
        if digest(raw) != pin:
            raise ValueError(f"{variant} type catalogue digest mismatch")
        extra = json.loads(raw)
        if extra["source_sha256"] != types["source_sha256"]:
            raise ValueError(f"stale {variant} type catalogue")
        rows = rows + extra["rows"]
    for fields, (data, source, result, copies) in rows:
        request = _REQUEST.pack(*fields[:5]) + _TYPE.pack(*fields[5:13]) + _TYPE.pack(*fields[13:])
        plans["artifact_type"][request] = (data.encode("ascii"), source, result, copies)
    instructions = _verified_catalogue("artifact_instruction", ARTIFACT_TABLE_PINS["artifact_instruction"])
    for fields, values in instructions["rows"]:
        if fields[-1] != 0:
            raise ValueError("bootstrap instruction must have an empty capability")
        request = _PLAN_REQUEST.pack(*fields[:-1]) + bytes(8)
        plan = _Plan(*values)
        plans["artifact_instruction"][request] = plan._replace(slots=tuple(plan.slots))
    if len(plans["artifact_type"]) != len(rows) or len(plans["artifact_instruction"]) != len(instructions["rows"]):
        raise ValueError("duplicate bootstrap plan")
    return plans


def _verify_plans(plans):
    for name, rows in plans.items():
        for request, expected in rows.items():
            if name == "artifact_type":
                data, source, result, copies = expected
                reply = dict(data=list(data), source_slot=source, result_slot=result, copies=copies, error=0)
            else:
                reply = dict(expected._asdict(), slots=list(expected.slots), error=0)
            if run_tool(name, request) != reply:
                raise ValueError(f"rebuilt {name} disagrees with bootstrap catalogue")


COLD_SOURCE = ("artifact_schema", "artifact_layout", "artifact_instruction")
COLD_PARENTS = SOURCE_PARENTS + SOURCE_EMITTERS + ("artifact_decode",)
COLD_DIGEST_ELF = "8507b27cbe17585c39edce1a4769404fd007b0334877c6cf9af7e2ecc4aaf5d5"
COLD_DIGEST_RECEIPT = "e269d4b4b2d50eb50527dba1232f9e840c6574d29ff3d249baaf90fc3d54a080"


def _cold_digest(seed, vm, std, folder, renewed):
    """Gen 9 requires an explicit exact-array to bounded-view conversion."""
    import gen9
    from native_vm_artifact import _snapshot_hash

    raw = gen9.PAGED.with_name("cold-digest.json").read_bytes()
    if digest(raw) != COLD_DIGEST_RECEIPT:
        raise ValueError("cold digest receipt mismatch")
    proof = json.loads(raw)
    original = json.loads(RECEIPT.with_name("artifact_digest.json").read_bytes())
    sources = tool_sources(original, std)
    label, data = sources[-1]
    before = b"return Result { ok: true, words: h, digest: sha.finalize_standard(state) };"
    after = (b"let digest: [byte; 32] = sha.finalize_standard(state);\n"
             b"    return Result { ok: true, words: h, digest: digest[0..32] };")
    if data.count(before) != 1:
        raise ValueError("unexpected cold digest conversion")
    sources[-1] = (label, data.replace(before, after))
    if [[key, digest(source)] for key, source in sources] != proof["closure"]:
        raise ValueError("cold digest source drift")
    token = _snapshot_hash.set(True)
    try:
        result, module = gen9.build(sources, proof["target"], seed, vm,
                                    folder / "cold_digest.json", retain_ssa=True)
    finally:
        _snapshot_hash.reset(token)
    if json.loads(json.dumps(result)) != {key: proof[key] for key in result}:
        raise ValueError("cold digest admission drift")
    destination = folder / "cold_digest.elf"
    render_seed(destination, "artifact_digest", proof, proof["target"], "artifact_digest",
                None, projections=False, module=module)
    renewed.cold_digest = destination
    renewed["artifact_digest"] = destination


def _prime_source(seed, vm, std, folder, renewed, *, cold=False, provider=False):
    from native_vm_artifact import _bootstrap_plans, _layout_pages

    pages = _schema_bootstrap()
    layouts = _layout_bootstrap()
    plans = _plan_bootstrap(cold=cold, provider=provider)
    plan_token = _bootstrap_plans.set(plans)
    renewed.schema_pages = pages
    token = _layout_pages.set(layouts)
    try:
        if cold:
            _cold_digest(seed, vm, std, folder, renewed)
            _prime_emitters(seed, vm, std, folder, renewed, cold=True)
        else:
            _prime_emitters(seed, vm, std, folder, renewed)
    finally:
        _bootstrap_plans.reset(plan_token)
        _layout_pages.reset(token)
        renewed.schema_pages = None
    # Re-run every request through the admitted, hash-checked executable
    # before any of the permanent tools are built.
    for request, expected in pages.items():
        if run_tool("artifact_schema", bytes.fromhex(request)) != expected:
            raise ValueError("rebuilt schema helper disagrees with bootstrap catalogue")
    for request, expected in layouts.items():
        if bytes(run_tool("artifact_layout", bytes.fromhex(request))) != expected.encode("ascii"):
            raise ValueError("rebuilt layout helper disagrees with bootstrap catalogue")
    # Divmod builds and verifies the type helper immediately after this pass.
    _verify_plans({"artifact_instruction": plans["artifact_instruction"]} if cold else plans)


def _prime_emitters(seed, vm, std, folder, renewed, *, cold=False):
    # The digest uses native scheduling. Both fit the one-source hash
    # limit. Later emitters require the full streaming digest helper.
    schedule, *remaining = SOURCE_EMITTERS
    names = COLD_SOURCE if cold else (schedule, "artifact_digest", *remaining,
        "artifact_schema", "artifact_layout", "artifact_type", "artifact_instruction")
    for name in names:
        _prime_helper(name, seed, vm, std, folder, renewed, gen10=not cold)


def _prime_helper(name, seed, vm, std, folder, renewed, *, gen10):
    import gen9
    from native_vm_artifact import _snapshot_hash

    proof = json.loads(RECEIPT.with_name(name + ".json").read_bytes())
    artifact = folder / (name + ".json")
    token = _snapshot_hash.set(name in ("c11_schedule", "artifact_digest"))
    try:
        _, module = gen9.build(tool_sources(proof, std), proof["target"], seed, vm, artifact,
                               gen10=gen10, retain_ssa=True)
    finally:
        _snapshot_hash.reset(token)
    destination = folder / (name + ".elf")
    render_seed(destination, name, proof, proof["target"], name,
                None, projections=True, module=module)
    renewed[name] = destination
    print("primed", name, proof["elf_sha256"], flush=True)


def _renew_tools(seed, vm, std, work, renewed):
    import gen9

    # Neither helper needs itself. Build both before any consumer can
    # request them, removing two requirements from the initial transport.
    first = ("specialization", "c11_cycles")
    if isinstance(renewed, _SourceTransport):
        first += ("artifact_decode",)
    results = {}
    for name in first + tuple(n for n in TRANSPORT_TOOLS if n not in first):
        proof = json.loads((RECEIPT.parent / (name + ".json")).read_bytes())
        sources = tool_sources(proof, std)
        with tempfile.TemporaryDirectory() as tmp:
            artifact = Path(tmp) / "artifact.json"
            # Until the MNCS decoder exists, keep the exact pre-DAG module
            # across admission. All later tools use the rebuilt decoder.
            retain = isinstance(renewed, _SourceTransport) and "artifact_decode" not in renewed
            result = gen9.build(sources, proof["target"], seed, vm, artifact,
                                gen10=True, retain_ssa=retain)
            module = None
            if retain:
                result, module = result
            render_seed(work / (name + ".elf"), name, proof, proof["target"], name,
                        None if retain else artifact.read_bytes(), projections=False, module=module)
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
