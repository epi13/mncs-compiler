#!/usr/bin/env python3
"""Regression tests for authoritative whole-ecosystem MNCS source discovery
and ownership classification (`tools/ecosystem_inventory.py`).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_generations  # noqa: E402
import ecosystem_inventory as ei  # noqa: E402
import family_production_parity as fam_prod  # noqa: E402
import native_test_comparison_bridge as nt_bridge  # noqa: E402


class EcosystemInventoryTest(unittest.TestCase):
    def test_classification_rules_cover_all_categories(self) -> None:
        cases = [
            ("mncs-stdlib", "library/core/bounds.mncs", "module mncs.core.bounds.v1;\nfn f()->(r:i64){return 0;}\n", "mncs.core.bounds.v1", "production_library"),
            ("mncs-stdlib", "library/family/rfc_status.mncs", "module mncs.family.rfc_status.v1;\nfn f()->(r:i64){return 0;}\n", "mncs.family.rfc_status.v1", "production_library"),
            ("mncs-stdlib", "library/jit/layout.mncs", "module mncs.jit.layout.v1;\nfn f()->(r:i64){return 0;}\n", "mncs.jit.layout.v1", "production_library"),
            ("MNCS-Commons", "src/mncs_commons/obligations.mncs", "module mncs.commons.family.obligations.v1;\n", "mncs.commons.family.obligations.v1", "production_library"),
            ("mncs-language", "library/core/bounds.mncs", "module mncs.core.bounds.v1;\n", "mncs.core.bounds.v1", "generated_or_historical"),
            ("mncs-compiler", "src/compiler/decl.mncs", "module mncs.compiler.decl.v1;\n", "mncs.compiler.decl.v1", "compiler_implementation"),
            ("mncs-doctor", "mncs/doctor/check.mncs", "module mncs.doctor.check.v1;\nfn run()->(r:i64){return 0;}\n", "mncs.doctor.check.v1", "executable_production_module"),
            ("mncs-test", "native/mncs/test/obligation_selection.mncs", "module mncs.test.obligation_selection;\nfn selection_app(c: ApplicationContext) -> (r: ApplicationExit) capability test_artifact {}\n", "mncs.test.obligation_selection", "native_application_or_provider"),
            ("mncs-compiler", "tests/decl_suite.mncs", "module mncs.tests.decl;\ntest t() -> (r: i64) { return 0; }\n", "mncs.tests.decl", "test_suite"),
            ("mncs-lineage", "language/variants/g0-rollback.mncs", "module lineage.synthetic.g0.v1;\n", "lineage.synthetic.g0.v1", "fixture_or_negative_control"),
            ("mncs-lineage", "language/synthetic-lineage-g0.mncs", "module lineage.synthetic.g0.v1;\n", "lineage.synthetic.g0.v1", "fixture_or_negative_control"),
            ("mncs-language", "examples/source/cre1.mncs", "module examples.cre1;\n", "examples.cre1", "example_or_demo"),
            ("mncs-compiler", "pressure/repro.mncs", "module pressure.repro;\n", "pressure.repro", "experimental_or_pressure_repro"),
            ("mncs-example", "src/broken.mncs", "// no module declaration\n", None, "unresolved"),
        ]
        for repo, rel, body, mod, expected in cases:
            cat, _ = ei.classify_mncs_source(repo, rel, body, mod)
            self.assertEqual(cat, expected, f"{repo}/{rel} expected {expected}, got {cat}")

    def test_hidden_directories_excluded_from_ecosystem_discovery(self) -> None:
        self.assertFalse(ei._is_mncs_ecosystem_dir(".mncs-native-family-campaign-20260919-mncds", Path("/tmp"), set()))
        self.assertFalse(ei._is_mncs_ecosystem_dir(".worktrees", Path("/tmp"), set()))

    def test_live_workspace_inventory_discovers_omitted_production_repos_and_preserves_120_cohort(self) -> None:
        ws = compiler_generations.resolve_main_checkout(ROOT).parent
        inv = ei.discover_ecosystem_inventory(ws)
        summary = inv["summary"]
        self.assertEqual(summary["unresolved_files_count"], 0)
        self.assertEqual(summary["discovery_errors_count"], 0)
        self.assertEqual(summary["historical_120_cohort_modules"], 120)
        self.assertGreater(summary["distinct_production_modules"], 400)
        # A production module can occur in multiple tracked checkouts. Each
        # duplicate group must account for precisely one canonical owner.
        extra = 0
        for group in inv["duplicate_module_identities"]:
            production = [row for row in group["occurrences"] if row["category"] in ei.PRODUCTION_CATEGORIES]
            if production:
                self.assertIn(group["canonical_owner"]["category"], ei.PRODUCTION_CATEGORIES)
                extra += len(production) - 1
        self.assertEqual(summary["distinct_production_modules"] + extra,
                         summary["production_files_including_duplicates"])

        per_repo = inv["corrected_production_inventory"]["per_repository_counts"]
        for expected_repo in (
            "mncs-doctor",
            "mncs-automation",
            "mncs-forge",
            "MNCS-Commons",
            "mncs-stdlib",
            "mncs-test",
            "mncs-vm",
            "mncs-cli",
            "mncs-environment",
            "mncs-debug",
            "mncs-language-service",
        ):
            self.assertGreater(per_repo.get(expected_repo, 0), 0, f"missing production modules for {expected_repo}")

        # Verify authoritative workspace module index resolves previously missing Commons & newly discovered modules
        mod_index = nt_bridge.build_workspace_module_index(ws)
        for required_mod in (
            "mncs.commons.family.obligations.v1",
            "mncs.family.rfc_status.v1",
            "mncs.automation.coherence.v1",
            "mncs.core.status.v1",
        ):
            self.assertIn(required_mod, mod_index, f"module index missing {required_mod}")
        # Ensure mncs-stdlib wins over mncs-language bootstrap mirror
        self.assertIn("mncs-stdlib", str(mod_index["mncs.core.status.v1"]))

        # Verify family_production_parity exposes dual denominators with zero hardcoded coverage
        fam_inv = fam_prod.inventory_family_production_modules(ws)
        self.assertEqual(fam_inv["historical_120_cohort_total_modules"], 120)
        self.assertEqual(fam_inv["total_production_modules"], summary["distinct_production_modules"])
        self.assertNotIn("covered_verified_gen3_modules", fam_inv)


if __name__ == "__main__":
    unittest.main()
