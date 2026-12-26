"""Exercise the orchestration separately from the multi-hour VM build."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_gen9_vm_succession as gen9


class Gen9DriverTests(unittest.TestCase):
    def test_reject_parent_drift_before_build(self):
        report = json.loads(gen9.REFERENCE.read_text())
        report["parent_compiler"]["artifact_sha256"] = "0" * 64
        with patch.object(gen9, "succession") as driver, patch.object(sys, "argv", ["test", "--execute"]):
            driver.run_preflight.return_value = report
            with self.assertRaisesRegex(RuntimeError, "parent or frozen"):
                gen9.main()
            driver.run_build_generation.assert_not_called()

    def test_pass_child_directly_to_independent_verification(self):
        report = json.loads(gen9.REFERENCE.read_text())
        with tempfile.TemporaryDirectory() as root, patch.object(
            gen9, "succession"
        ) as driver, patch.object(sys, "argv", ["test", "--execute"]):
            report["frozen_compiler_input"].update(locked_stage0_revision="", locked_stage0_sha256="")
            report["custody_dir"] = root
            driver.run_preflight.return_value = report
            artifact = Path(root) / "child.json"
            driver.run_build_generation.return_value = {
                **report, "status": "completed", "build_result": {"artifact_path": str(artifact)}
            }
            driver.run_fixed_point_verification.return_value = {"status": "fixed_point_mismatch"}
            with self.assertRaisesRegex(RuntimeError, "self-build failed"):
                gen9.main()
            self.assertEqual(driver.run_fixed_point_verification.call_args.kwargs["child_artifact"], artifact)
            self.assertTrue(driver.run_build_generation.call_args.kwargs["keep_checkpoint"])
            self.assertTrue(driver.run_build_generation.call_args.kwargs["reference_free"])

    def test_refuses_reference_bound_preflight(self):
        with patch.object(gen9, "succession") as driver, patch.object(sys, "argv", ["test", "--execute"]):
            driver.run_preflight.return_value = json.loads(gen9.REFERENCE.read_text())
            with self.assertRaisesRegex(RuntimeError, "unexpected Stage-0"):
                gen9.main()
            driver.run_build_generation.assert_not_called()
