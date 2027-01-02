"""Conformance checks for the optional scalar host emitter."""
import unittest

from emit_go import U64, emit, find_function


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

    def test_find_function_matches_identity_and_semantic_identity(self):
        fn = dict(
            self.fn,
            identity="fn_local_0",
            semantic_identity="mncs:0.2:function:demo::step",
        )
        mod = {"functions": [fn]}
        self.assertIs(find_function(mod, "fn_local_0"), fn)
        self.assertIs(find_function(mod, "mncs:0.2:function:demo::step"), fn)
        with self.assertRaises(KeyError):
            find_function(mod, "missing")


if __name__ == "__main__":
    unittest.main()
