"""Conformance checks for the optional scalar host emitter."""
import unittest

from emit_go import U64, emit


class Lowering(unittest.TestCase):
    def setUp(self):
        self.fn = {
            "inputs": [{"identity": "arg", "ty": U64}],
            "outputs": [{"identity": "answer", "ty": U64}],
            "blocks": [
                {
                    "identity": "entry",
                    "parameters": [],
                    "path": "normal",
                    "instructions": [],
                    "terminator": {"Return": {"values": ["arg"]}},
                }
            ],
        }

    def test_identity(self):
        source = emit(self.fn)
        self.assertIn("return v0", source)
        self.assertEqual(emit(self.fn), source)

    def test_wrong_abi(self):
        self.fn["outputs"][0]["ty"] = "bool"
        with self.assertRaises(ValueError):
            emit(self.fn)

    def test_effectful_operations_refused(self):
        self.fn["blocks"][0]["instructions"].append({
            "outputs": [{"identity": "extra", "ty": U64}],
            "kind": {"Constant": {"value": {"I": 1}}},
            "inputs": [], "effects": ["write"], "capability_uses": [],
        })
        with self.assertRaisesRegex(ValueError, "effectful"):
            emit(self.fn)


if __name__ == "__main__":
    unittest.main()
