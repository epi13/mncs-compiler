"""Recover the four artifact catalogues from verified MNCS helpers in a fresh process."""
import argparse
import json
from pathlib import Path
import tempfile

import bootstrap_gen9 as bootstrap
import gen9
from native_vm_artifact import _PLAN_REQUEST, _Plan, _REQUEST, _TYPE

TABLES = tuple(bootstrap.ARTIFACT_TABLE_PINS)


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def plan_row(name, request, reply):
    if reply["error"] != 0:
        raise ValueError("rejected bootstrap request")
    if name == "artifact_type":
        header = _REQUEST.unpack_from(request)
        first = _TYPE.unpack_from(request, _REQUEST.size)
        second = _TYPE.unpack_from(request, _REQUEST.size + _TYPE.size)
        wire = _REQUEST.pack(*header) + _TYPE.pack(*first) + _TYPE.pack(*second)
        fields = header + first + second
        data = bytes(reply["data"]).decode("ascii")
        result = [data, reply["source_slot"], reply["result_slot"], reply["copies"]]
    else:
        header = _PLAN_REQUEST.unpack_from(request)
        wire = _PLAN_REQUEST.pack(*header) + bytes(8)
        fields = header + (0,)
        result = [reply[key] for key in _Plan._fields]
    if wire != request:
        raise ValueError("noncanonical bootstrap request")
    return compact([fields, result])


def encode(name, rows):
    if not rows:
        raise ValueError("empty catalogue " + name)
    source = gen9.ROOT / "src/compiler" / (name + ".mncs")
    pin = gen9.digest(source.read_bytes())
    if name == "artifact_schema":
        pages = [f'  "{key.hex()}": {compact(value)}' for key, value in sorted(rows.items())]
        return '{"pages": {\n' + ',\n'.join(pages) + '\n}, "source_sha256": "' + pin + '"}\n'
    if name == "artifact_layout":
        pages = {key.hex(): bytes(value).decode("ascii") for key, value in rows.items()}
        return json.dumps(dict(pages=pages, source_sha256=pin), indent=2, sort_keys=True) + "\n"
    lines = [plan_row(name, key, value) for key, value in sorted(rows.items())]
    return '{"source_sha256":"' + pin + '","rows":[\n' + ',\n'.join(lines) + '\n]}\n'


def pinned_products(records):
    products = {}
    for name, pin in bootstrap.ARTIFACT_TABLE_PINS.items():
        data = encode(name, records[name]).encode("ascii")
        if gen9.digest(data) != pin:
            raise ValueError("recovered catalogue drift for " + name)
        products[name] = data
    return products


def recover(seed, vm, parents, output):
    if output.exists():
        raise FileExistsError(output)
    if gen9.digest(seed.read_bytes()) != gen9.PAGED_SHA256:
        raise ValueError("expected paged-index compiler")
    if gen9.digest(vm.read_bytes()) != json.loads(gen9.PAGED.read_bytes())["vm_sha256"]:
        raise ValueError("expected pinned VM")
    if parents is None:
        with bootstrap.archive_parents(bootstrap.SOURCE_PARENTS + TABLES) as private:
            return _recover(seed, vm, private, output)
    return _recover(seed, vm, parents, output)


def recover_provider_types(seed, vm, parents, output):
    if output.exists():
        raise FileExistsError(output)
    if gen9.digest(seed.read_bytes()) not in (gen9.SUBNORMAL_SHA256, gen9.PROVIDER_STACK_SHA256):
        raise ValueError("expected subnormal or provider-stack compiler")
    if gen9.digest(vm.read_bytes()) != json.loads(gen9.PAGED.read_bytes())["vm_sha256"]:
        raise ValueError("expected pinned VM")
    return _recover(seed, vm, parents, output, provider_types=True)


def _recover(seed, vm, parents, output, *, provider_types=False):
    transport = bootstrap._SourceTransport(parents, bootstrap.SOURCE_PARENTS + TABLES)
    records = {name: {} for name in TABLES}

    def observe(name, request, value):
        if name not in records:
            return
        # Once the schema helper exists, normal priming dispatches to it directly.
        if name == "artifact_schema" and transport[name] != parents / (name + ".elf"):
            return
        # Callers can consume or mutate the decoded result.
        frozen = json.loads(json.dumps(value))
        if records[name].setdefault(bytes(request), frozen) != frozen:
            raise ValueError("inconsistent native answer for " + name)

    token = bootstrap._renewed.set(transport)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            transport.observe = observe
            bootstrap._prime_emitters(seed, vm, gen9.ROOT / "bootstrap/stdlib", Path(tmp), transport)
            transport.observe = None
            for name, rows in records.items():
                for request, expected in rows.items():
                    if bootstrap.run_tool(name, request) != expected:
                        raise ValueError("rebuilt helper mismatch for " + name)
    finally:
        bootstrap._renewed.reset(token)
    if provider_types:
        known = bootstrap._plan_bootstrap()["artifact_type"]
        extra = {k: v for k, v in records["artifact_type"].items() if k not in known}
        data = encode("artifact_type", extra).encode("ascii")
        if gen9.digest(data) != bootstrap.PROVIDER_TYPE_PIN:
            raise ValueError("recovered provider type catalogue drift")
        products = {"provider_type": data}
        records = {"provider_type": extra}
    else:
        products = pinned_products(records)
    output.mkdir()
    for name, data in products.items():
        with (output / (name + ".json")).open("xb") as stream:
            stream.write(data)
        print(name, len(records[name]), gen9.digest(data))


def recover_cold_types(seed, vm, parents, output):
    """Replay Gen 9 with verified helpers, without loading cold_type.json."""
    import bootstrap_gen10
    from native_vm_artifact import _live_encoding

    if output.exists():
        raise FileExistsError(output)
    vm_digest, old, parent, _, _ = bootstrap_gen10.paged_inputs()
    if gen9.digest(seed.read_bytes()) != parent["compiler_sha256"]:
        raise ValueError("expected Gen 9 compiler")
    if gen9.digest(vm.read_bytes()) != vm_digest:
        raise ValueError("expected pinned VM")
    names = bootstrap.COLD_PARENTS + TABLES + ("specialization", "c11_cycles")
    transport = bootstrap._SourceTransport(parents, names)
    known = bootstrap._plan_bootstrap()["artifact_type"]
    rows = {}

    def observe(name, request, value):
        if name == "artifact_type" and request not in known:
            if rows.setdefault(request, value) != value:
                raise ValueError("inconsistent cold type answer")

    token = bootstrap._renewed.set(transport)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _live_encoding.cache_clear()
            transport.observe = observe
            bootstrap._cold_digest(seed, vm, gen9.ROOT / "bootstrap/stdlib", folder, transport)
            bootstrap._prime_emitters(seed, vm, gen9.ROOT / "bootstrap/stdlib",
                                      folder, transport, cold=True)
            result = gen9.build(old, parent["target"], seed, vm, folder / "divmod.json")
            if json.loads(json.dumps(result)) != {key: parent[key] for key in result}:
                raise ValueError("cold divmod artifact drift")
    finally:
        bootstrap._renewed.reset(token)
    data = encode("artifact_type", rows).encode("ascii")
    if gen9.digest(data) != bootstrap.COLD_TYPE_PIN:
        raise ValueError("recovered cold type catalogue drift")
    output.mkdir()
    with (output / "cold_type.json").open("xb") as stream:
        stream.write(data)
    print("cold_type", len(rows), gen9.digest(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--provider-types", action="store_true", help="recover binary64 sequence encodings using 15 helpers")
    modes.add_argument("--cold-types", action="store_true", help="recover the Gen 9 type extension with 29 helpers and a source-built digest")
    modes.add_argument("--from-archives", action="store_true", help="derive helpers in a private directory")
    parser.add_argument("seed", type=Path)
    parser.add_argument("vm", type=Path)
    parser.add_argument("parents", type=Path, nargs="?")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.from_archives == (args.parents is not None):
        parser.error("supply either a parent directory or --from-archives")
    action = recover_cold_types if args.cold_types else recover
    if args.provider_types:
        action = recover_provider_types
    action(args.seed, args.vm, args.parents, args.output)
