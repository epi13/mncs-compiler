import unittest

from check_live_pressures import digest, select, verify


class LivePressures(unittest.TestCase):
    def test_joint_owner_and_payload_drift(self):
        row = dict(schema_version="mncs.environment.pressure/1", identity="prs_0123456789abcdef", owner="mncs-store / mncs-language (wire)",
                   title="wire", evidence=["first"])
        self.assertEqual(select([row]), {row["identity"]: digest(row)})
        self.assertNotEqual(select([row]), select([dict(row, evidence=["changed"])]))
        for invalid in ([], [row, row], [dict(row, owner="mncs-language-server")],
                        [dict(row, identity="invalid")]):
            with self.assertRaises(ValueError):
                select(invalid)

    def test_native_receipt_binding(self):
        inv = dict(sources=[dict(identity="one"), dict(identity="two")])
        auth = dict(revision="a" * 40)
        plan = dict(schema_version="mncs.plan/1", commons_revision=auth["revision"],
                    sources=inv["sources"], current=1, decisions=[0, 2] + [6] * 126)
        self.assertEqual(verify(plan, inv, auth, 5), [0, 2])
        for change in (dict(commons_revision="b" * 40), dict(sources=inv["sources"][::-1]),
                       dict(current=2), dict(decisions=[0, 2]), dict(decisions=[0, 2] + [0] * 126),
                       dict(decisions=[0, True] + [6] * 126)):
            with self.assertRaises(ValueError):
                verify(dict(plan, **change), inv, auth, 5)
        with self.assertRaises(ValueError):
            verify(plan, inv, auth, 0)

    def test_profile_capacity(self):
        import copy
        from hashlib import sha256
        import json
        from check_profile_capacity import FIXTURE, LIMITS, verify

        folder = FIXTURE.parents[1] / "evidence/gen10-native"
        evidence = json.loads((folder / "profile-capacity.json").read_bytes())
        self.assertEqual(evidence["pressure"], "MNCS-LANG-510A137D824C")
        self.assertEqual(evidence["fixture_sha256"], sha256(FIXTURE.read_bytes()).hexdigest())
        self.assertEqual(evidence["limits"], LIMITS)
        self.assertEqual(evidence["cli_sha256"],
                         json.loads((folder / "rotating-writers.json").read_bytes())["cli_sha256"])
        verify(evidence["report"])
        for fault in ("missing", "duplicate", "reference", "unstable", "empty"):
            report = copy.deepcopy(evidence["report"])
            case = report["predicates"][0]["cases"][0]
            if fault == "missing":
                case["backends"].pop()
            elif fault == "duplicate":
                case["backends"][0] = case["backends"][1]
            elif fault == "reference":
                case["reference"]["observed"][0]["boolean"]["value"] = False
            elif fault == "unstable":
                case["determinism_stable"] = False
            else:
                report["predicates"].clear()
            with self.assertRaises(ValueError, msg=fault):
                verify(report)

    def test_live_plan_evidence(self):
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        report = json.loads((root / "evidence/gen10-native/live-pressure-plan.json").read_bytes())
        self.assertTrue(report["identical_provider"])
        self.assertNotEqual(report["installed"], report["reviewed"])
        self.assertEqual(report["removed_or_reassigned"], [])
        self.assertEqual(len(report["decisions"]), 10)
        self.assertEqual(report["decisions"], dict.fromkeys(report["mappings"], 0))
        self.assertTrue(all(len(ids) == 1 for ids in report["mappings"].values()))
        self.assertEqual(report["controls"], [1, 2, 3, 4, 5] + [0] * 5)
