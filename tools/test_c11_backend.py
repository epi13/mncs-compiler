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


class TestC11Backend(unittest.TestCase):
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

    def unsigned_increment(self, bits, intent="checked"):
        module = self.add_one_module()
        fn = module["functions"][0]
        ops = fn["blocks"][0]["instructions"]
        for value in fn["inputs"] + fn["outputs"] + [op["outputs"][0] for op in ops]:
            value["ty"]["integer"].update(bits=bits, signed=False)
        ops[1]["kind"]["Integer"].update(intent=intent, operand_type={"bits": bits, "signed": False})
        return module

    def test_direct_add_is_opt_in_and_checked_unsigned_only(self):
        entry = "mncs:0.2:function:t::add1"
        for mod in (self.add_one_module(), self.unsigned_increment(32, "wrapping"),
                    self.unsigned_increment(32, "saturating"), self.unsigned_increment(32, "trapping")):
            self.assertEqual(c11.C11Emitter(mod).emit_embedded_entry(entry),
                             c11.C11Emitter(mod, direct_checked_add=True).emit_embedded_entry(entry))
        mod = self.unsigned_increment(64)
        self.assertIn('mncs_u_op_checked("add"', c11.C11Emitter(mod).emit_embedded_entry(entry))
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

    def test_byte_widening_keeps_only_necessary_guards(self) -> None:
        for bits, guarded in [(8, True), (16, False), (64, False)]:
            lines = []
            c11.C11Emitter(self.add_one_module())._emit_convert(
                lines, "result", f"int{bits}_t", "b", "byte",
                {"integer": {"bits": bits, "signed": True}})
            self.assertEqual("mncs_trap" in "".join(lines), guarded)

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

    def test_deterministic_c11_emission_for_minimal_ssa(self) -> None:
        mod = self.add_one_module()
        cases = [("c0", [{"integer": {"value": 41, "type": {"bits": 64, "signed": True}}}])]
        src1 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        src2 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        self.assertEqual(src1, src2)
        self.assertIn("mncs_i_op_checked", src1)


if __name__ == "__main__":
    unittest.main()
