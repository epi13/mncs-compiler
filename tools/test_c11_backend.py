#!/usr/bin/env python3
"""Focused unit tests for the portable ISO C11 non-VM backend (`mncs-c11-0.1`)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import mncs_c11_backend as c11  # noqa: E402


class TestAdmission(unittest.TestCase):
    def decode(self, nodes, root=None):
        module = dict(nodes=nodes, root=len(nodes) - 1 if root is None else root)
        return c11.decode_dag_ssa_module({"code": {"mncs-selected-ssa": {"module": module}}})

    def test_postorder(self):
        self.assertEqual(self.decode([{"S": "a"}, {"N": {"I": "7"}}, {"O": [[0, 1]]}]), {"a": 7})
        with self.assertRaisesRegex(ValueError, "final"):
            self.decode(["N"], False)
        for ref in (-1, 1, True, 2):
            with self.assertRaisesRegex(ValueError, "backward"):
                self.decode(["N", {"A": [ref]}])
        with self.assertRaisesRegex(ValueError, "unreachable"):
            self.decode(["N", "N"])

    def test_key_order(self):
        for key in ("a", "b"):
            with self.assertRaisesRegex(ValueError, "sorted"):
                self.decode([{"S": key}, {"S": "a"}, {"O": [[0, 1], [1, 0]]}])
        with self.assertRaisesRegex(ValueError, "string node"):
            self.decode(["N", {"O": [[0, 0]]}])

    def test_summary_pages(self):
        # Boundary inside a node, followed by both prior and local edges.
        nodes = [{"S": "a"}, {"A": [0] * 4095}, {"A": [1, 0]}]
        self.assertEqual(self.decode(nodes), [["a"] * 4095, "a"])
        with self.assertRaisesRegex(ValueError, "sorted"):
            self.decode(nodes[:2] + [{"O": [[0, 1], [0, 1]]}])
        with self.assertRaisesRegex(ValueError, "string node"):
            self.decode(nodes[:2] + [{"O": [[1, 0]]}])
        with self.assertRaisesRegex(ValueError, "expansion"):
            self.decode(nodes[:2] + [{"A": [1] * 2200}])

    def test_graph_admission_before_binding(self):
        for root in (-1, False, 1 << 80, "0"):
            with self.assertRaisesRegex(ValueError, "final"):
                self.decode(["Null"], root)
        with self.assertRaisesRegex(ValueError, "final"):
            self.decode([])
        with self.assertRaisesRegex(ValueError, "unreachable"):
            self.decode(["Null", {"N": {"I": "invalid"}}, {"A": [0] * 8192}])
        with self.assertRaisesRegex(ValueError, "backward"):
            self.decode([{"N": {"I": "invalid"}}, {"A": [1]}])
        self.assertEqual(self.decode(["Null", {"A": [0] * 4094}]), [None] * 4094)

    def test_native_binding_priority(self):
        nodes = ["Null", "N", {"S": "x", "A": [99]}, {"N": {"I": "4", "F": "8"}},
                 {"N": {"F": "1.5"}}, {"B": 0, "O": [[7, 0]]}, {"N": 3}, {"raw": 8},
                 {"A": list(range(8)), "O": [[99, 99]]}]
        self.assertEqual(self.decode(nodes), [None, "N", "x", 4, 1.5, False, 3, {"raw": 8}])

    def test_decoder_bootstrap_projection(self):
        import gzip
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        name = "artifact_decode"
        proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "decoder"
            with patch.object(bootstrap_gen9, "run_tool", side_effect=AssertionError("recursive decoder")):
                bootstrap_gen9.emit_seed(exe, name, proof, proof["target"], name, 1_000_000)
            self.assertEqual(gen9.digest(exe.read_bytes()), proof["elf_sha256"])
        seed = gzip.decompress((ROOT / "artifacts/gen9/artifact_decode.artifact.json.gz").read_bytes())
        module = c11.decode_dag_ssa_module(json.loads(seed))
        source = c11.C11Emitter(module).emit_runtime_binary(proof["target"]).encode()
        self.assertEqual(source, gzip.decompress((ROOT / "bootstrap/artifact_decode.c.gz").read_bytes()))

    def test_renderer_bootstrap_projection(self):
        import gzip
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        name = "c11_render"
        proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "renderer"
            with patch.object(bootstrap_gen9, "run_tool", side_effect=AssertionError("recursive renderer")):
                bootstrap_gen9.emit_seed(exe, name, proof, proof["target"], name, 1_000_000)
            self.assertEqual(gen9.digest(exe.read_bytes()), proof["elf_sha256"])
        seed = gzip.decompress((ROOT / "artifacts/gen9/c11_render.artifact.json.gz").read_bytes())
        module = c11.decode_dag_ssa_module(json.loads(seed))
        source = c11.C11Emitter(module).emit_runtime_binary(proof["target"], byte_page=True).encode()
        self.assertEqual(source, gzip.decompress((ROOT / "bootstrap/c11_render.c.gz").read_bytes()))

    def test_codec_visit_bootstrap_projection(self):
        import gzip
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        name = "c11_codec_visit"
        proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "renderer"
            with patch.object(bootstrap_gen9, "run_tool", side_effect=AssertionError("recursive codec walker")):
                bootstrap_gen9.emit_seed(exe, name, proof, proof["target"], name, 2_000_000)
            self.assertEqual(gen9.digest(exe.read_bytes()), proof["elf_sha256"])
        seed = gzip.decompress((ROOT / "artifacts/gen9/c11_codec_visit.artifact.json.gz").read_bytes())
        module = c11.decode_dag_ssa_module(json.loads(seed))
        source = c11.C11Emitter(module).emit_runtime_binary(proof["target"], byte_page=False).encode()
        self.assertEqual(source, gzip.decompress((ROOT / "bootstrap/c11_codec_visit.c.gz").read_bytes()))

    def test_limits(self):
        chain = ["N"] + [{"A": [i]} for i in range(128)]
        self.decode(chain[:-1])
        with self.assertRaisesRegex(ValueError, "expansion"):
            self.decode(chain)
        doubling = ["N"] + [{"A": [i, i]} for i in range(23)]
        self.decode(doubling[:-1])
        with self.assertRaisesRegex(ValueError, "expansion"):
            self.decode(doubling)


class TestC11Backend(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_recursive_wire_round_trip(self):
        import struct
        entry = "mncs:0.2:function:t::echo"
        ref = {"finite": {"identity": "List"}}
        schema = {"identity": "List", "variants": [
            {"discriminant": 0, "payload": []},
            {"discriminant": 1, "payload": [["head", "byte"], ["tail", ref]]}]}
        arg = {"identity": "x", "ty": ref}
        mod = {"finite_types": [schema], "functions": [{
            "identity": "mncs:0.4:ssa:function:t::echo", "semantic_identity": entry,
            "inputs": [arg], "outputs": [arg], "blocks": [{"identity": "b0", "parameters": [],
            "instructions": [], "terminator": {"Return": {"values": ["x"]}}}]}]}
        source = c11.C11Emitter(mod).emit_runtime_binary(entry)
        with tempfile.TemporaryDirectory() as directory:
            exe, data = Path(directory) / "echo", Path(directory) / "input"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=source.encode(), check=True)
            data.write_bytes(struct.pack("<QBQBQ", 1, 255, 1, 7, 0))
            result = json.loads(subprocess.check_output([exe, data]))
            self.assertEqual(result["value"], {"disc": 1, "payload": {"head": 255, "tail":
                             {"disc": 1, "payload": {"head": 7, "tail": {"disc": 0}}}}})
            for bad in [struct.pack("<Q", 2), struct.pack("<QB", 1, 9)]:
                data.write_bytes(bad)
                self.assertEqual(subprocess.run([exe, data], capture_output=True).returncode, 42)

    def test_body_seed_plans_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        run = bootstrap_gen9.run_tool
        page = c11._body_page
        requests = {}

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_body", "recursive body bootstrap")
            return run(name, data)

        def capture(request, seed):
            result = page(request, seed)
            if seed:
                requests[request] = result
            return result

        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch), \
                patch.object(c11, "_body_page", capture):
            for name in ("c11_body", "c11_driver", "c11_codec_walk", "c11_register", "c11_declaration", "c11_frame", "c11_transfer", "c11_constant",
                         "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(len(requests), len(c11._body_bootstrap()))
        for request, expected in requests.items():
            self.assertEqual(page(request, False), expected)

    def test_statement_pages_keep_function_and_line_boundaries(self):
        row = c11._Statement("{out} = ({type}){a} + {b};", "v_2", "uint64_t", "v_0", "v_1", True)
        expected = "    v_2 = (uint64_t)v_0 + v_1;"
        sizes = [0, 1, 4094, 2, 8193, 0]
        functions = (["start"] + [row] * n + ["end"] for n in sizes)
        self.assertEqual(list(c11._render_functions(functions)),
                         ["\n".join(["start"] + [expected] * n + ["end"]) for n in sizes])

    def test_native_signature_across_render_pages(self):
        emitter = c11.C11Emitter({"functions": []})
        emitter.fn_c_names["wide"] = "wide"
        for size in (0, 1, 4097):
            fn = {"identity": "wide", "inputs": [{"ty": "bool"}] * size}
            parts = emitter._signature_parts(fn)
            args = ", ".join(f"bool arg_{i}" for i in range(size)) or "void"
            self.assertEqual(next(c11._render_functions([parts], separator="")), f"static void wide({args})")

    def test_native_transfer_crosses_move_pages(self):
        operands = [(f"src_{16-i}", f"dest_{i}", "bool") for i in range(17)]
        rows = list(c11._transfer_lines("Branch", 0, 17, 17, False, target="23", operands=operands))
        lines = next(c11._render_functions([rows])).splitlines()
        self.assertEqual(lines[1:18], [f"        bool _b_{i} = src_{16-i};" for i in range(17)])
        self.assertEqual(lines[18:35], [f"        dest_{i} = _b_{i};" for i in range(17)])
        self.assertEqual(lines[-1], "    goto blk_23;")

    def test_invalid_statement_page_is_not_published(self):
        for bad in ("{unknown}", "{", "}", "{out}", "{a{b}}"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid C11 statement"):
                list(c11._render_functions([[c11._Statement("ok"), c11._Statement(bad)]]))

    def test_body_schedule_spans_pages(self):
        blocks = [{"identity": i} for i in range(513)]
        labels = [1] + [0] * 511 + [1]
        resets = bytearray(513)
        resets[254] = resets[512] = 1
        entries = {0: [(1, resets)], 2: [(3, resets)], 512: [(4, bytearray(513))]}
        self.assertEqual(list(c11._body_actions(blocks, labels, entries, 17, 8, 513, False)),
                         [(1, 0), (2, 17), (3, 8), (4, 513), (5, 0), (6, 0),
                          (7, 254), (7, 512), (8, 1), (9, 0), (6, 512), (8, 4),
                          (9, 512), (10, 0)])

    def test_driver_seed_plans_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        run = bootstrap_gen9.run_tool
        page = c11._driver_plan
        requests = {}

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_driver", "recursive driver bootstrap")
            return run(name, data)

        def capture(request, seed):
            result = page(request, seed)
            if seed:
                requests[request] = result
            return result

        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch), \
                patch.object(c11, "_driver_plan", capture):
            for name in ("c11_driver", "c11_codec_walk", "c11_register", "c11_declaration", "c11_frame", "c11_transfer", "c11_constant",
                         "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(len(requests), len(c11._driver_bootstrap()))
        for request, expected in requests.items():
            self.assertEqual(page(request, False), expected)

    def test_codec_seed_plans_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        run = bootstrap_gen9.run_tool
        # The integrated walker must bootstrap without dispatching a
        # separate planner. Check the historical projection independently.
        def dispatch(name, data):
            self.assertNotEqual(name, "c11_codec_walk", "recursive codec bootstrap")
            return run(name, data)

        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_codec_walk", "c11_register", "c11_declaration", "c11_frame", "c11_transfer", "c11_constant",
                         "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        plans = c11._verified_catalogue("c11_codec_walk", "1907d1bcb277526cbe975b184cc627df95bfc99936edb6a5fb2aed5ca60b607b")["plans"]
        for request, expected in plans.items():
            actions = run("c11_codec_walk", bytes.fromhex(request))
            actual = [[a["op"], bytes(a["form"]).decode("ascii"), a["spaces"]] for a in actions if a["op"]]
            self.assertEqual(actual, expected)

    def test_registration_seed_pages_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        run = bootstrap_gen9.run_tool
        page = c11._registration_page
        requests = {}

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_register", "recursive registration bootstrap")
            return run(name, data)

        def capture(request, seed):
            result = page(request, seed)
            if seed:
                requests[request] = result
            return result

        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch), \
                patch.object(c11, "_registration_page", capture):
            for name in ("c11_register", "c11_declaration", "c11_frame", "c11_transfer", "c11_constant",
                         "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(len(requests), len(c11._registration_bootstrap()))
        for request, expected in requests.items():
            self.assertEqual(tuple(run("c11_register", request)), expected)

    def test_registration_preserves_first_definition_across_pages(self):
        values = [{"identity": f"v{i}", "ty": "byte"} for i in range(1025)]
        duplicate = {"identity": "v0", "ty": "bool"}
        fn = {"inputs": values[:1], "blocks": [{"parameters": values[1:512],
              "instructions": [{"outputs": [duplicate, *values[512:], duplicate]}]}]}
        self.assertEqual(list(c11._registrations(fn, False)), list(enumerate(values)))

    def test_declaration_seed_layouts_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        layouts = c11._declaration_bootstrap()
        for request, expected in layouts.items():
            actual = bootstrap_gen9.run_tool("c11_declaration", bytes.fromhex(request))
            self.assertEqual([bytes(actual[k]).decode("ascii") for k in c11._Declaration._fields], expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_declaration", "recursive declaration bootstrap")
            return run(name, data)

        c11._declaration.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_declaration", "c11_frame", "c11_transfer", "c11_constant", "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._declaration.cache_info().currsize, len(layouts))

    def test_frame_seed_pages_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        pages = c11._frame_bootstrap()
        for request, expected in pages.items():
            actual = bootstrap_gen9.run_tool("c11_frame", bytes.fromhex(request))
            self.assertEqual([[bytes(r["name"]).decode("ascii"), bytes(r["text"]).decode("ascii")] for r in actual], expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_frame", "recursive frame bootstrap")
            return run(name, data)

        c11._frame_page.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_frame", "c11_transfer", "c11_constant", "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._frame_page.cache_info().currsize, len(pages))

    def test_transfer_seed_pages_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        pages = c11._transfer_bootstrap()
        for request, expected in pages.items():
            actual = bootstrap_gen9.run_tool("c11_transfer", bytes.fromhex(request))
            self.assertEqual([actual["error"], actual["cursor"], bytes(actual["text"]).decode("ascii")], expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_transfer", "recursive transfer bootstrap")
            return run(name, data)

        c11._transfer_page.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_transfer", "c11_constant", "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._transfer_page.cache_info().currsize, len(pages))

    def test_constant_seed_forms_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        constants = c11._constant_bootstrap()
        for request, expected in constants.items():
            actual = bootstrap_gen9.run_tool("c11_constant", bytes.fromhex(request))
            self.assertEqual([bytes(actual["text"]).decode("ascii"), actual["byte_literal"]], expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_constant", "recursive constant bootstrap")
            return run(name, data)

        c11._constant_statement.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_constant", "c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._constant_statement.cache_info().currsize, len(constants))

    def test_rule_seed_indices_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        indices = c11._rule_bootstrap()
        for request, expected in indices.items():
            actual = bootstrap_gen9.run_tool("c11_rule", bytes.fromhex(request))
            self.assertEqual(actual, expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_rule", "recursive rule bootstrap")
            return run(name, data)

        c11._aggregate_rule.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_rule", "c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._aggregate_rule.cache_info().currsize, len(indices))

    def test_scalar_seed_statements_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        statements = c11._scalar_bootstrap()
        for request, expected in statements.items():
            actual = bootstrap_gen9.run_tool("c11_scalar", bytes.fromhex(request))
            self.assertEqual(bytes(actual).decode("ascii"), expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_scalar", "recursive scalar bootstrap")
            return run(name, data)

        c11._scalar_statement.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_scalar", "c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 3_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._scalar_statement.cache_info().currsize, len(statements))

    def test_integer_seed_statements_and_cold_build(self):
        import bootstrap_gen9
        import gen9
        from unittest.mock import patch
        statements = c11._integer_bootstrap()
        for request, expected in statements.items():
            actual = bootstrap_gen9.run_tool("c11_integer", bytes.fromhex(request))
            self.assertEqual(bytes(actual).decode("ascii"), expected)
        run = bootstrap_gen9.run_tool

        def dispatch(name, data):
            self.assertNotEqual(name, "c11_integer", "recursive integer bootstrap")
            return run(name, data)

        c11._integer_statement.cache_clear()
        with tempfile.TemporaryDirectory() as directory, patch.object(bootstrap_gen9, "run_tool", dispatch):
            for name in ("c11_integer", "artifact_order", "c11_schedule", "artifact_digest"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 2_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._integer_statement.cache_info().currsize, len(statements))

    def test_integer_refuses_invalid_selectors(self):
        for op, mode, bits in (("and", "checked", 32), ("add", "unknown", 1),
                               ("mul", "wrapping", 0), ("or", "wrapping", 65),
                               ("invalid", "checked", 64)):
            with self.assertRaises(c11.C11LoweringError):
                c11._integer_statement(op, mode, bits, False, False, False, False)

    def test_schedule_seed_and_sorter_reproduce_native_pages(self):
        from unittest.mock import patch
        import bootstrap_gen9
        import gen9
        pages = c11._schedule_catalogue()
        for request, result in pages.items():
            self.assertEqual(bootstrap_gen9.run_tool("c11_schedule", bytes.fromhex(request)), result)
        c11._schedule_page.cache_clear()
        run = bootstrap_gen9.run_tool

        def bootstrap_only(tool, request):
            self.assertIn(tool, ("artifact_decode", "c11_render", "c11_codec_visit"), "recursive ordering bootstrap")
            return run(tool, request)

        with tempfile.TemporaryDirectory() as directory, patch.object(
                bootstrap_gen9, "run_tool", side_effect=bootstrap_only):
            for name in ("c11_schedule", "artifact_order"):
                proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
                binary = Path(directory) / name
                bootstrap_gen9.emit_seed(binary, name, proof, proof["target"], name, 1_000_000)
                self.assertEqual(gen9.digest(binary.read_bytes()), proof["elf_sha256"])
        self.assertEqual(c11._schedule_page.cache_info().currsize, len(pages))

    def test_schedule_pages_preserve_labels_and_resets(self):
        targets = [512] * 1024 + [7, 1024]
        labels = c11._marks(1025, targets, False)
        self.assertEqual([i for i, mark in enumerate(labels) if mark], [0, 7, 512, 1024])
        with self.assertRaisesRegex(c11.C11LoweringError, "unknown branch target"):
            c11._marks(1025, targets + [1025], False)
        candidates = [(i, i) for i in range(513)]
        resets = c11._marks(513, [512] * 1024 + [7, 8], False, candidates, 7)
        self.assertEqual([i for i, mark in enumerate(resets) if mark], [8, 512])

    def test_recursive_roots_across_pages_and_batches(self):
        graph = {i: {i + 1} for i in range(520)}
        graph[520] = {1, 521}
        graph[521] = {999}
        graph[522] = {522}
        roots = list(range(65)) + [520, 521, 522]
        self.assertEqual(c11._recursive_roots(graph, roots), set(roots) - {0, 521})

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_binary_byte_result(self):
        import struct
        entry = "mncs:0.2:function:t::bytes"
        seq = {"sequence": {"element": "byte", "bound": {"up_to": 8}}}
        arg = {"identity": "data", "ty": seq}
        fn = {"identity": "mncs:0.4:ssa:function:t::bytes", "semantic_identity": entry,
              "inputs": [arg], "outputs": [arg], "blocks": [{"identity": "b0", "parameters": [],
              "instructions": [], "terminator": {"Return": {"values": ["data"]}}}]}
        source = c11.C11Emitter({"functions": [fn]}).emit_runtime_binary(entry, raw_bytes=True)
        with tempfile.TemporaryDirectory() as directory:
            exe, data = Path(directory) / "bytes", Path(directory) / "input"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=source.encode(), check=True)
            for payload in (b"", bytes([0, 10, 13, 255]), bytes(range(8))):
                data.write_bytes(struct.pack("<Q", len(payload)) + payload)
                self.assertEqual(subprocess.check_output([exe, data]), payload)
            data.write_bytes(struct.pack("<Q", 0) + b"x")
            self.assertNotEqual(subprocess.run([exe, data], capture_output=True).returncode, 0)

    def test_portable_storage_boundaries(self):
        for width in range(1, 65):
            size = max(8, 1 << (width - 1).bit_length())
            self.assertEqual(c11._int_c_type(width, True), f"int{size}_t")
            self.assertEqual(c11._int_c_type(width, False), f"uint{size}_t")
        with self.assertRaisesRegex(ValueError, "REFUSED_NON_PORTABLE_ABI"):
            c11._int_c_type(65, False)

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_byte_sequence_predicates_use_unsigned_live_prefix(self):
        import operator
        entry = "mncs:0.2:function:t::compare"
        seq = {"sequence": {"element": "byte", "bound": {"up_to": 8}}}
        args = [{"identity": k, "ty": seq} for k in ("left", "right")]
        out = {"identity": "result", "ty": "bool"}
        body = {"predicate": "eq"}
        op = {"kind": {"ByteSequenceCompare": body}, "inputs": ["left", "right"], "outputs": [out]}
        mod = {"functions": [{"identity": "mncs:0.4:ssa:function:t::compare", "semantic_identity": entry,
                 "inputs": args, "outputs": [out], "blocks": [{"identity": "b0", "parameters": [],
                 "instructions": [op], "terminator": {"Return": {"values": ["result"]}}}]}]}
        with tempfile.TemporaryDirectory() as directory:
            exe, data = Path(directory) / "compare", Path(directory) / "input"
            for pred in ("eq", "ne", "lt", "le", "gt", "ge"):
                body["predicate"] = pred
                source = c11.C11Emitter(mod).emit_runtime_binary(entry)
                subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                               input=source.encode(), check=True)
                for left, right in [(b"", b""), (b"", b"x"), (b"x", b""), (b"abc", b"abc"),
                                    (b"ab", b"abc"), (b"a\x00\x80", b"a\x00\x7f"), (b"z", b"aa")]:
                    data.write_bytes(b"".join(len(x).to_bytes(8, "little") + x for x in (left, right)))
                    result = json.loads(subprocess.check_output([exe, data]))
                    self.assertEqual(result, {"status": "ok", "value": getattr(operator, pred)(left, right)})
        body["predicate"] = "unknown"
        with self.assertRaises(c11.C11LoweringError):
            c11.C11Emitter(mod).emit_runtime_binary(entry)

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_float_catalogue_matches_frozen_runtime(self):
        ty = {"float": {"bits": 64}}
        functions, cases = [], []
        for tag, key, helper, ops in [
            ("Float", "operator", "op", ("add", "sub", "mul", "div")),
            ("FloatCompare", "predicate", "cmp", ("eq", "ne", "lt", "le", "gt", "ge")),
            ("FloatIntrinsic", "function", "intrinsic", ("sin", "cos", "neg")),
        ]:
            for op in ops:
                entry = "mncs:0.2:function:t::" + op
                names = ["a"] if tag == "FloatIntrinsic" else ["a", "b"]
                out = {"identity": "r", "ty": "bool" if tag == "FloatCompare" else ty}
                ins = {"kind": {tag: {key: op}}, "inputs": names, "outputs": [out]}
                functions.append({"identity": "mncs:0.4:ssa:function:t::" + op, "semantic_identity": entry,
                                  "inputs": [{"identity": n, "ty": ty} for n in names], "outputs": [out],
                                  "blocks": [{"identity": "b0", "parameters": [], "instructions": [ins],
                                              "terminator": {"Return": {"values": ["r"]}}}]})
                cases.append((entry, helper, op, ", ".join(names)))
        emitter = c11.C11Emitter({"functions": functions})
        source = emitter.emit_embedded_entry(cases[0][0])
        for helper in ("op", "cmp", "intrinsic"):
            self.assertNotIn("mncs_f64_" + helper + "(", source)
        source += c11.runtime_catalogue()["sections"][1] + c11.runtime_catalogue()["sections"][3]
        main = ["int main(int argc, char **argv) {",
                "double a = strtod(argv[2], NULL), b = strtod(argv[3], NULL), r;",
                "switch (atoi(argv[1])) {"]
        for index, (entry, helper, op, args) in enumerate(cases):
            call = emitter.fn_c_names[entry]
            main.append(f'case {index}: r = argc == 4 ? {call}({args}) : mncs_f64_{helper}("{op}", {args}); break;')
        main.append('default: abort(); } printf("%" PRIu64, mncs_f64_to_bits(r)); return 0; }')
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "floats"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                            "-Werror", "-x", "c", "-", "-lm", "-o", exe],
                           input=(source + "\n".join(main)).encode(), check=True)
            for index, (entry, _, _, _) in enumerate(cases):
                for a, b in [("0", "-0"), ("-0", "0"), ("-1.5", "2"), ("1", "1"), ("1e308", "1e308"),
                             ("1e308", "1e-308"), ("inf", "1"), ("1", "-inf"), ("nan", "0")]:
                    args = [exe, str(index), a, b]
                    old = subprocess.run(args + ["reference"], capture_output=True)
                    new = subprocess.run(args, capture_output=True)
                    with self.subTest(entry=entry, a=a, b=b):
                        self.assertIn(old.returncode, (0, 42))
                        self.assertEqual((new.returncode, new.stdout), (old.returncode, old.stdout))

    def test_scalar_templates_reject_unknown_operations_and_wrong_arity(self):
        for tag, body in [("Float", {"operator": "pow"}), ("FloatCompare", {"predicate": "invalid"}),
                          ("FloatIntrinsic", {"function": "cos"})]:
            mod = self.add_one_module()
            mod["functions"][0]["blocks"][0]["instructions"][1]["kind"] = {tag: body}
            with self.subTest(tag=tag), self.assertRaises(c11.C11LoweringError):
                c11.C11Emitter(mod).emit_runtime_binary("mncs:0.2:function:t::add1")

    def test_invalid_boolean_and_shift_operations_fail_closed(self):
        for tag, field in [("BooleanCompare", "predicate"), ("BooleanOp", "operator"), ("ByteShift", "operator")]:
            mod = self.add_one_module()
            mod["functions"][0]["blocks"][0]["instructions"][1]["kind"] = {tag: {field: "unknown"}}
            with self.subTest(tag=tag), self.assertRaises(c11.C11LoweringError):
                c11.C11Emitter(mod).emit_runtime_binary("mncs:0.2:function:t::add1")

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_copy_uses_live_destination_and_preserves_source(self):
        seq = {"sequence": {"element": "byte", "bound": {"up_to": 8}}}
        num = {"integer": {"signed": False, "bits": 64}}
        args = [dict(identity=name, ty=ty) for name, ty in
                [("dst", seq), ("start", num), ("src", seq), ("offset", num), ("count", num)]]
        out = dict(identity="result", ty=seq)
        op = dict(kind={"SequenceCopy": {"dst_bound": {"up_to": 8}}},
                  inputs=[x["identity"] for x in args], outputs=[out])
        entry = "mncs:0.2:function:t::copy"
        mod = {"functions": [{"identity": "mncs:0.4:ssa:function:t::copy", "semantic_identity": entry,
                "inputs": args, "outputs": [out], "blocks": [{"identity": "b0", "parameters": [],
                "instructions": [op], "terminator": {"Return": {"values": ["result"]}}}]}]}
        source = c11.C11Emitter(mod).emit_embedded_entry(entry)
        source += """
int main(int argc, char **argv) {
    uint8_t bytes[] = {1,2,3,4};
    mncs_input_0 in = {0};
    in.data = bytes; in.len = 4;
    if (argc != 4) return 1;
    mncs_result out = mncs_entry(in, strtoull(argv[1], NULL, 10), in,
                                  strtoull(argv[2], NULL, 10), strtoull(argv[3], NULL, 10));
    if (memcmp(bytes, (uint8_t[]){1,2,3,4}, 4) || out.len != 4) return 1;
    return fwrite(out.data, 1, 4, stdout) == 4 ? 0 : 1;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "copy"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                            "-Werror", "-x", "c", "-", "-lm", "-o", exe],
                           input=source.encode(), check=True)
            for args, expected in [((1, 0, 3), [1, 1, 2, 3]), ((0, 1, 3), [2, 3, 4, 4]),
                                   ((4, 4, 0), [1, 2, 3, 4])]:
                self.assertEqual(subprocess.check_output([exe, *map(str, args)]), bytes(expected))
            for args in [(4, 0, 1), (3, 0, 2), (5, 0, 0), (0, 3, 2), (2**64 - 1, 0, 1)]:
                trap = subprocess.run([exe, *map(str, args)], capture_output=True)
                self.assertEqual(trap.returncode, 42)
                self.assertEqual(json.loads(trap.stdout)["detail"], "span copy out of bounds")

    def test_aggregate_binding_plan_variants(self):
        rules, lookup = c11.aggregate_catalogue()
        for rule in rules:
            for key in ("fields", "capacity", "raw_capacity", "optional_fields", "boxed",
                        "length", "call", "disc", "field", "element"):
                self.assertEqual(rule[key], lookup[rule["tag"]][key], (rule["tag"], key))

    def test_aggregate_binding_opaque_text(self):
        emitter = c11.C11Emitter({"functions": []})
        lines = []
        emitter._emit_aggregate(lines, "RecordConstruct", {"field_names": ["{value}"]},
                                ["x"], {"x": "v_{out}"}, {}, "r", "T", {})
        self.assertEqual(next(c11._render_functions([lines])).splitlines()[-1], "    r.f_{value} = v_{out};")
        emitter.seq_info["S"] = ("uint8_t", "byte", 2)
        emitter._emit_aggregate(lines, "SequenceConstruct", {"length": 2},
                                ["x", "y"], {"x": "a", "y": "b"}, {}, "s", "S", {"x": 0, "y": 255})
        self.assertEqual(next(c11._render_functions([lines])).splitlines()[3], "    static uint8_t _sd_2[] = {0, 255};")

    def test_aggregate_fragments_cross_pages(self):
        emitter = c11.C11Emitter({"functions": []})
        emitter.fn_c_names["f"] = "call_f"
        names = {i: f"v_{i}" for i in range(4097)}
        rows = [c11._Statement("x")] * 4095
        emitter._emit_aggregate(rows, "Call", {"function": "f"}, list(names), names, {}, "result", "T", {})
        emitter.seq_info["S"] = ("uint8_t", "byte", len(names))
        literals = {i: i % 256 for i in names}
        emitter._emit_aggregate(rows, "SequenceConstruct", {"length": len(names)},
                                list(names), names, {}, "seq", "S", literals)
        rendered = next(c11._render_functions([rows])).splitlines()
        self.assertEqual(rendered[4095], "    result = call_f(" + ", ".join(names.values()) + ");")
        self.assertEqual(rendered[4097], "    static uint8_t _sd_4096[] = {" +
                         ", ".join(map(str, literals.values())) + "};")
        self.assertEqual(rendered[-1], "    seq.data = _sd_4096;")

    def test_named_codec_forms(self):
        values = dict(x="arg", ct="T", field="{x}", i=22, d=3, helper="H", s="S", base="val->", child="node")
        catalogue = c11._verified_catalogue("c11_codec", "c89a6556ff06e97ae632345bd140c9b6987b4d42c75ff6986ba7766b0f4b4a0f")
        forms = [c11._Form(text, values) for text in catalogue["forms"].values()]
        actual = c11._render_forms(forms)
        for form in forms:
            self.assertEqual(actual[id(form)], form.text.format(**values))

    def test_native_paths_cross_blocks_and_pages(self):
        from unittest.mock import patch
        import bootstrap_gen9
        root = c11._Form("{x}", dict(x="λ{field}"))
        rows = [root] + [c11._Form("{x}", dict(x=root)) for _ in range(4095)]
        rows.append(c11._Form("{a}:{b}", dict(a=rows[-1], b=rows[63])))
        rows.append(c11._Form("({x})", dict(x=rows[-1])))
        run = bootstrap_gen9.run_tool
        pages = []

        def capture(name, payload):
            raw = run(name, payload)
            self.assertNotIn(b"\0", raw[1:])
            pages.append(raw.count(b"\xff"))
            return raw

        with patch.object(bootstrap_gen9, "run_tool", capture):
            output = c11._render_forms(rows)
        self.assertEqual(output[id(rows[-1])], "(λ{field}:λ{field})")
        self.assertEqual(pages, [4096, 2])

    def test_codec_visit_resumes_deep_and_wide_graphs(self):
        leaf = c11._CodecNode("byte", {})
        chain = [c11._CodecNode("sequence", {}, i + 1) for i in range(600)] + [leaf]
        events = list(c11._codec_events(chain, set(), False))
        self.assertEqual([e["op"] for e in events], [1, 2] * 600 + [1] * 601)
        self.assertEqual(events[1200]["context"]["slot"], 600)
        self.assertEqual(events[1200]["context"]["margin"], 2400)
        self.assertEqual(events[-1]["context"]["margin"], 0)
        root = c11._CodecNode("record", {}, base=1, count=4097)
        field = c11._CodecNode("field", {}, target=4098)
        graph = [root] + [field] * 4097 + [leaf]
        events = list(c11._codec_events(graph, set(), True))
        self.assertEqual([e["op"] for e in events], [1] + [2, 1] * 4097)
        self.assertEqual([e["context"]["field"] for e in events[1::2]], list(range(1, 4098)))

    def test_codec_scan_resumes_before_tail_variant(self):
        root = c11._CodecNode("finite", {"helper": "H"}, base=1, count=520)
        graph = [root] + [c11._CodecNode("variant", {})] * 519
        graph += [c11._CodecNode("variant", {}, base=521, count=1), c11._CodecNode("payload", {}, target=0)]
        events = list(c11._codec_events(graph, set(), False))
        self.assertTrue(any(b"_close_depth" in bytes(e["text"]) for e in events))
        tail, = [e for e in events if e["op"] == 8]
        self.assertEqual(tail["context"], dict(body=1, field=521, variant=520, slot=0, owner=0,
                                               absolute=True, margin=16))
        self.assertIn(b"{field}", bytes(tail["auxiliary"]))

    def test_spill_schedule_tracks_only_used_slots(self):
        root = c11._Form("{x}", dict(x="wide"))
        child = c11._Form("{x}", dict(x=root))
        sibling = c11._Form("{y}", dict(x=child, y="independent"))
        joined = c11._Form("{a}{b}{a}", dict(a=child, b=sibling))
        rows = [(root, "", "\0x\0"), (child, "", "\0x\0"), (sibling, "", "\0y\0"),
                (joined, "", "\0a\0\0b\0\0a\0")]
        batches = list(c11._spill_schedule(rows))
        self.assertEqual([[item[3] for item in batch] for batch in batches],
                         [[("x",), ("y",)], [("x",)], [("a", "b", "a")]])
        with self.assertRaises(ValueError):
            list(c11._spill_schedule([(root, "", "\0missing\0")]))
        with self.assertRaises(ValueError):
            list(c11._spill_schedule([(root, "", "\0x")]))

    def test_spill_schedule_full_page_depth(self):
        prior = "first"
        pending = []
        for _ in range(4096):
            prior = c11._Form("{x}", dict(x=prior))
            pending.append((prior, "", "\0x\0"))
        batches = list(c11._spill_schedule(pending))
        self.assertEqual(len(batches), 4096)
        self.assertIs(batches[-1][0][0], prior)

    def test_wide_slots_cross_byte_and_page_boundaries(self):
        # The first UTF-8 sequence straddles two slices. A repeated slot
        # crosses the 4096-row boundary in a single logical expression.
        x = ("a" * 255 + "λ{arg}\0x\0") * 2100
        y = "{x}\0y\0"
        form = c11._Form("({x}){y}{x}", dict(x=x, y=y))
        child = c11._Form("[{path}]", dict(path=form))
        actual = c11._render_forms([form, child])
        self.assertEqual(actual[id(child)], "[(" + x + ")" + y + x + "]")

    def test_nested_codec_references_cross_pages(self):
        field = "Ω{x}\0base\0" * 400
        path = c11._Form("{x}.f_{field}", dict(x="a", field=field))
        rows = [path] + [c11._Form("{x}", dict(x=path)) for _ in range(4096)]
        rows.append(c11._Form("{{{x}}}", dict(x=rows[-1])))
        self.assertEqual(c11._render_forms(rows)[id(rows[-1])], "{a.f_" + field + "}")

    def test_declaration_members_cross_renderer_pages(self):
        layout = c11._declaration("record", 0, False, False, True, False)
        names = [str(i) for i in range(2050)] + ["Ω{type}" * 1000]
        rows = layout.define("R", layout.fields((name, "T") for name in names))
        expected = "typedef struct R {\n" + "".join("    T f_" + n + ";\n" for n in names) + "} R;\n"
        self.assertEqual(list(c11._render_functions([rows], separator="")), [expected])

    def test_aggregate_field_is_opaque_across_fragments(self):
        emitter = c11.C11Emitter({"functions": []})
        field = "z" * 1023 + "Ω{value}\n" * 200
        lines = []
        emitter._emit_aggregate(lines, "RecordProject", {"field": field},
                                ["r"], {"r": "record"}, {}, "v", "T", {})
        self.assertEqual(next(c11._render_functions([lines])), "    v = record.f_" + field + ";")

    def test_aggregate_arity_rejected_before_emission(self):
        emitter = c11.C11Emitter({"functions": []})
        for tag, body in [("SequenceConstruct", {"length": 2}), ("RecordConstruct", {"field_names": []}),
                          ("FiniteConstruct", {"discriminant": 0}), ("SequenceProject", {}), ("Select", {})]:
            lines = []
            with self.subTest(tag=tag), self.assertRaises(c11.C11LoweringError):
                emitter._emit_aggregate(lines, tag, body, ["x"], {"x": "x"}, {}, "out", "T", {})
            self.assertEqual(lines, [])

    def swap_loop(self):
        def value(name):
            return dict(identity=name, ty="bool")

        def block(name, params, term):
            return dict(identity=name, parameters=[value(p) for p in params], instructions=[], terminator=term)

        blocks = [
            block("entry", [], {"Branch": dict(target="head", arguments=["left", "right", "again"])}),
            block("head", ["x", "y", "run"], {"ConditionalBranch": dict(
                condition="run", then_target="body", then_arguments=[],
                else_target="end", else_arguments=["y"])}),
            block("body", [], {"Branch": dict(target="head", arguments=["y", "x", "stop"])}),
            block("end", ["answer"], {"Return": dict(values=["answer"])}),
        ]
        return {"functions": [dict(identity="mncs:0.4:ssa:function:t::swap",
                semantic_identity="mncs:0.2:function:t::swap", blocks=blocks,
                inputs=[value(n) for n in ("left", "right", "again", "stop")], outputs=[value("result")],
                bounded_iterations=[dict(identity="loop", body_entry="body", body_blocks=["body"], bound=1)])]}

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_backedge_parallel_moves_and_loop_bound(self):
        source = c11.C11Emitter(self.swap_loop()).emit_runtime_binary("mncs:0.2:function:t::swap")
        with tempfile.TemporaryDirectory() as directory:
            exe, data = Path(directory) / "swap", Path(directory) / "input"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                            "-Werror", "-x", "c", "-", "-lm", "-o", exe], input=source.encode(), check=True)
            for repeat, expected in [(0, False), (1, True)]:
                data.write_bytes(bytes([1, 0, repeat, 0]))
                self.assertIs(json.loads(subprocess.check_output([exe, data]))["value"], expected)
            data.write_bytes(bytes([1, 0, 1, 1]))
            result = subprocess.run([exe, data], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 42)
            self.assertEqual(json.loads(result.stdout)["detail"], "iteration bound exceeded")

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_nested_iteration_counter_resets_on_outer_entry(self):
        def jump(target, *args):
            return {"Branch": dict(target=target, arguments=list(args))}

        def branch(cond, yes, no):
            return {"ConditionalBranch": dict(condition=cond, then_target=yes, then_arguments=[],
                                              else_target=no, else_arguments=[])}

        def block(name, term, *params):
            return dict(identity=name, parameters=[dict(identity=p, ty="bool") for p in params],
                        instructions=[], terminator=term)

        # The inner body runs once on each of two visits to outer.
        blocks = [block("entry", jump("outer", "yes")),
                  block("outer", jump("inner", "yes"), "again"),
                  block("inner", branch("more", "work", "done"), "more"),
                  block("work", jump("inner", "no")),
                  block("done", branch("again", "back", "exit")),
                  block("back", jump("outer", "no")),
                  block("exit", {"Return": dict(values=["yes"])})]
        regions = [dict(identity="outer-loop", body_entry="outer", bound=2,
                        body_blocks=["outer", "inner", "work", "done", "back"]),
                   dict(identity="inner-loop", body_entry="work", bound=1, body_blocks=["work"])]
        entry = "mncs:0.2:function:t::nested"
        fn = dict(identity="mncs:0.4:ssa:function:t::nested", semantic_identity=entry, blocks=blocks,
                  inputs=[dict(identity=n, ty="bool") for n in ("yes", "no")],
                  outputs=[dict(identity="result", ty="bool")], bounded_iterations=regions)
        source = c11.C11Emitter({"functions": [fn]}).emit_embedded_entry(entry)
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "nested"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                            "-Werror", "-x", "c", "-", "-lm", "-o", exe],
                           input=(source + "int main(void) { return !mncs_entry(true, false); }").encode(), check=True)
            subprocess.run([exe], check=True, timeout=5)

    def test_invalid_control_flow_rejected(self):
        for index, field, replacement in [(0, "target", "absent"), (0, "arguments", []),
                                           (1, "then_arguments", ["x"]), (1, "else_arguments", []),
                                           (3, "values", []), (3, "values", ["answer", "answer"])]:
            mod = self.swap_loop()
            term = mod["functions"][0]["blocks"][index]["terminator"]
            next(iter(term.values()))[field] = replacement
            with self.subTest(index=index, field=field), self.assertRaises(c11.C11LoweringError):
                c11.C11Emitter(mod).emit_runtime_binary("mncs:0.2:function:t::swap")

    def test_static_bytes_require_literal_operands(self) -> None:
        entry = "mncs:0.2:function:t::bytes"
        seq = {"sequence": {"element": "byte", "bound": {"exact": 3}}}
        arg = {"identity": "arg", "ty": "byte"}
        out = {"identity": "out", "ty": seq}
        construct = {"kind": {"SequenceConstruct": {"length": 3}},
                     "inputs": ["a", "b", "a"], "outputs": [out]}
        instructions = [{"kind": {"Constant": {"value": value}}, "inputs": [],
                         "outputs": [{"identity": name, "ty": "byte"}]}
                        for name, value in [("a", 255), ("b", 0)]]
        mod = {"functions": [{"identity": "mncs:0.4:ssa:function:t::bytes",
            "semantic_identity": entry, "inputs": [arg], "outputs": [out],
            "blocks": [{"identity": "b0", "parameters": [],
                        "instructions": instructions + [construct],
                        "terminator": {"Return": {"values": ["out"]}}}]}]}

        def emit(enabled: bool) -> str:
            return c11.C11Emitter(mod, static_byte_literals=enabled).emit_embedded_entry(entry)

        self.assertIn("mncs_arena_alloc(3ULL", emit(False))
        static = emit(True)
        self.assertIn("[] = {255, 0, 255};", static)
        self.assertNotIn("mncs_arena_alloc(3ULL", static)
        self.assertEqual(static, emit(True))
        def bounded() -> str:
            return c11.C11Emitter(mod, static_byte_literals=True).emit_embedded_entry(
                entry, require_arena_free=True)

        self.assertEqual(static, bounded())
        construct["inputs"][2] = "arg"
        with self.assertRaises(c11.C11LoweringError) as ctx:
            bounded()
        self.assertEqual(ctx.exception.code, "REFUSED_ARENA_REQUIRED")
        self.assertEqual(emit(False), emit(True))

    def test_admission_tag_forms_and_precedence(self):
        def check(*kinds):
            block = dict(instructions=[dict(kind=k) for k in kinds])
            fn = dict(identity="f", semantic_identity="f", blocks=[block])
            c11.C11Emitter(dict(functions=[fn])).check_capabilities()

        for tag in ("HostCall", "Effect", "RuntimeCheck", "VectorAdd", "MaskSelect", "FloatIntrinsic"):
            for kind in (tag, {tag: {}}):
                with self.assertRaises(c11.C11LoweringError) as ctx:
                    check(kind)
                expected = "REFUSED_HOST_EFFECT" if tag in ("HostCall", "Effect") else "REFUSED_UNSUPPORTED_OP"
                self.assertEqual(ctx.exception.code, expected)
        for kinds in [("VectorAdd", "Effect"), ("HostCall", "RuntimeCheck")]:
            with self.assertRaises(c11.C11LoweringError) as ctx:
                check(*kinds)
            self.assertEqual(ctx.exception.code, "REFUSED_HOST_EFFECT")
        check({"Call": {"function": "pure", "required_capabilities": []}})
        with self.assertRaises(c11.C11LoweringError) as ctx:
            check({"Call": {"function": "guarded", "required_capabilities": ["root"]}})
        self.assertEqual(ctx.exception.code, "REFUSED_HOST_EFFECT")
        check({"FloatIntrinsic": {"function": "sin"}})

    def test_fail_closed_refuses_host_call(self) -> None:
        mod = {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::f",
                "semantic_identity": "mncs:0.2:function:t::f",
                "inputs": [],
                "outputs": [{"identity": "v0", "ty": {"integer": {"bits": 64, "signed": True}}}],
                "blocks": [{
                    "identity": "b0",
                    "parameters": [],
                    "instructions": [{"kind": {"HostCall": {"symbol": "clock"}}, "inputs": [], "outputs": []}],
                    "terminator": {"Return": {"values": []}},
                }],
            }]
        }
        with self.assertRaises(c11.C11LoweringError) as ctx:
            c11.C11Emitter(mod).check_capabilities()
        self.assertEqual(ctx.exception.code, "REFUSED_HOST_EFFECT")

    def test_fail_closed_refuses_simd(self) -> None:
        mod = {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::f",
                "semantic_identity": "mncs:0.2:function:t::f",
                "inputs": [],
                "outputs": [],
                "blocks": [{
                    "identity": "b0",
                    "parameters": [],
                    "instructions": [{"kind": {"VectorBinary": {"operator": "add"}}, "inputs": [], "outputs": []}],
                    "terminator": {"Return": {"values": []}},
                }],
            }]
        }
        with self.assertRaises(c11.C11LoweringError) as ctx:
            c11.C11Emitter(mod).check_capabilities()
        self.assertEqual(ctx.exception.code, "REFUSED_UNSUPPORTED_OP")

    def test_fail_closed_refuses_excess_sequence_capacity(self) -> None:
        mod = {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::f",
                "semantic_identity": "mncs:0.2:function:t::f",
                "inputs": [{
                    "identity": "v0",
                    "ty": {"sequence": {"element": "byte", "bound": {"exact": 8192}}},
                }],
                "outputs": [{"identity": "v1", "ty": {"integer": {"bits": 64, "signed": False}}}],
                "blocks": [{
                    "identity": "b0",
                    "parameters": [],
                    "instructions": [],
                    "terminator": {"Return": {"values": ["v1"]}},
                }],
            }]
        }
        with self.assertRaises(c11.C11LoweringError) as ctx:
            c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::f", [])
        self.assertEqual(ctx.exception.code, "REFUSED_EXCESS_SEQUENCE_BOUND")

    def add_one_module(self) -> dict:
        mod = {
            "functions": [{
                "identity": "mncs:0.4:ssa:function:t::add1",
                "semantic_identity": "mncs:0.2:function:t::add1",
                "inputs": [{"identity": "v0", "ty": {"integer": {"bits": 64, "signed": True}}}],
                "outputs": [{"identity": "v2", "ty": {"integer": {"bits": 64, "signed": True}}}],
                "blocks": [{
                    "identity": "b0",
                    "parameters": [],
                    "instructions": [
                        {"kind": {"Constant": {"value": 1}}, "inputs": [], "outputs": [{"identity": "v1", "ty": {"integer": {"bits": 64, "signed": True}}}]},
                        {"kind": {"Integer": {"operator": "add", "intent": "checked", "operand_type": {"bits": 64, "signed": True}}}, "inputs": ["v0", "v1"], "outputs": [{"identity": "v2", "ty": {"integer": {"bits": 64, "signed": True}}}]},
                    ],
                    "terminator": {"Return": {"values": ["v2"]}},
                }],
            }]
        }
        return mod

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_runtime_consumes_exactly_one_record(self) -> None:
        source = c11.C11Emitter(self.add_one_module()).emit_runtime_binary("mncs:0.2:function:t::add1")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe = root / "add-one"
            data = root / "input"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=source.encode(), check=True)
            record = (41).to_bytes(8, "little")
            for payload in (record, record[:-1], record + b"\0", record * 2):
                with self.subTest(length=len(payload)):
                    data.write_bytes(payload)
                    reply = json.loads(subprocess.run([exe, data], stdout=subprocess.PIPE).stdout)
                    if payload == record:
                        self.assertEqual(reply, {"status": "ok", "value": 42})
                    else:
                        self.assertEqual(reply["status"], "trap")

    @unittest.skipUnless(shutil.which("cc") and Path("/dev/full").exists(), "requires cc and /dev/full")
    def test_runtime_reports_buffered_output_failure(self):
        source = c11.C11Emitter(self.add_one_module()).emit_runtime_binary("mncs:0.2:function:t::add1")
        with tempfile.TemporaryDirectory() as directory:
            exe, data = Path(directory) / "program", Path(directory) / "input"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=source.encode(), check=True)
            data.write_bytes((41).to_bytes(8, "little"))
            self.assertEqual(subprocess.run([exe, data, "/dev/full"]).returncode, 1)

    def unsigned_increment(self, bits, intent="checked"):
        module = self.add_one_module()
        fn = module["functions"][0]
        ops = fn["blocks"][0]["instructions"]
        for value in fn["inputs"] + fn["outputs"] + [op["outputs"][0] for op in ops]:
            value["ty"]["integer"].update(bits=bits, signed=False)
        ops[1]["kind"]["Integer"].update(intent=intent, operand_type={"bits": bits, "signed": False})
        return module

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_unsigned_wrapping_catalogue_matches_runtime(self):
        functions = []
        cases = []
        for bits in (1, 7, 8, 16, 24, 32, 64):
            for op in ("add", "sub", "mul", "div", "mod", "and", "or", "xor", "shl", "shr"):
                fn = self.unsigned_increment(bits, "wrapping")["functions"][0]
                fn["identity"] += f"_{bits}_{op}"
                fn["semantic_identity"] += f"_{bits}_{op}"
                instructions = fn["blocks"][0]["instructions"]
                fn["inputs"].append(instructions.pop(0)["outputs"][0])
                instructions[0]["kind"]["Integer"]["operator"] = op
                functions.append(fn)
                cases.append((fn["semantic_identity"], op, bits))
        emitter = c11.C11Emitter({"functions": functions})
        source = emitter.emit_embedded_entry(cases[0][0])
        self.assertNotIn('mncs_u_op_wrapping("', source)
        source += c11.runtime_catalogue()["sections"][5]
        main = ["int main(int argc, char **argv) {",
                "uint64_t values[] = {0, 1, 2, 7, 31, 32, 63, 64, 65, UINT64_MAX};"]
        for entry, op, bits in cases:
            call = emitter.fn_c_names[entry]
            if bits == 64 and op in ("div", "mod"):
                main.append(f"if (argc > 1 && argv[1][0] == '{op[0]}') return (int){call}(1, 0);")
            main.extend(["for (int i=0; i<10; i++) for (int j=0; j<10; j++) {",
                         f"uint64_t a = values[i], b = values[j] & mncs_u_mask({bits});"])
            if op in ("div", "mod"):
                main.append("if (!b) continue;")
            main.append(f'if ({call}(a, b) != mncs_u_op_wrapping("{op}", a, b, {bits})) return 1;')
            main.append("}")
        main.append("return 0; }")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "wrap"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=(source + "\n".join(main)).encode(), check=True)
            subprocess.run([exe], check=True)
            for op in ("div", "mod"):
                trap = subprocess.run([exe, op], capture_output=True)
                self.assertEqual(trap.returncode, 42)
                self.assertEqual(json.loads(trap.stdout)["detail"], op + " by zero")

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_unsigned_guards_match_bootstrap(self):
        functions, cases = [], []
        for bits in (1, 7, 8, 16, 24, 32, 64):
            for mode in ("checked", "trapping", "saturating"):
                for op in ("add", "sub", "mul", "div", "mod"):
                    fn = self.unsigned_increment(bits, mode)["functions"][0]
                    fn["identity"] += f"_{bits}_{mode}_{op}"
                    fn["semantic_identity"] += f"_{bits}_{mode}_{op}"
                    instructions = fn["blocks"][0]["instructions"]
                    fn["inputs"].append(instructions.pop(0)["outputs"][0])
                    instructions[0]["kind"]["Integer"]["operator"] = op
                    functions.append(fn)
                    cases.append((fn["semantic_identity"], bits, mode, op))
        emitter = c11.C11Emitter({"functions": functions})
        source = emitter.emit_embedded_entry(cases[0][0])
        self.assertNotIn("mncs_u_op_", source)
        source += c11.runtime_catalogue()["sections"][5]
        main = ["int main(int argc, char **argv) {",
                "uint64_t a = strtoull(argv[2], NULL, 10), b = strtoull(argv[3], NULL, 10);",
                "uint64_t result = 0; switch (atoi(argv[1])) {"]
        for index, (entry, bits, mode, op) in enumerate(cases):
            call = emitter.fn_c_names[entry]
            main.append(f'case {index}: result = argc == 4 ? {call}(a, b) : mncs_u_op_{mode}("{op}", a, b, {bits}); break;')
        main.append('} printf("%" PRIu64, result); return 0; }')
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "guards"
            subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                           input=(source + "\n".join(main)).encode(), check=True)
            for index, (entry, bits, mode, op) in enumerate(cases):
                maximum = (1 << bits) - 1
                for a, b in ((0, 0), (0, maximum), (maximum, 1), (maximum, maximum), (maximum // 2, 1)):
                    args = [exe, str(index), str(a), str(b)]
                    new = subprocess.run(args, capture_output=True)
                    old = subprocess.run(args + ["reference"], capture_output=True)
                    with self.subTest(entry=entry, a=a, b=b):
                        self.assertIn(old.returncode, (0, 42))
                        self.assertEqual((new.returncode, new.stdout), (old.returncode, old.stdout))

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_signed_catalogue_matches_bootstrap(self):
        functions, cases = [], []
        for bits in (1, 7, 8, 16, 24, 32, 64):
            for mode in ("checked", "trapping", "saturating", "wrapping"):
                ops = ["add", "sub", "mul", "div", "mod"]
                if mode == "wrapping":
                    ops.extend(["and", "or", "xor", "shl", "shr"])
                for op in ops:
                    fn = self.unsigned_increment(bits, mode)["functions"][0]
                    fn["identity"] += f"_{bits}_{mode}_{op}"
                    fn["semantic_identity"] += f"_{bits}_{mode}_{op}"
                    instructions = fn["blocks"][0]["instructions"]
                    fn["inputs"].append(instructions.pop(0)["outputs"][0])
                    for value in fn["inputs"] + fn["outputs"] + instructions[0]["outputs"]:
                        value["ty"]["integer"]["signed"] = True
                    body = instructions[0]["kind"]["Integer"]
                    body["operator"] = op
                    body["operand_type"]["signed"] = True
                    functions.append(fn)
                    cases.append((fn["semantic_identity"], bits, mode, op))
        emitter = c11.C11Emitter({"functions": functions})
        source = emitter.emit_embedded_entry(cases[0][0])
        self.assertNotIn("mncs_i_op_", source)
        self.assertNotIn("__int128", source)
        # Catch both implementations' traps without spawning a process per pair.
        hook = """#include <setjmp.h>
static jmp_buf trap_env;
static const char *error;
static void mncs_trap(const char *msg) {
    error = msg;
    longjmp(trap_env, 1);
"""
        source = source.replace("static void mncs_trap(const char *msg) {", hook)
        source += c11.runtime_catalogue()["sections"][6]
        driver = ["static int64_t compute(int id, int64_t a, int64_t b, int reference) {",
                  "error = NULL; if (setjmp(trap_env)) return 0; switch (id) {"]
        main = ["int main(void) {"]
        for index, (entry, bits, mode, op) in enumerate(cases):
            call = emitter.fn_c_names[entry]
            driver.append(f'case {index}: return reference ? mncs_i_op_{mode}("{op}", a, b, {bits}) : {call}(a, b);')
            main.append(f"if (check({index}, {bits})) return 1;")
        driver.append("default: abort(); } }")
        driver.append("""
static int check(int id, int bits) {
    int64_t hi = bits == 1 ? 0 : (int64_t)(UINT64_MAX >> (65 - bits));
    int64_t lo = -hi - 1;
    int64_t values[] = {lo, lo+1, lo/2, -2, -1, 0, 1, 2, bits-1, bits, bits+1, hi/2, hi-1, hi};
    for (int i=0; i<14; ++i) for (int j=0; j<14; ++j) {
        int64_t a = values[i], b = values[j];
        if (a < lo || a > hi || b < lo || b > hi) continue;
        int64_t expected = compute(id, a, b, 1);
        const char *expected_error = error;
        int64_t actual = compute(id, a, b, 0);
        if (actual != expected || !!error != !!expected_error ||
            (error && strcmp(error, expected_error))) {
            fprintf(stderr, "case %d at %" PRId64 ", %" PRId64, id, a, b);
            return 1;
        }
    }
    return 0;
}
""")
        main.append("return 0; }")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "signed"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function", "-Werror", "-x", "c", "-", "-lm", "-o", exe],
                           input=(source + "\n".join(driver + main)).encode(), check=True)
            subprocess.run([exe], check=True)

    def test_nonwrapping_bitwise_operation_is_rejected(self):
        mod = self.unsigned_increment(32)
        mod["functions"][0]["blocks"][0]["instructions"][1]["kind"]["Integer"]["operator"] = "and"
        with self.assertRaises(c11.C11LoweringError):
            c11.C11Emitter(mod).emit_embedded_entry("mncs:0.2:function:t::add1")

    def test_checked_add_mask_option_only_affects_checked_unsigned_add(self):
        entry = "mncs:0.2:function:t::add1"
        for mod in (self.add_one_module(), self.unsigned_increment(32, "wrapping"),
                    self.unsigned_increment(32, "saturating"), self.unsigned_increment(32, "trapping")):
            self.assertEqual(c11.C11Emitter(mod).emit_embedded_entry(entry),
                             c11.C11Emitter(mod, direct_checked_add=True).emit_embedded_entry(entry))
        mod = self.unsigned_increment(64)
        self.assertNotIn("mncs_u_op_", c11.C11Emitter(mod).emit_embedded_entry(entry))
        fast = c11.C11Emitter(mod, direct_checked_add=True).emit_embedded_entry(entry)
        self.assertNotIn('mncs_u_op_checked("add"', fast)
        self.assertIn("mncs_u_mask(64) - ", fast)

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_direct_add_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "increment"
            for bits in (8, 16, 32, 64):
                maximum = (1 << bits) - 1
                for direct in (False, True):
                    src = c11.C11Emitter(self.unsigned_increment(bits), direct_checked_add=direct)
                    program = src.emit_embedded_entry("mncs:0.2:function:t::add1")
                    program += (f"int main(int argc, char **argv) {{ return "
                                f"mncs_entry({maximum}ULL - (argc == 1)) != {maximum}ULL; }}")
                    subprocess.run(["cc", "-std=c11", "-O2", "-x", "c", "-", "-lm", "-o", exe],
                                   input=program.encode(), check=True)
                    subprocess.run([exe], check=True)
                    trap = subprocess.run([exe, "overflow"], capture_output=True)
                    self.assertEqual(trap.returncode, 42)
                    self.assertEqual(json.loads(trap.stdout)["detail"], "uint add overflow")

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_conversion_boundaries(self):
        emitter = c11.C11Emitter({"functions": []})
        signed = lambda bits: {"integer": {"bits": bits, "signed": True}}
        unsigned = lambda bits: {"integer": {"bits": bits, "signed": False}}
        double = {"float": {"bits": 64}}
        cases = [
            (signed(64), "byte", "255", "-1"),
            (unsigned(64), "byte", "255", "256"),
            (signed(64), signed(8), "-128", "-129"),
            (unsigned(64), signed(64), "INT64_MAX", "UINT64_MAX"),
            (signed(64), unsigned(64), "INT64_MAX", "-1"),
            (signed(64), unsigned(8), "255", "256"),
            (unsigned(64), unsigned(16), "65535", "65536"),
            (double, "byte", "255.75", "256.0"),
            (double, signed(64), "-0x1p63", "0x1p63"),
            (double, unsigned(64), "0x1p63", "0x1p64"),
        ]
        code = [emitter._runtime_c_header(), "int main(int argc, char **argv) { switch (atoi(argv[1])) {"]
        for i, (src, dst, good, bad) in enumerate(cases):
            ct = emitter.c_type(dst)
            code.append(f"case {i}: {{ {emitter.c_type(src)} x = argc == 2 ? ({good}) : ({bad}); {ct} y;")
            emitter._emit_convert(code, "y", ct, "x", src, dst)
            code.append(f"return y != ({ct})({good}); }}")
        code.append("default: return 2; } }")
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "convert"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Wno-unused-function",
                            "-Werror", "-x", "c", "-", "-lm", "-o", exe],
                           input=next(c11._render_functions([code])).encode(), check=True)
            for i in range(len(cases)):
                subprocess.run([exe, str(i)], check=True)
                failed = subprocess.run([exe, str(i), "bad"], capture_output=True)
                self.assertEqual(failed.returncode, 42)
                self.assertEqual(json.loads(failed.stdout)["status"], "trap")

    def test_byte_widening_keeps_only_necessary_guards(self) -> None:
        for bits, guarded in [(8, True), (16, False), (64, False)]:
            lines = []
            c11.C11Emitter(self.add_one_module())._emit_convert(
                lines, "result", f"int{bits}_t", "b", "byte",
                {"integer": {"bits": bits, "signed": True}})
            self.assertEqual("mncs_trap" in next(c11._render_functions([lines])), guarded)

    def span_module(self, bound):
        mod = self.add_one_module()
        fn = mod["functions"][0]
        fn["inputs"].append({"identity": "span", "ty": {"sequence": {
            "element": "byte", "bound": bound}}})
        return mod

    def test_embedded_span_contract(self) -> None:
        for bound, op in [({"exact": 4}, "!="), ({"up_to": 4}, ">")]:
            src = c11.C11Emitter(self.span_module(bound)).emit_embedded_entry(
                "mncs:0.2:function:t::add1")
            self.assertIn(f"arg_1.len {op} 4ULL", src)
            self.assertIn("arg_1.len && !arg_1.data", src)
            self.assertNotIn("int main(", src)

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_embedded_callable(self) -> None:
        for bound, valid in [({"exact": 4}, {4}), ({"up_to": 4}, {0, 3, 4})]:
            source = c11.C11Emitter(self.span_module(bound)).emit_embedded_entry(
                "mncs:0.2:function:t::add1")
            source += """
int main(int argc, char **argv) {
    const uint8_t data[5] = {0};
    mncs_input_1 span = {.len = atoi(argv[1]), .data = argc > 2 ? NULL : data};
    return mncs_entry(41, span) == 42 ? 0 : 1;
}
"""
            with tempfile.TemporaryDirectory() as directory:
                exe = Path(directory) / "embedded"
                subprocess.run(["cc", "-std=c11", "-x", "c", "-", "-lm", "-o", exe],
                               input=source.encode(), check=True)
                for n in (0, 3, 4, 5):
                    reply = subprocess.run([exe, str(n)], capture_output=True)
                    self.assertEqual(reply.returncode, 0 if n in valid else 42)
                self.assertEqual(subprocess.run([exe, "4", "null"], capture_output=True).returncode, 42)

    def test_embedded_case_batch_boundaries(self):
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty="byte")])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        for count in (0, 1, 128, 129, 257):
            roots = [[i % 256] for i in range(count)]
            source = emitter._wire_arguments(fn, roots, True).decode("ascii")
            self.assertEqual(source.count("switch ("), 1)
            self.assertEqual(source.count("default:"), 1)
            self.assertEqual([int(line.split()[1][:-1]) for line in source.splitlines()
                              if line.startswith("    case ")], list(range(count)))
            self.assertEqual(source.count("break;"), count)

    def test_wire_builders_stay_in_one_native_call(self):
        import bootstrap_gen9
        from unittest.mock import patch

        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty="byte")])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        with patch.object(bootstrap_gen9, "run_tool", wraps=bootstrap_gen9.run_tool) as run:
            self.assertEqual(emitter.encode_wire_args_binary("f", [42]), b"*")
        builders = {"c11_input", "c11_schema", "c11_values", "c11_wire", "c11_argument_walk", "c11_arguments"}
        tools = [call.args[0] for call in run.call_args_list if call.args[0] in builders]
        self.assertEqual(tools, ["c11_input"])

    def test_native_wire_continuation_and_error_offsets(self):
        import bootstrap_gen9
        import struct
        from unittest.mock import patch

        ty = {"sequence": {"element": "bool", "bound": {"up_to": 8200}}}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ty)])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        with patch.object(bootstrap_gen9, "run_tool", wraps=bootstrap_gen9.run_tool) as run:
            args = [{"sequence": {"values": [True] * 4096}}]
            self.assertEqual(emitter.encode_wire_args_binary("f", args), struct.pack("<Q", 4096) + bytes([1]) * 4096)
        self.assertEqual(sum(c.args[0] == "c11_input" for c in run.call_args_list), 1)
        for n in (256, 8193):
            args = [{"sequence": {"values": [True] * n + [2]}}]
            with self.assertRaisesRegex(c11.C11LoweringError, f"invalid wire argument item {n + 1}$"):
                emitter.encode_wire_args_binary("f", args)

    def test_wire_value_cursors_across_pages(self):
        import struct
        ty = {"sequence": {"element": "byte", "bound": {"up_to": 257}}}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ty)] * 258)
        emitter = c11.C11Emitter(dict(functions=[fn]))
        runs = [bytes([i % 256]) * (0, 1, 256, 257)[i % 4] for i in range(258)]
        args = [{"sequence": {"values": data}} for data in runs]
        expected = b"".join(struct.pack("<Q", len(data)) + data for data in runs)
        self.assertEqual(emitter.encode_wire_args_binary("f", args), expected)
        with self.assertRaisesRegex(c11.C11LoweringError, "argument count"):
            emitter._wire_arguments(fn, [args, args[:-1]], True)

    def test_wire_schema_crosses_declaration_and_edge_pages(self):
        import struct
        inputs = [dict(ty={"sequence": {"element": "byte", "bound": {"up_to": i}}})
                  for i in range(513)]
        fn = dict(identity="f", semantic_identity="m::f", inputs=inputs)
        emitter = c11.C11Emitter(dict(functions=[fn]))
        args = [{"sequence": {"values": bytes([i % 256]) if i else b""}} for i in range(513)]
        expected = bytes(8) + b"".join(struct.pack("<QB", 1, i % 256) for i in range(1, 513))
        self.assertEqual(emitter.encode_wire_args_binary("f", args), expected)
        args[0] = {"sequence": {"values": b"x"}}
        with self.assertRaisesRegex(c11.C11LoweringError, "sequence bound"):
            emitter.encode_wire_args_binary("f", args)

    def test_wire_byte_runs_resume_inside_a_sequence(self):
        import struct
        data = bytes(range(256)) * 260 + b"end"
        ty = {"sequence": {"element": "byte", "bound": {"exact": len(data)}}}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ty), dict(ty="bool")])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        args = [{"sequence": {"values": data}}, True]
        self.assertEqual(emitter.encode_wire_args_binary("f", args),
                         struct.pack("<Q", len(data)) + data + bytes([1]))

    def test_argument_walk_spills_recursive_ancestors(self):
        import struct
        ref = {"finite": {"identity": "List"}}
        schema = {"identity": "List", "variants": [
            {"discriminant": 7, "payload": []},
            {"discriminant": 12, "payload": [["tail", ref], ["byte", "byte"]]}]}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ref)])
        emitter = c11.C11Emitter(dict(functions=[fn], finite_types=[schema]))
        value = {"finite": {"discriminant": 7}}
        # Cross two full native stack blocks before unwinding.
        depth = 9000
        for i in range(depth):
            value = {"finite": {"discriminant": 12, "payload": [["byte", i % 256], ["tail", value]]}}
        expected = struct.pack("<Q", 12) * depth + struct.pack("<Q", 7) + bytes(i % 256 for i in range(depth))
        self.assertEqual(emitter.encode_wire_args_binary("f", [value]), expected)
        with self.assertRaisesRegex(c11.C11LoweringError, "unknown argument variant"):
            emitter.encode_wire_args_binary("f", [{"finite": {"discriminant": 9}}])

    def test_argument_walk_crosses_table_pages(self):
        import struct
        ty = {"sequence": {"element": "bool", "bound": {"exact": 4096}}}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ty)])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        args = [{"sequence": {"values": [True, False] * 2048}}]
        expected = struct.pack("<Q", 4096) + bytes([1, 0]) * 2048
        self.assertEqual(emitter.encode_wire_args_binary("f", args), expected)
        for count in (4095, 4097):
            with self.assertRaisesRegex(c11.C11LoweringError, "sequence bound"):
                emitter.encode_wire_args_binary("f", [{"sequence": {"values": [False] * count}}])

    def test_argument_walk_matches_record_keys(self):
        ty = {"record": {"identity": "R", "fields": [["z", "bool"], ["a", "byte"]]}}
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=ty)])
        emitter = c11.C11Emitter(dict(functions=[fn]))
        self.assertEqual(emitter.encode_wire_args_binary("f", [{"record": {"fields": {"z": True, "a": 42}}}]),
                         bytes([42, 1]))
        for invalid in ({}, {"record": {}, "byte": {"value": 0}}):
            with self.assertRaisesRegex(c11.C11LoweringError, "invalid wire argument shape"):
                emitter.encode_wire_args_binary("f", [invalid])
        with self.assertRaisesRegex(c11.C11LoweringError, "missing argument field"):
            emitter.encode_wire_args_binary("f", [{"record": {"fields": {"a": 42}}}])

    def test_native_argument_pages_and_widths(self):
        import struct
        types = ["bool", "byte", {"integer": {"bits": 64, "signed": True}},
                 {"integer": {"bits": 64, "signed": False}}, {"float": {"bits": 64}},
                 {"sequence": {"element": "byte", "bound": {"up_to": 70000}}}]
        fn = dict(identity="f", semantic_identity="m::f", inputs=[dict(ty=t) for t in types])
        em = c11.C11Emitter(dict(functions=[fn]))
        raw = bytes(range(256)) * 260
        values = [True, 255, -(1 << 63), 2**64 - 1, {"float": {"bits": 2**63}},
                  {"sequence": {"elements": raw}}]
        expected = struct.pack("<BBqQQQ", 1, 255, -2**63, 2**64 - 1, 2**63, len(raw)) + raw
        self.assertEqual(em.encode_wire_args_binary("f", values), expected)
        with self.assertRaisesRegex(c11.C11LoweringError, "argument count"):
            em.encode_wire_args_binary("f", values[:-1])
        with self.assertRaisesRegex(c11.C11LoweringError, "invalid wire"):
            em.encode_wire_args_binary("f", [True, 256, *values[2:]])

    @unittest.skipUnless(shutil.which("cc"), "requires a C11 compiler")
    def test_embedded_cases_share_recursive_binary_reader(self):
        entry = "mncs:0.2:function:t::echo"
        ref = {"finite": {"identity": "List"}}
        schema = {"identity": "List", "variants": [
            {"discriminant": 0, "payload": []},
            {"discriminant": 1, "payload": [["head", "byte"], ["tail", ref]]}]}
        arg = {"identity": "x", "ty": ref}
        mod = {"finite_types": [schema], "functions": [{
            "identity": "f", "semantic_identity": entry, "inputs": [arg], "outputs": [arg],
            "blocks": [{"identity": "b", "instructions": [], "terminator": {"Return": {"values": ["x"]}}}]}]}
        end = {"finite": {"discriminant": 0}}
        cons = {"finite": {"discriminant": 1, "payload": [["tail", end], ["head", 255]]}}
        cases = [("empty */", [end]), ("one", [cons])]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for mode in ("embedded", "binary"):
                em = c11.C11Emitter(mod)
                source = em.emit_program(entry, cases) if mode == "embedded" else em.emit_runtime_binary(entry)
                exe = root / mode
                subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                                "-x", "c", "-", "-lm", "-o", exe], input=source.encode(), check=True)
            for i, (_, args) in enumerate(cases):
                data = root / "input"
                data.write_bytes(em.encode_wire_args_binary(entry, args))
                result = subprocess.check_output([root / "embedded", str(i)])
                self.assertEqual(result, subprocess.check_output([root / "binary", data]))
                self.assertEqual(json.loads(result)["value"]["disc"], i)
            self.assertEqual(subprocess.run([root / "embedded", "2"], capture_output=True).returncode, 42)

    def test_deterministic_c11_emission_for_minimal_ssa(self) -> None:
        mod = self.add_one_module()
        cases = [("c0", [{"integer": {"value": 41, "type": {"bits": 64, "signed": True}}}])]
        src1 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        src2 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        self.assertEqual(src1, src2)
        self.assertNotIn("mncs_i_op_checked", src1)
        self.assertIn('mncs_trap("int add overflow")', src1)


if __name__ == "__main__":
    unittest.main()
