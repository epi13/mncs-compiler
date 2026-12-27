"""Selected Gen 9 VM products and declaration-level debug correspondence."""
import json
import struct
from pathlib import Path
import tempfile

import gen9
import gen9_discovery as discovery
from mncs_c11_backend import decode_dag_ssa_module
from native_vm_artifact import _bind_structure, _sha256_hex
from vm_provider import CompilerProvider, ProviderError, digest, encoded, file_digest


def _map_plan(items, locations, bindings, ssa):
    from bootstrap_gen9 import run_tool

    data = bytearray(gen9.u64(len(items)))
    for item in items:
        body, start = locations[item["body"]], locations[item["start"]]
        semantic = item["callable"].encode()
        data.extend(struct.pack("<6Q", item["body"], body["column"], body["line"],
                                start["column"], item["end"], start["line"]))
        # A declaration exceeding the emitter bound cannot match a callable.
        data.extend(gen9.sequence(semantic if len(semantic) <= 527 else b""))
        data.extend(gen9.u64(item["start"]))
    matches = {}
    for base in range(0, max(1, len(bindings)), 4096):
        page = bindings[base:base + 4096]
        request = data + gen9.u64(len(page))
        for binding in page:
            blocks = ssa[binding["function"]]["blocks"]
            semantic = binding["semantic"].encode()
            if not 0 < len(semantic) <= 527:
                raise ProviderError("invalid source map callable identity")
            request.extend(gen9.u64(len(blocks[0]["instructions"]) if blocks else 0))
            request.extend(gen9.sequence(semantic))
        plan = run_tool("source_map", request)
        if not plan["ok"]:
            raise ProviderError("invalid or ambiguous source map")
        for i, row in enumerate(plan["matches"]):
            if row["binding"]:
                if i in matches:
                    raise ProviderError("ambiguous source map across callable pages")
                matches[i] = (page[row["binding"] - 1]["function"], row)
    return json.loads(bytes(plan["layout"])), matches


def source_map(artifact, root, locations):
    items = root["declarations"]
    ssa = {fn["identity"]: fn for fn in decode_dag_ssa_module(artifact)["functions"]}
    layout, matches = _map_plan(items, locations, artifact["callables"], ssa)

    def bind(kind, **fields):
        return _bind_structure(layout[kind].copy(), fields, None, ())

    functions, blocks, operations = [], [], []
    for i, item in enumerate(items):
        if i not in matches:
            continue
        fn, row = matches[i]
        functions.append(bind("function", fn=fn, name=item["name"], declaration=row["declaration"]))
        ordinal = 0
        for block in ssa[fn]["blocks"]:
            identity = block["identity"]
            blocks.append(bind("block", fn=fn, block=identity))
            for inst in block["instructions"]:
                ordinal += 1
                kind = "entry" if ordinal == row["anchor"] else "synthetic"
                operations.append(bind(kind, fn=fn, block=identity, op=inst["identity"], body=row["body"]))
    value = bind("document", module=root["module"], profile=root["profile"],
                 source="sha256:" + root["source_sha256"], owner="mncs:0.2:module:" + root["module"],
                 functions=functions, blocks=blocks, operations=operations, artifact=artifact["artifact_id"])
    return dict(value, identity="sha256:" + _sha256_hex(encoded(value)))


class Gen9Provider(CompilerProvider):
    request_schema = "mncs.compiler-vm-request/2"

    def __init__(self, vm, std):
        super().__init__(gen9.ROOT, executable=discovery.SCANNER_SEED)
        self.vm, self.std = Path(vm).resolve(), Path(std).resolve()

    def inspect(self):
        scanner = discovery.materialize(self.vm, self.std)
        binary = file_digest(self.executable)
        qualified = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        if binary != qualified["elf_sha256"]:
            raise ProviderError("unrecognized Gen 9 executable")
        tools = ("gen9_provider.py", "gen9_discovery.py", "gen9.py", "bootstrap_gen9.py",
                 "mncs_c11_backend.py", "native_vm_artifact.py", "vm_provider.py")
        receipt = dict(compiler=binary, discovery=file_digest(scanner), vm=file_digest(self.vm),
                       policy_catalogue=file_digest(self.checkout / "bootstrap/c11_backend_policy.json"),
                       flow_catalogue=file_digest(self.checkout / "bootstrap/c11_flow.json"),
                       schedule_catalogue=file_digest(self.checkout / "bootstrap/c11_schedule.json"),
                       scalar_statement_catalogue=file_digest(self.checkout / "bootstrap/c11_scalar.json"),
                       integer_catalogue=file_digest(self.checkout / "bootstrap/c11_integer.json"),
                       admission_catalogue=file_digest(self.checkout / "bootstrap/artifact_admission.json"),
                       product_catalogue=file_digest(self.checkout / "bootstrap/provider_product.json"),
                       types_catalogue=file_digest(self.checkout / "bootstrap/c11_types.json"),
                       runtime_catalogue=file_digest(self.checkout / "bootstrap/c11_runtime.json"),
                       codec_catalogue=file_digest(self.checkout / "bootstrap/c11_codec.json"),
                       body_catalogue=file_digest(self.checkout / "bootstrap/c11_body.json"),
                       driver_catalogue=file_digest(self.checkout / "bootstrap/c11_driver.json"),
                       codec_walk_catalogue=file_digest(self.checkout / "bootstrap/c11_codec_walk.json"),
                       registration_catalogue=file_digest(self.checkout / "bootstrap/c11_register.json"),
                       declaration_catalogue=file_digest(self.checkout / "bootstrap/c11_declaration.json"),
                       frame_catalogue=file_digest(self.checkout / "bootstrap/c11_frame.json"),
                       transfer_catalogue=file_digest(self.checkout / "bootstrap/c11_transfer.json"),
                       constant_catalogue=file_digest(self.checkout / "bootstrap/c11_constant.json"),
                       rule_catalogue=file_digest(self.checkout / "bootstrap/c11_rule.json"),
                       binding_catalogue=file_digest(self.checkout / "bootstrap/c11_bind.json"),
                       aggregate_catalogue=file_digest(self.checkout / "bootstrap/c11_aggregate.json"),
                       conversion_catalogue=file_digest(self.checkout / "bootstrap/c11_conversions.json"),
                       scalar_catalogue=file_digest(self.checkout / "bootstrap/scalar_ops.json"),
                       native_tools={name: file_digest(gen9.RECEIPT.parent / (name + ".json"))
                                     for name in gen9.TRANSPORT_TOOLS},
                       qualification=file_digest(gen9.RECEIPT), frontend=file_digest(discovery.PROOF),
                       adapters={tool: file_digest(self.checkout/"tools"/tool) for tool in tools})
        return dict(schema_version="mncs.compiler-vm-provider/1", state="ready",
                    executable=str(self.executable), executable_sha256=binary,
                    producer=dict(receipt=receipt, identity="sha256:"+digest(receipt)))

    def _inputs(self, request, info):
        if set(request) - {"schema_version", "source", "dependencies", "target"}:
            raise ProviderError("Gen 9 requires explicit dependency files and one target")
        if (not isinstance(request.get("target"), str) or not isinstance(request.get("source"), str)
                or not isinstance(request.get("dependencies", []), list)
                or not all(isinstance(p, str) for p in request.get("dependencies", []))):
            raise ProviderError("invalid selected-callable inputs")
        paths = [Path(p).resolve() for p in [*request.get("dependencies", []), request["source"]]]
        if len(paths) > 64 or any(not p.is_file() or p.stat().st_size > 1048576 for p in paths):
            raise ProviderError("invalid Gen 9 source closure")
        return dict(provider="mncs-compiler:canonical-vm-artifact", producer=info["producer"]["identity"],
                    compiler_artifact_sha256=info["executable_sha256"], configuration=request,
                    source_inputs=[[str(path), file_digest(path)] for path in paths])

    def _compile(self, request, info, cache, inputs):
        paths = [Path(row[0]) for row in inputs["source_inputs"]]
        locations = {}
        target = request["target"]
        if len(target.encode()) > 512:
            raise ProviderError("invalid target size")
        inventory, sources, selected, test = discovery.selected_snapshot(
            paths, discovery.SCANNER_SEED.with_name("discover"), target, root_locations=locations)
        root = inventory[-1]
        with paths[-1].open("rb") as stream:
            raw = stream.read(1048577)
        if (gen9.digest(raw) != root["source_sha256"] or
                [item["source_sha256"] for item in inventory] != [r[1] for r in inputs["source_inputs"]]):
            raise ProviderError("source changed while indexing")
        if not selected:
            raise ProviderError("requested callable absent from root")
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            product = Path(tmp) / "selected.json"
            gen9.build(sources, target, self.executable, self.vm, product,
                       producer_identity=info["producer"]["identity"],
                       test_declaration=test)
            artifact = json.loads(product.read_bytes())
        return dict(status="emitted", module=root["module"], producer=info["producer"],
                    callable_bindings=artifact["callables"], inventory=inventory, artifact=artifact,
                    source_map=source_map(artifact, root, locations))
