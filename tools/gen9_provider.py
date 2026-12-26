"""Selected Gen 9 VM products and declaration-level debug correspondence."""
import json
from pathlib import Path
import tempfile

import gen9
import gen9_discovery as discovery
from mncs_c11_backend import decode_dag_ssa_module
from vm_provider import CompilerProvider, ProviderError, digest, file_digest


def source_map(artifact, root, raw):
    def span(start, end):
        return dict(start=start, end=end, line=raw.count(b"\n", 0, start)+1,
                    column=start-raw.rfind(b"\n", 0, start))

    by_id = {row["semantic"]: row["function"] for row in artifact["callables"]}
    functions, blocks, operations = [], [], []
    ssa = {fn["identity"]: fn for fn in decode_dag_ssa_module(artifact)["functions"]}
    for item in root["declarations"]:
        fn = by_id.get(item["callable"])
        if fn is None:
            continue
        functions.append(dict(identity=fn, name=item["name"],
                              declaration_span=span(item["start"], item["end"])))
        for bi, block in enumerate(ssa[fn]["blocks"]):
            blocks.append(dict(identity=block["identity"], function_identity=fn))
            for index, inst in enumerate(block["instructions"]):
                # Only the first instruction has a body-entry anchor. Keep other
                # operations navigable by identity without inventing line positions.
                entry = bi == 0 and index == 0
                operations.append(dict(identity=inst["identity"], block_identity=block["identity"],
                                       function_identity=fn, synthetic=not entry,
                                       correspondence="selected-ssa-body-entry" if entry else "selected-ssa-only",
                                       source_span=span(item["body"], item["body"]+1) if entry else None))
    value = dict(schema_version="mncs.execution-source-map/1", module=root["module"],
                 source_identity="sha256:"+root["source_sha256"], source_profile=root["profile"],
                 module_identity="mncs:0.2:module:"+root["module"], functions=functions,
                 blocks=blocks, operations=operations, artifact_identity=artifact["artifact_id"])
    return dict(value, identity="sha256:"+digest(value))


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
        tools = ("gen9_provider.py", "gen9_discovery.py", "gen9.py",
                 "mncs_c11_backend.py", "native_vm_artifact.py", "vm_provider.py")
        receipt = dict(compiler=binary, discovery=file_digest(scanner), vm=file_digest(self.vm),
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
        inventory, sources = discovery.snapshot(paths, discovery.SEED.with_name("discover"))
        root = inventory[-1]
        with paths[-1].open("rb") as stream:
            raw = stream.read(1048577)
        if (gen9.digest(raw) != root["source_sha256"] or
                [item["source_sha256"] for item in inventory] != [r[1] for r in inputs["source_inputs"]]):
            raise ProviderError("source changed while indexing")
        target = request["target"]
        if not any(item["callable"] == target for item in root["declarations"]):
            raise ProviderError("requested callable absent from root")
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            product = Path(tmp) / "selected.json"
            gen9.build(sources, target, self.executable, self.vm, product,
                       producer_identity=info["producer"]["identity"],
                       test_declaration=next((row for row in root["declarations"]
                                              if row["kind"] == 100 and row["callable"] == target), None))
            artifact = json.loads(product.read_bytes())
        return dict(status="emitted", module=root["module"], producer=info["producer"],
                    callable_bindings=artifact["callables"], inventory=inventory, artifact=artifact,
                    source_map=source_map(artifact, root, raw))
