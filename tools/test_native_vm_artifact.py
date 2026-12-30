#!/usr/bin/env python3
"""Focused unit tests for tools/native_vm_artifact.py decoding helpers."""

from pathlib import Path
import sys
import unittest

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import native_vm_artifact as nva  # noqa: E402


class ScalarEncodingTests(unittest.TestCase):
    def test_every_catalogue_operation_and_intent(self):
        import json
        for row in json.loads(nva.SCALAR_CATALOGUE.read_bytes())["families"]:
            for op in row["ops"] or [None]:
                for intent in row["intents"] or [None]:
                    for signed in (False, True) if row["integer"] else (False,):
                        inst = dict(opcode=row["opcode"], op_code=op["code"] if op else 0,
                                    intent=intent["code"] if intent else 0,
                                    from_ty=dict(valid=True, kind=3, signed=signed, bits=64))
                        body = {row["field"]: op["name"]} if op else {}
                        if row["integer"]:
                            body["operand_type"] = dict(bits=64, signed=signed)
                        if intent:
                            body["intent"] = intent["name"]
                        expected = {row["tag"]: body} if body else row["tag"]
                        self.assertEqual(json.dumps(nva._vm_inst_kind(inst)), json.dumps(expected))

    def test_unknown_operation_and_missing_integer(self):
        with self.assertRaisesRegex(ValueError, "operation or intent"):
            nva._vm_inst_kind(dict(opcode=8, op_code=1))
        with self.assertRaisesRegex(AssertionError, "expected integer"):
            nva._vm_inst_kind(dict(opcode=3, op_code=1, intent=1))




class ProvenanceTests(unittest.TestCase):
    def test_single_source(self):
        import hashlib
        sem, hir, ssa, refs = nva._provenance("λ", "a" * 64, None, False, ["λ"], [],
                                             None, None, None, None, None, None)
        self.assertEqual(sem, "mncs:0.2:module:λ")
        self.assertEqual(hir, "sha256:" + "a" * 64)
        self.assertEqual(ssa, "mncs:0.4:ssa:module:" + hashlib.sha256(f"{sem}:{hir}".encode()).hexdigest())
        self.assertEqual(refs, ["executable-program-producer:mncs.compiler.vm_emit.v1::compile_and_emit_vm_module",
                                "native-ssa-producer:mncs.compiler.ssa.v1::lower_value_ssa",
                                "transport-codec:tools/native_vm_artifact.py", "independent-admission:mncs-vm",
                                "root-source-sha256:" + "a" * 64])

    def test_cross_page_modules_and_closure(self):
        import hashlib
        modules = [f"m{i}" for i in range(512)]
        args = [str(2**64 - 1)] * 64
        generic = dict(generic_module="m", generic_function="f", args_spellings=args)
        closure = [("a", "b" * 64)]
        _, hir, _, refs = nva._provenance("m", "a" * 64, closure, True, modules, [generic],
                                          "p", "s", "e", "r", "id", "lock")
        self.assertEqual(hir, "sha256:" + hashlib.sha256(nva.artifact_bytes(closure)).hexdigest())
        self.assertEqual(refs[:2], ["executable-program-producer:p", "native-ssa-producer:s"])
        self.assertEqual(refs[5:], ["declaring-modules:" + ",".join(modules),
                                    "generic-specialization:m::f<" + ",".join(args) + ">",
                                    "closure-source:a=sha256:" + "b" * 64, "emitter-source-sha256:e",
                                    "compiler-revision:r", "compiler-producer:id", "stage0-host-execution-lock:lock"])


class SymbolTests(unittest.TestCase):
    def test_page_boundary_and_nested_references(self):
        owner = "mncs:0.4:ssa:function:m::λ_2"
        scope = nva._Scope(owner)
        values = [nva._ssa_val_id(scope, i) for i in range(1025)]
        tree = dict(values=values, again=values[0], host=[nva._symbol(scope, 5, name="io"),
                                                          nva._symbol(scope, 6, name="read")])
        nva._bind_symbols(tree)
        self.assertEqual(values, [f"{owner}:v{i}" for i in range(1025)])
        self.assertEqual(tree["again"], values[0])
        self.assertEqual(tree["host"], ["mncs:0.2:capability:m::λ_2::io", "mncs:0.2:effect:m::λ_2::read"])

    def test_maximum_ordinal(self):
        self.assertEqual(nva._ssa_inst_id("f", 0, 2**64 - 1), "f:b0:i18446744073709551615")


class ArtifactWriterTests(unittest.TestCase):
    def test_stable_native_order_across_unequal_runs(self):
        rows = [(i % 19, i) for i in range(2051)]
        self.assertEqual(nva._ordered(rows, lambda row: row[0]), sorted(rows, key=lambda row: row[0]))
        specializations = [("m", "f", args, canonical, "entry")
                           for args, canonical in [(["1", "2"], "a"), (["1"], "z"), (["1"], "b"), (["10"], "a")]]
        self.assertEqual(nva._ordered(specializations, lambda row: row), sorted(specializations))

    def test_native_order_spans_chunks_and_preserves_surrogates(self):
        import json
        prefix = "a" * 4095
        names = [prefix + s for s in ("🌊", "π", "", "\ud800", "\0", "ππ")]
        value = dict.fromkeys(names)
        self.assertEqual(nva.artifact_bytes(value, sort_keys=True),
                         json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
        self.assertEqual([x for _, x in nva._tree_events(value) if isinstance(x, str)], sorted(names))

    def test_schema_and_sorted_order(self):
        import json
        value = {"z": [None, False, True, 0, -(1 << 63), (1 << 64) - 1],
                 "π": [{"": {}, "🌊": []}], "a": ("$0", "null", "{}")}
        for order in (False, True):
            self.assertEqual(nva.artifact_bytes(value, sort_keys=order),
                             json.dumps(value, sort_keys=order, separators=(",", ":")).encode())

    def test_escaped_units_and_page_carry(self):
        import json
        text = "".join(map(chr, range(65536)))
        for value in (text, ["x"] * 4094 + [{"a\n": text, "b": "🌊"}], [1] * 4095):
            self.assertEqual(nva.artifact_bytes(value), json.dumps(value, separators=(",", ":")).encode())

    def test_string_fragments_cross_pages(self):
        import json
        for size in (255, 256, 257, 512, 513):
            value = [""] * 4094 + ["a" * size + chr(92), {"b" * size: "🌊" * size}]
            self.assertEqual(nva.artifact_bytes(value), json.dumps(value, separators=(",", ":")).encode())
        value = ["\x00" * 256] * 257
        self.assertEqual(nva.artifact_bytes(value), json.dumps(value, separators=(",", ":")).encode())

    def test_opaque_slots_and_rejected_scalars(self):
        self.assertEqual(nva._bind_slots(b'[null,null]', b'null', ["$1", ["null", "{}"]]),
                         ["$1", ["null", "{}"]])
        for value in (1.0, 1 << 64, {0: "integer key"}):
            with self.assertRaises(TypeError):
                nva.artifact_bytes(value)


def _sem_id(text: str) -> dict:
    raw = text.encode("utf-8")
    return {"bytes": list(raw), "len": len(raw), "valid": True}


def _identity_chunks(text: str, chunk_size: int = 64) -> dict:
    raw = text.encode("utf-8")
    cur: dict = {"$v": "ICNil", "$p": {}}
    parts = [raw[i : i + chunk_size] for i in range(0, len(raw), chunk_size)]
    for part in reversed(parts):
        cur = {
            "$v": "ICCons",
            "$p": {
                "head": {"bytes": list(part), "len": len(part)},
                "tail": cur,
            },
        }
    return cur


class SchemaPlanTests(unittest.TestCase):
    def test_bootstrap_pages_match_mncs_schema(self):
        import bootstrap_gen9 as bootstrap

        for key, expected in bootstrap._schema_bootstrap().items():
            with self.subTest(key=key):
                self.assertEqual(bootstrap.run_tool("artifact_schema", bytes.fromhex(key)), expected)

    def test_split_groups_and_sparse_wire_indices(self):
        names = ["z"] * 513 + ["a", "z", "π"]
        indices, groups = nva._schema_plan(names, [0, 14, 0])
        self.assertEqual(groups, [(513, 513), (0, 514), (515, 515)])
        self.assertEqual(indices[0], "z")
        self.assertEqual(indices[514], "a")
        self.assertEqual(indices[516], "π")
        self.assertEqual(nva._schema_plan([], []), ({}, []))

    def test_long_alias_and_duplicate_metadata(self):
        def linked(items):
            result = None
            for item in reversed(items):
                result = {"$v": 1, "$p": {"head": item, "tail": result}}
            return result

        raw = [dict(identity=_sem_id(key), name=_sem_id(name))
               for key, name in [("r", "first"), ("s", "other"), ("alias", "last")]]
        emitted = dict(record_types=linked(raw), record_type_ids=linked([dict(value=0), dict(value=0)]))
        names, wire, bodies, metadata = nva._nominal_table(emitted, "record", {"alias": "r"})
        self.assertEqual(wire, {0: "s", 3: "r"})
        self.assertEqual(names, {"r": "last", "s": "other"})
        self.assertIs(bodies[0][1], raw[0])
        self.assertIs(metadata["r"], raw[2])


class ArtifactDigestTests(unittest.TestCase):
    def test_snapshot_hash_is_native_and_bounded(self):
        import bootstrap_gen9
        import hashlib
        from unittest.mock import patch

        token = nva._snapshot_hash.set(True)
        try:
            with patch.object(bootstrap_gen9, "run_tool", wraps=bootstrap_gen9.run_tool) as calls:
                sink = nva._digest_sink()
                with self.assertRaisesRegex(ValueError, "empty bootstrap"):
                    sink.finish()
                raw = bytes(range(256)) * 4096
                sink.update(raw[:1023])
                sink.update(raw[1023:])
                with self.assertRaisesRegex(ValueError, "exceeds one project source"):
                    sink.update(b"x")
                self.assertEqual(sink.finish(), hashlib.sha256(raw).hexdigest())
                self.assertEqual([call.args[0] for call in calls.call_args_list], ["project_input"])
        finally:
            nva._snapshot_hash.reset(token)
        self.assertIsInstance(nva._digest_sink(), nva._NativeDigest)

    def test_streamed_json_matches_canonical_bytes(self):
        import hashlib
        import json

        value = {"z": ["\x00" * 256] * 400, "a": ["π", 42, None, False]}
        for order in (False, True):
            raw = json.dumps(value, sort_keys=order, separators=(",", ":")).encode()
            pages = []
            nva.write_artifact(value, pages.append, sort_keys=order)
            self.assertGreater(len(pages), 1)
            self.assertEqual(b"".join(pages), raw)
            self.assertEqual(nva.artifact_digest(value, sort_keys=order), hashlib.sha256(raw).hexdigest())

    def test_fragmented_digest_defers_full_final_page(self):
        import hashlib

        page = bytes(range(256)) * 1024
        for tail in (b"", b"x", page):
            digest = nva._NativeDigest()
            for chunk in (page[:1], page[1:], b"", tail):
                digest.update(chunk)
            self.assertEqual(digest.finish(), hashlib.sha256(page + tail).hexdigest())

    def test_digest_boundaries_and_chaining(self):
        import hashlib
        data = bytes(range(256)) * 2050
        for size in (0, 1, 55, 56, 63, 64, 65, 262143, 262144, 262145, 524344):
            with self.subTest(size=size):
                raw = data[:size]
                self.assertEqual(nva._sha256_hex(raw), hashlib.sha256(raw).hexdigest())


class ArtifactLayoutTests(unittest.TestCase):
    def test_bootstrap_templates_match_mncs_layout(self):
        import bootstrap_gen9 as bootstrap

        for key, expected in bootstrap._layout_bootstrap().items():
            with self.subTest(key=key):
                actual = bootstrap.run_tool("artifact_layout", bytes.fromhex(key))
                self.assertEqual(bytes(actual), expected.encode("ascii"))

    def test_seal_only_inserts_identity(self):
        import json
        for bounded in (False, True):
            target = nva._fragment(2, {}, bounded)
            self.assertEqual(json.dumps(target), json.dumps(target, sort_keys=True))
            for generic in (False, True):
                fields = dict(identity="$identity", fingerprint="fp", target=target, refs=[],
                              callables=[], generic=[{"name": "$digest"}], dag={"root": 0},
                              capabilities=[], exports=[], digest="sha256:example")
                content = nva._fragment(3, fields, generic)
                sealed = nva._fragment(3, fields, generic, True)
                self.assertEqual(list(sealed)[:3], ["schema_version", "artifact_id", "source"])
                self.assertEqual(sealed.pop("artifact_id"), fields["digest"])
                self.assertEqual(json.dumps(content), json.dumps(sealed))
                self.assertEqual(content["schema_version"], nva.ARTIFACT_SCHEMA_VERSION)
                self.assertEqual("generic_entrypoints" in content, generic)
                self.assertIs(content["code"]["mncs-selected-ssa"]["module"], fields["dag"])

    def test_schema_presence_and_order(self):
        fields = dict(identity="i", semantic="s", hir="h", records=[], finites=[], functions=[])
        for records in (False, True):
            for finites in (False, True):
                module = nva._fragment(1, fields, records, finites)
                expected = ["record_types"] if records else []
                if finites:
                    expected.append("finite_types")
                self.assertEqual(list(module)[4:-4], expected)


class StructureEncodingTests(unittest.TestCase):
    def test_branch_references_bind_once_in_order(self):
        tail = {"$v": 1, "$p": {"head": {"value": 9}, "tail": None}}
        args = {"$v": 1, "$p": {"head": {"value": 4}, "tail": tail}}
        payload = dict(condition=2, then_target=1, then_arguments=args, else_target=3, else_arguments=None)
        for disc in (2, "VmCondBranch"):
            term = nva._vm_terminator("$owner", {"$v": disc, "$p": payload})
            self.assertEqual(term, {"ConditionalBranch": dict(
                condition="$owner:v2", then_target="$owner:b1", then_arguments=["$owner:v4", "$owner:v9"],
                else_target="$owner:b3", else_arguments=[])})

    def test_unknown_structure_variants_fail_before_binding(self):
        for tag in (-1, 4, 2**64, "VmUnknown"):
            with self.assertRaises(ValueError):
                nva._vm_terminator("f", {"$v": tag, "$p": {}})
        with self.assertRaises(ValueError):
            nva._vm_bounded_iterations("f", [dict(domain_kind=3)])

    def test_instruction_defaults_are_private(self):
        fields = dict(identity="i", kind="$kind", inputs=[], output={"identity": "$identity"})
        first = nva._structure(6, fields)
        first["effects"].append("changed")
        second = nva._structure(6, fields)
        self.assertEqual(second["effects"], [])
        self.assertEqual(second["kind"], "$kind")
        self.assertIs(second["outputs"][0], fields["output"])


class InstructionPlanTests(unittest.TestCase):
    def test_bootstrap_plans_match_native_helpers(self):
        import bootstrap_gen9 as bootstrap

        bootstrap._verify_plans(bootstrap._plan_bootstrap())


    def test_all_wire_routes(self):
        routes = [1, 1, *([2] * 8), 1, 1, 3, 1, 1, 5, 1, 5, 1, 5, 5, 5, 1, 1, None, 1, 2, 2, 2, 2, 4]
        for op, expected in enumerate([None, *routes, None]):
            if expected is None:
                with self.assertRaisesRegex(ValueError, "unsupported VmInstruction"):
                    nva._instruction_plan(op)
            else:
                self.assertEqual(nva._instruction_plan(op).route, expected)

    def test_explicit_names_precede_schema(self):
        def name(text):
            return dict(valid=True, len=len(text), bytes=list(text.encode()))
        fields = {"$v": 1, "$p": dict(head=name("null"), tail=None)}
        inst = dict(opcode=20, op_code=5, ty=dict(nominal_identity=name("T")),
                    callee_identity=name("V"), field_names=fields)
        result = nva._vm_inst_kind(inst, fin_variants_by_id={"T": {5: ("other", ["schema"])}})
        self.assertEqual(result["FiniteConstruct"], dict(type_identity="T", variant_identity="V",
                                                        discriminant=5, payload_fields=["null"]))
        inst.update(opcode=22, from_ty=inst["ty"])
        tag = nva._vm_inst_kind(inst)["FiniteIsVariant"]
        self.assertNotIn("payload_fields", tag)
        self.assertEqual(tag["variant_identity"], "V")
        for opcode in (21, 22):
            with self.assertRaisesRegex(ValueError, "unknown finite discriminant"):
                nva._vm_inst_kind(dict(inst, opcode=opcode), fin_variants_by_id={"T": {}})

    def test_read_capability_validation(self):
        for raw in (b"1a", b"a-b", b"", b"\xc3\xa9", b"a\0"):
            with self.assertRaisesRegex(ValueError, "capability"):
                nva._instruction_plan(31, True, 1, capability=raw)
        self.assertEqual(nva._instruction_plan(31, True, 1, capability=b"_a9").fields, 1)


class InstructionEncodingTests(unittest.TestCase):
    def test_finite_constructor_binds_schema_after_encoding(self):
        inst = dict(opcode=20, op_code=0, callee_identity={"$v": "VINone"},
                    field_names=None, ty={"nominal_identity": {"$v": "VIIndex", "$p": {"index": 1}}})
        for names in ([], ["null", "π{}"], ["other", "null"]):
            result = nva._vm_inst_kind(inst, fin_by_index={1: "null{}"},
                                       fin_variants_by_id={"null{}": [("variant", names)]})
            expected = dict(type_identity="null{}", variant_identity="variant", discriminant=0)
            if names:
                expected["payload_fields"] = names
            self.assertEqual(result, {"FiniteConstruct": expected})

    def test_record_projection_requires_one_resolved_name(self):
        inst = dict(opcode=18, op_code=1, field_names=None,
                    from_ty={"nominal_identity": {"$v": "VIIndex", "$p": {"index": 0}}})
        with self.assertRaisesRegex(AssertionError, "exactly one field"):
            nva._vm_inst_kind(inst, rec_by_index={0: "r"})
        result = nva._vm_inst_kind(inst, rec_by_index={0: "r"}, rec_fields_by_id={"r": ["a", "b"]})
        self.assertEqual(result, {"RecordProject": {"type_identity": "r", "field": "b"}})

    def test_compact_operands_expand_only_after_validation(self):
        ty = dict(kind=4, bits=8, bound_kind=1, bound_value=4096, valid=True)
        inst = dict(opcode=19, op_code=1, imm_u64=4096, ty=ty)
        operands = ["v"]
        for code, count, error, reason in (
            (1, 16, ValueError, "invalid compact sequence operand run"),
            (1, 256, AssertionError, "length outside result bound"),
            (1, 4097, ValueError, "invalid compact sequence operand run"),
            (0, 4096, ValueError, "sequence operand count mismatch"),
        ):
            with self.subTest(code=code, count=count), self.assertRaisesRegex(error, reason):
                nva._vm_inst_kind(dict(inst, op_code=code, imm_u64=count), operands=operands)
            self.assertEqual(operands, ["v"])
        for count in (17, 256, 4096):
            operands = ["v"]
            exact = dict(inst, imm_u64=count, ty=dict(ty, bound_value=count))
            result = nva._vm_inst_kind(exact, operands=operands)
            self.assertEqual(result["SequenceConstruct"]["length"], count)
            self.assertEqual(operands, ["v"] * count)

    def test_cache_binds_both_conversion_slots_per_artifact(self):
        ref = {"$v": "VIIndex", "$p": {"index": 1}}
        inst = dict(opcode=11, from_ty=dict(kind=5, valid=True, nominal_identity=ref),
                    ty=dict(kind=7, valid=True, nominal_identity=ref))
        for suffix in ("{}π", "Second"):
            rec = "mncs:0.2:record-type:pkg::A" + suffix
            fin = "mncs:0.2:finite-type:pkg::B" + suffix
            result = nva._vm_inst_kind(inst, rec_by_index={1: rec}, fin_by_index={1: fin})
            self.assertIn(rec, str(result))
            self.assertIn(fin, str(result))


class ScalarCatalogueTests(unittest.TestCase):
    def _reproduce(self, module, dependencies=()):
        import json
        import os
        import subprocess
        import tempfile
        import gen9

        vm = Path(os.environ.get("MNCS_VM", gen9.ROOT.parent / "mncs-vm/target/release/mncs-vm"))
        if not gen9.GEN10_SEED.is_file() or not vm.is_file():
            self.skipTest("Gen 10 ELF and VM required")

        def decode(node):
            if "Record" in node:
                return dict(node["Record"]["fields"])
            if "Sequence" in node:
                return node["Sequence"]["elements"]
            if "Integer" in node:
                return node["Integer"]["value"]
            return node.get("Byte", node.get("Boolean", node))

        src = gen9.ROOT / "src/compiler" / (module + ".mncs")
        entry = f"mncs.compiler.{module}.v1::catalogue"
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "ops.vm"
            sources = [gen9.ROOT / "src/compiler" / (name + ".mncs") for name in dependencies] + [src]
            build = gen9.build([(f"{i:02}_{p.name}", p.read_bytes()) for i, p in enumerate(sources)],
                               "mncs:0.2:function:" + entry,
                               gen9.GEN10_SEED, vm, artifact)
            reply = subprocess.check_output([vm, "run", "--artifact", artifact, "--callable", entry], timeout=60)
        result = json.loads(reply, object_hook=decode)
        self.assertEqual(result["outcome"]["kind"], "completed")
        rows, = result["record"]["returned"]
        return dict(source_sha256=gen9.digest(src.read_bytes()), artifact_id=build["artifact_id"]), rows

    def test_vm_reproduces_c11_backend_policy(self):
        import json
        proof, rows = self._reproduce("c11_backend_policy")
        rows["declaration"] = json.loads(bytes(rows["declaration"]))
        rows["codes"] = [bytes(code).decode("ascii") for code in rows["codes"]]
        for rule in rows["rules"]:
            rule["tag"] = bytes(rule["tag"]).decode("ascii")
        expected = nva.SCALAR_CATALOGUE.with_name("c11_backend_policy.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **rows))
        self.assertEqual(rows["decisions"], [
            1 if mask & 3 else 2 if mask & 12 else 3 if mask & 16 else 4 if mask & 32 else 0
            for mask in range(64)])

    def test_vm_reproduces_admission_policy(self):
        import json
        proof, rows = self._reproduce("artifact_admission")
        expected = nva.SCALAR_CATALOGUE.with_name("artifact_admission.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **rows))
        self.assertEqual(rows, dict(depth=128, nodes=9000000, keys=[1, 0, 1, 2, 1, 0, 1, 0]))

    def test_vm_reproduces_provider_policy(self):
        import json
        proof, rows = self._reproduce("provider_product")
        for name in ("artifact", "evidence", "core", "product"):
            rows[name] = json.loads(bytes(rows[name]))
        expected = nva.SCALAR_CATALOGUE.with_name("provider_product.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **rows))
        self.assertEqual(rows["reuse"], [False] * 127 + [True])
        self.assertEqual(rows["publish"], [1, 2, 1, 2, 1, 2, 1, 3, 1, 2, 1, 2, 1, 2, 1, 0])

    def test_vm_reproduces_codec_catalogue(self):
        import json
        proof, groups = self._reproduce("c11_codec")
        forms = {bytes(row["name"]).decode("ascii"): bytes(row["text"]).decode("ascii")
                 for group in groups for row in group["forms"]}
        self.assertEqual(len(forms), sum(len(group["forms"]) for group in groups))
        expected = nva.SCALAR_CATALOGUE.with_name("c11_codec.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, forms=forms))

    def test_vm_reproduces_runtime_catalogue(self):
        import json
        proof, rows = self._reproduce("c11_runtime")
        rows["sections"] = ["".join(bytes(chunk).decode("ascii") for chunk in section["chunks"])
                            for section in rows["sections"]]
        expected = nva.SCALAR_CATALOGUE.with_name("c11_runtime.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **rows))

    def test_vm_reproduces_flow_catalogue(self):
        import json
        proof, groups = self._reproduce("c11_flow")
        for rows in groups.values():
            for row in rows:
                for key, value in row.items():
                    row[key] = bytes(value).decode("ascii")
        expected = nva.SCALAR_CATALOGUE.with_name("c11_flow.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **groups))

    def test_vm_reproduces_types_catalogue(self):
        import json
        proof, groups = self._reproduce("c11_types")
        for rows in groups.values():
            for row in rows:
                for key, value in row.items():
                    if isinstance(value, list):
                        row[key] = bytes(value).decode("ascii")
        expected = nva.SCALAR_CATALOGUE.with_name("c11_types.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **groups))

    def test_vm_reproduces_aggregate_bindings(self):
        import gen9
        import json
        proof, rows = self._reproduce("c11_bind", ("c11_aggregate",))
        proof["aggregate_sha256"] = gen9.digest((gen9.ROOT / "src/compiler/c11_aggregate.mncs").read_bytes())
        expected = nva.SCALAR_CATALOGUE.with_name("c11_bind.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, rules=rows))

    def test_vm_reproduces_aggregate_catalogue(self):
        import json
        proof, rows = self._reproduce("c11_aggregate")
        for row in rows:
            for field in ("tag", "variant", "item", "suffix"):
                row[field] = bytes(row[field]).decode("ascii")
            row["prefix"] = [bytes(line).decode("ascii") for line in row["prefix"]]
        expected = nva.SCALAR_CATALOGUE.with_name("c11_aggregate.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, rules=rows))

    def test_vm_reproduces_conversion_catalogue(self):
        import json
        proof, result = self._reproduce("c11_conversions")
        result["statements"] = [bytes(item).decode("ascii") for item in result["statements"]]
        expected = nva.SCALAR_CATALOGUE.with_name("c11_conversions.json")
        self.assertEqual(json.loads(expected.read_bytes()), dict(proof, **result))

    def test_vm_reproduces_bootstrap_catalogue(self):
        import json
        proof, rows = self._reproduce("scalar_ops")
        for row in rows:
            for key in ("tag", "field", "statement"):
                row[key] = bytes(row[key]).decode("ascii")
            for intent in ("expressions", "wrapping", "checked", "saturating", "signed_wrapping", "signed_checked", "signed_saturating"):
                row[intent] = [bytes(expr).decode("ascii") for expr in row[intent]]
            for op in row["ops"] + row["intents"]:
                for key in ("name", "token"):
                    op[key] = bytes(op[key]).decode("ascii")
        expected = dict(proof, families=rows)
        self.assertEqual(json.loads(nva.SCALAR_CATALOGUE.read_bytes()), expected)

    def test_rejects_unknown_family_members(self):
        for opcode, code in [(6, 9), (7, 6), (8, 1), (9, 3), (27, 5), (29, 4), (30, 7)]:
            with self.subTest(opcode=opcode, code=code), self.assertRaises(ValueError):
                nva._vm_inst_kind(dict(opcode=opcode, op_code=code))


class DecodeLongIdentityMapTests(unittest.TestCase):
    def test_empty_returns_empty_mapping(self) -> None:
        self.assertEqual(nva._decode_long_identity_map({}), {})
        self.assertEqual(
            nva._decode_long_identity_map({"long_identities": {"$v": "LINil", "$p": {}}}),
            {},
        )

    def test_multi_chunk_long_identity_reconstructs_and_resolves(self) -> None:
        key1 = "mncs:0.2:record-type-ref:pkg.main::LargeState"
        full1 = "mncs:0.2:record-type:pkg.main::LargeState::" + ("a%3Au64%3B" * 60)
        key2 = "mncs:0.2:record-type-ref:pkg.main::Wrapper"
        full2 = "mncs:0.2:record-type:pkg.main::Wrapper::inner%3A" + ("b" * 520) + "%3B"
        self.assertGreater(len(full1), 512)
        self.assertGreater(len(full2), 512)

        vm_emit_result = {
            "long_identities": {
                "$v": "LICons",
                "$p": {
                    "head": {
                        "key": _sem_id(key1),
                        "full_len": len(full1.encode("utf-8")),
                        "chunks": _identity_chunks(full1, chunk_size=128),
                    },
                    "tail": {
                        "$v": "LICons",
                        "$p": {
                            "head": {
                                "key": _sem_id(key2),
                                "full_len": len(full2.encode("utf-8")),
                                "chunks": _identity_chunks(full2, chunk_size=100),
                            },
                            "tail": {"$v": "LINil", "$p": {}},
                        },
                    },
                },
            }
        }
        decoded = nva._decode_long_identity_map(vm_emit_result)
        self.assertEqual(decoded, {key1: full1, key2: full2})
        self.assertEqual(nva._resolve_semantic_id_str(_sem_id(key1), decoded), full1)
        self.assertEqual(
            nva._resolve_semantic_id_str(_sem_id("mncs:0.2:record-type:pkg::Small::x"), decoded),
            "mncs:0.2:record-type:pkg::Small::x",
        )

    def test_mismatched_full_len_fails(self) -> None:
        key = "mncs:0.2:record-type-ref:pkg.main::Mismatch"
        full = "x" * 600
        vm_emit_result = {
            "long_identities": {
                "$v": "LICons",
                "$p": {
                    "head": {
                        "key": _sem_id(key),
                        "full_len": 599,
                        "chunks": _identity_chunks(full, chunk_size=200),
                    },
                    "tail": {"$v": "LINil", "$p": {}},
                },
            }
        }
        with self.assertRaises(AssertionError):
            nva._decode_long_identity_map(vm_emit_result)


class BodyTypeAggregateSequenceTests(unittest.TestCase):
    def test_kind_8_record_sequence_with_viindex_and_visome(self) -> None:
        rec_id = "mncs:0.2:record-type:pkg.main::Item::val%3Au64%3B"
        exact_vi_index = {
            "valid": True,
            "kind": 8,
            "nominal_identity": {"$v": "VIIndex", "$p": {"index": 3}},
            "bound_kind": 1,
            "bound_value": 16,
        }
        self.assertEqual(
            nva._body_type(
                exact_vi_index,
                record_names={rec_id: "ItemAlias"},
                rec_by_index={3: rec_id},
            ),
            {
                "sequence": {
                    "element": {"record": {"identity": rec_id, "name": "ItemAlias"}},
                    "bound": {"exact": 16},
                }
            },
        )

        upto_vi_some = {
            "valid": True,
            "kind": 8,
            "nominal_identity": {"$v": "VISome", "$p": {"value": _sem_id(rec_id)}},
            "bound_kind": 2,
            "bound_value": 32,
        }
        self.assertEqual(
            nva._body_type(upto_vi_some),
            {
                "sequence": {
                    "element": {"record": {"identity": rec_id, "name": "Item"}},
                    "bound": {"up_to": 32},
                }
            },
        )

    def test_kind_9_finite_sequence_with_viindex_and_visome(self) -> None:
        fin_id = "mncs:0.2:finite-type:pkg.main::StepState::Idle%2COk"
        exact_vi_index = {
            "valid": True,
            "kind": 9,
            "nominal_identity": {"$v": "VIIndex", "$p": {"index": 0}},
            "bound_kind": 1,
            "bound_value": 4,
        }
        self.assertEqual(
            nva._body_type(
                exact_vi_index,
                finite_names={fin_id: "StepState"},
                fin_by_index={0: fin_id},
            ),
            {
                "sequence": {
                    "element": {"finite": {"identity": fin_id, "name": "StepState"}},
                    "bound": {"exact": 4},
                }
            },
        )

        upto_vi_some = {
            "valid": True,
            "kind": 9,
            "nominal_identity": {"$v": "VISome", "$p": {"value": _sem_id(fin_id)}},
            "bound_kind": 2,
            "bound_value": 8,
        }
        self.assertEqual(
            nva._body_type(upto_vi_some),
            {
                "sequence": {
                    "element": {"finite": {"identity": fin_id, "name": "StepState"}},
                    "bound": {"up_to": 8},
                }
            },
        )

    def test_kind_8_and_9_reject_invalid_bounds_and_unresolved_indices(self) -> None:
        rec_id = "mncs:0.2:record-type:pkg.main::Item::val%3Au64%3B"
        fin_id = "mncs:0.2:finite-type:pkg.main::Mode::A"
        with self.assertRaises(AssertionError):
            nva._body_type(
                {
                    "valid": True,
                    "kind": 8,
                    "nominal_identity": {"$v": "VISome", "$p": {"value": _sem_id(rec_id)}},
                    "bound_kind": 1,
                    "bound_value": 0,
                }
            )
        with self.assertRaises(ValueError):
            nva._body_type(
                {
                    "valid": True,
                    "kind": 9,
                    "nominal_identity": {"$v": "VIIndex", "$p": {"index": 7}},
                    "bound_kind": 2,
                    "bound_value": 4,
                },
                fin_by_index={},
            )
        with self.assertRaises(ValueError):
            nva._body_type(
                {
                    "valid": True,
                    "kind": 9,
                    "nominal_identity": {"$v": "VISome", "$p": {"value": _sem_id(fin_id)}},
                    "bound_kind": 99,
                    "bound_value": 4,
                }
            )


if __name__ == "__main__":
    unittest.main()
