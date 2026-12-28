"""Negative controls for the Gen-10 fixed point. No installed compiler required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import gen9
import rebuild_decimal as driver


class SelfRebuild(unittest.TestCase):
    def test_published_fixed_point(self):
        original = json.loads(gen9.DIVMOD.read_bytes())
        replay = json.loads(gen9.DIVMOD.with_name("divmod-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.divmod-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.DIVMOD_RECEIPT_SHA256)
        self.assertEqual(gen9.digest(gen9.DIVMOD.read_bytes()), replay["base"])
        self.assertEqual(replay["vm_sha256"], original["vm_sha256"])
        self.assertEqual(replay["stages"], [original["stages"][1]] * 2)
        for stage in replay["stages"]:
            self.assertEqual(stage["compiler_sha256"], gen9.DIVMOD_SHA256)
            self.assertEqual(stage["elf_sha256"], gen9.DIVMOD_SHA256)

    def test_paged_index_lineage_and_fixed_point(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_paged_lineage(producer)
        parent = json.loads(gen9.DIVMOD.read_bytes())["stages"][1]
        proof = json.loads(gen9.PAGED.read_bytes())
        first, second = proof["stages"]
        self.assertEqual(first["compiler_sha256"], gen9.DIVMOD_SHA256)
        self.assertEqual(proof["base"], gen9.DIVMOD_RECEIPT_SHA256)
        self.assertEqual([name for name, _ in first["closure"]],
                         [name for name, _ in parent["closure"]])
        self.assertEqual([name for name, digest in first["closure"]
                          if dict(parent["closure"])[name] != digest],
                         ["05_decl.mncs", "07_ssa.mncs"])
        replay = json.loads(gen9.PAGED.with_name("paged-index-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.paged-index-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.PAGED_RECEIPT_SHA256)
        self.assertEqual(replay["vm_sha256"], proof["vm_sha256"])
        self.assertEqual(replay["stages"], [second, second])

    def test_paged_index_cannot_substitute_parent(self):
        with patch.object(gen9, "PAGED", gen9.DIVMOD):
            with self.assertRaisesRegex(ValueError, "paged-index rebuild receipt drift"):
                producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
                gen9.check_paged_lineage(producer)
        with patch.object(gen9, "PAGED_SEED", gen9.DIVMOD):
            with self.assertRaisesRegex(ValueError, "unrecognized Gen 10 paged-index"):
                gen9.build([], "", gen9.DIVMOD, None, None)

    def test_untrusted_producer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = root / "compiler"
            seed.write_bytes(b"unknown")
            with self.assertRaisesRegex(ValueError, "expected pinned Gen 10"):
                driver.rebuild(seed, root / "vm", root, root / "work", self_rebuild=True)
            self.assertFalse((root / "work").exists())

    def test_vm_and_closure_before_build(self):
        seed, vm = Mock(), Mock()
        seed.read_bytes.return_value = b"test seed"
        vm.read_bytes.return_value = b"wrong vm"
        with patch.object(gen9, "check_rebuild"), patch.object(
            gen9, "DIVMOD_SHA256", gen9.digest(b"test seed")
        ), patch.object(driver, "sources_for", return_value=[("different", b"")]) as sources:
            with self.assertRaisesRegex(ValueError, "expected pinned VM"):
                driver.self_inputs(seed, vm, None)
            sources.assert_not_called()
            proof = json.loads(gen9.DIVMOD.read_bytes())
            proof["vm_sha256"] = gen9.digest(b"wrong vm")
            with patch.object(gen9, "DIVMOD") as receipt:
                receipt.read_bytes.return_value = json.dumps(proof).encode()
                with self.assertRaisesRegex(ValueError, "source drift"):
                    driver.self_inputs(seed, vm, None)

    @patch("builtins.print", new=lambda *args, **kwargs: None)
    def test_stage_drift_prevents_publication(self):
        proof = json.loads(gen9.DIVMOD.read_bytes())
        expected = proof["stages"][1]
        emitted = {k: expected[k] for k in ("c_sha256", "elf_sha256")}
        artifact = {k: v for k, v in expected.items() if k not in emitted}
        for field in expected:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                work = Path(directory) / "work"
                product, binary = artifact.copy(), emitted.copy()
                (binary if field in binary else product)[field] = "drift"
                with patch.object(driver, "self_inputs", return_value=(proof, [], expected)), \
                     patch.object(gen9, "build", side_effect=[artifact.copy(), product]) as build, \
                     patch.object(driver, "emit", side_effect=[emitted, binary]) as emit, \
                     self.assertRaisesRegex(ValueError, "drift"):
                    driver.rebuild(Path("seed"), None, None, work, self_rebuild=True)
                self.assertEqual(build.call_args_list[1].args[2], work / "first/stage3.elf")
                self.assertEqual(emit.call_count, 2 if field in emitted else 1)
                self.assertFalse((work / "second/receipt.json").exists())
                self.assertFalse((work / "proof.json").exists())


if __name__ == "__main__":
    unittest.main()
