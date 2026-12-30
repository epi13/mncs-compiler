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


def _recover(seed, vm, parents, output):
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
    products = pinned_products(records)
    output.mkdir()
    for name, data in products.items():
        with (output / (name + ".json")).open("xb") as stream:
            stream.write(data)
        print(name, len(records[name]), gen9.digest(data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-archives", action="store_true", help="derive helpers in a private directory")
    parser.add_argument("seed", type=Path)
    parser.add_argument("vm", type=Path)
    parser.add_argument("parents", type=Path, nargs="?")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.from_archives == (args.parents is not None):
        parser.error("supply either a parent directory or --from-archives")
    recover(args.seed, args.vm, args.parents, args.output)
