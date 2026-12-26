"""Offline transport and independent runtime admission controls."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen9

VM = Path(os.environ.get("MNCS_VM", gen9.ROOT.parent / "mncs-vm/target/release/mncs-vm"))
EXE = gen9.ROOT / ".build/gen9/stage3.elf"
TARGET = "mncs:0.2:function:example.native::value"
SOURCE = b"mncs 0.18; module example.native; fn value() -> (r: u64) { return 42; }"


class NativeTransport(unittest.TestCase):
    def test_bounds_and_duplicate_identity(self):
        for sources in ([], [("x", b"")], [("x", SOURCE)] * 2,
                        [("x", b"a" * 1048577)], [(str(i), b"x") for i in range(65)]):
            with self.assertRaises(ValueError):
                gen9.project_bytes(sources, TARGET)

    def test_unknown_seed_cannot_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "test.json"
            with self.assertRaisesRegex(ValueError, "unrecognized"):
                gen9.build([("a", SOURCE)], TARGET, Path(__file__), VM, output)
            self.assertFalse(output.exists())

    @unittest.skipUnless(EXE.is_file() and VM.is_file(), "Gen 9 ELF and VM required")
    def test_independent_admission_and_negative(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "test.json"
            result = gen9.build([("a", SOURCE)], TARGET, EXE, VM, output)
            self.assertEqual(gen9.digest(output.read_bytes()), result["sha256"])
            self.assertNotIn(b"stage0-host-execution-lock", output.read_bytes())
            with self.assertRaises(FileExistsError):
                gen9.build([("a", SOURCE)], TARGET, EXE, VM, output)
            other = output.with_name("bad.json")
            with self.assertRaises(ValueError):
                gen9.build([("a", SOURCE.replace(b"42", b"missing"))], TARGET, EXE, VM, other)
            self.assertFalse(other.exists())
