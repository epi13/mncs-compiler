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

    def test_deterministic_c11_emission_for_minimal_ssa(self) -> None:
        mod = self.add_one_module()
        cases = [("c0", [{"integer": {"value": 41, "type": {"bits": 64, "signed": True}}}])]
        src1 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        src2 = c11.C11Emitter(mod).emit_program("mncs:0.2:function:t::add1", cases)
        self.assertEqual(src1, src2)
        self.assertIn("mncs_i_op_checked", src1)


if __name__ == "__main__":
    unittest.main()
