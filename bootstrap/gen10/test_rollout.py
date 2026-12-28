import unittest

from rollout import roll, validate

HASH = "1" * 64
PLAN = [{"worker": name, "sha256": HASH} for name in ("first", "second", "third")]


class TestRollout(unittest.TestCase):
    def test_bad_manifest(self):
        for plan in (
            [],
            PLAN + PLAN,
            [{"worker": "../bad", "sha256": HASH}],
            [{"worker": "x", "sha256": "bad"}],
            [dict(PLAN[0], command="other")],
        ):
            with self.assertRaises(ValueError):
                validate(plan)

    def test_stop_on_bad_digest(self):
        events = []

        def verify(worker):
            return {"sha256": HASH if worker == "first" else "2" * 64, "results": [1]}

        with self.assertRaisesRegex(ValueError, "wrong executable"):
            roll(
                PLAN, verify, lambda op, name, digest: events.append((op, name)) or True
            )
        self.assertEqual(
            events,
            [("activate", "first"), ("activate", "second"), ("rollback", "second")],
        )

    def test_failed_canary(self):
        events = []

        def fail(worker):
            raise RuntimeError("proof failed")

        with self.assertRaises(RuntimeError):
            roll(PLAN, fail, lambda op, name, digest: events.append((op, name)) or True)
        self.assertEqual(events, [("activate", "first"), ("rollback", "first")])

    def test_no_rollback_for_uncertain_activation(self):
        events = []

        def fail(op, name, digest):
            events.append(op)
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            roll(PLAN, self.fail, fail)
        self.assertEqual(events, ["activate"])

    def test_unchanged_never_rolls_back(self):
        events = []
        with self.assertRaises(ValueError):
            roll(
                PLAN,
                lambda name: {"sha256": "0" * 64},
                lambda op, name, digest: events.append(op) or False,
            )
        self.assertEqual(events, ["activate"])

    def test_inconsistent_report(self):
        with self.assertRaisesRegex(ValueError, "inconsistent proofs"):
            roll(PLAN, lambda name: {"sha256": HASH, "results": [name]})


if __name__ == "__main__":
    unittest.main()
