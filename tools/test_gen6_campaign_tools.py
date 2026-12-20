#!/usr/bin/env python3
"""Focused unit tests for Generation 6 campaign infrastructure:
- bounded multicore admission policy (tools/parallel_compiler.py)
- incremental public-interface vs private-body hashing (tools/incremental_compiler.py)
- canonical promotion readiness fail-closed invariants (tools/promotion_readiness.py)
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import incremental_compiler as inc  # noqa: E402
import parallel_compiler as par  # noqa: E402
import promotion_readiness as promo  # noqa: E402


class TestParallelPolicyMirror(unittest.TestCase):
    def test_healthy_caps_by_max_workers(self) -> None:
        env = {
            "available_cores": 8,
            "available_memory_mib": 16384,
            "per_worker_memory_mib": 1024,
            "max_workers_cap": 4,
            "psi_memory_some_avg10_x100": 0,
        }
        d = par.compute_admitted_workers(env, 12)
        self.assertEqual(d["admitted_workers"], 4)
        self.assertEqual(d["reason"], "BOUNDED_BY_CORES_OR_CAP")

    def test_low_memory_throttles_workers(self) -> None:
        env = {
            "available_cores": 8,
            "available_memory_mib": 2560,
            "per_worker_memory_mib": 1024,
            "max_workers_cap": 4,
            "psi_memory_some_avg10_x100": 0,
        }
        d = par.compute_admitted_workers(env, 12)
        self.assertEqual(d["admitted_workers"], 2)
        self.assertEqual(d["reason"], "THROTTLED_BY_MEMORY_BUDGET")

    def test_high_psi_forces_serial_execution(self) -> None:
        env = {
            "available_cores": 8,
            "available_memory_mib": 16384,
            "per_worker_memory_mib": 1024,
            "max_workers_cap": 4,
            "psi_memory_some_avg10_x100": 3000,
        }
        d = par.compute_admitted_workers(env, 12)
        self.assertEqual(d["admitted_workers"], 1)
        self.assertEqual(d["reason"], "THROTTLED_BY_MEMORY_PSI")

    def test_zero_pending_tasks_admits_zero(self) -> None:
        env = {
            "available_cores": 8,
            "available_memory_mib": 16384,
            "per_worker_memory_mib": 1024,
            "max_workers_cap": 4,
            "psi_memory_some_avg10_x100": 0,
        }
        d = par.compute_admitted_workers(env, 0)
        self.assertEqual(d["admitted_workers"], 0)
        self.assertEqual(d["reason"], "NO_PENDING_WORK")


class TestIncrementalInterfaceHashing(unittest.TestCase):
    def test_private_body_edit_preserves_public_interface_hash(self) -> None:
        src1 = "mncs 0.18;\nmodule m.v1;\nrecord R { a: i64 }\nfn f(x: i64) -> (y: i64) { return x + 1; }\n"
        src2 = "mncs 0.18;\nmodule m.v1;\nrecord R { a: i64 }\nfn f(x: i64) -> (y: i64) { let t: i64 = x * 2; return t + 99; }\n"
        self.assertEqual(inc.compute_public_interface_hash(src1), inc.compute_public_interface_hash(src2))
        self.assertNotEqual(inc.compute_private_body_hash(src1), inc.compute_private_body_hash(src2))

    def test_public_signature_or_record_edit_changes_public_interface_hash(self) -> None:
        src1 = "mncs 0.18;\nmodule m.v1;\nrecord R { a: i64 }\nfn f(x: i64) -> (y: i64) { return x + 1; }\n"
        src2 = "mncs 0.18;\nmodule m.v1;\nrecord R { a: i64, b: i64 }\nfn f(x: i64) -> (y: i64) { return x + 1; }\n"
        src3 = "mncs 0.18;\nmodule m.v1;\nrecord R { a: i64 }\nfn f(x: u64) -> (y: u64) { return x + 1; }\n"
        self.assertNotEqual(inc.compute_public_interface_hash(src1), inc.compute_public_interface_hash(src2))
        self.assertNotEqual(inc.compute_public_interface_hash(src1), inc.compute_public_interface_hash(src3))


class TestPromotionReadinessFailClosed(unittest.TestCase):
    def test_promotion_readiness_never_claims_promotion_without_governance(self) -> None:
        doc = promo.evaluate_promotion_readiness(checkout=ROOT)
        self.assertFalse(doc["canonical_compiler_promotion_claimed"])
        self.assertFalse(doc["promotion_eligible"])
        gates = {g["gate"]: g for g in doc["gates"]}
        self.assertFalse(gates["explicit_governance_approval"]["passed"])
        self.assertTrue(gates["fixed_point_reproducibility"]["passed"])


if __name__ == "__main__":
    unittest.main()
