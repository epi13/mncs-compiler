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

    def test_session_projection(self):
        import json
        from hashlib import sha256
        from check_session_projection import BYTECODE, COMPILED, HERE

        evidence = HERE.parent / "evidence/gen10-native"
        report = json.loads((evidence / "session-projection.json").read_bytes())
        admission = json.loads((evidence / "library-priority.json").read_bytes())
        self.assertEqual(report["cli_sha256"], admission["cli_sha256"])
        for path in ("structured_effects.mncs", "session_projection.mncs"):
            self.assertEqual(report["inputs"][path], sha256((HERE / path).read_bytes()).hexdigest())
        for path in ("std/encoding.mncs", "std/hex.mncs", "std/sha256.mncs"):
            self.assertEqual(report["inputs"][path], admission["inputs"][path])
        self.assertEqual(report["snapshot_bytes"], 563)
        self.assertEqual(report["resumed_generation"], 3)
        self.assertEqual(report["missing_grant"], "unsupported")
        self.assertIs(report["changed_record_accepted"], False)
        self.assertEqual(set(report["targets"]), {BYTECODE, *COMPILED})
        self.assertTrue(report["targets"][BYTECODE]["emitted"])
        for backend in COMPILED:
            self.assertEqual(report["targets"][backend],
                             dict(emitted=False, unsupported=["read", "write", "digest"]))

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

    def test_compiler_observation_order(self):
        from check_compiler_pressures import head

        earlier = dict(observedAt="2026-12-29T15:00:00+01:00", id="a")
        latest = dict(observedAt="2026-12-29T14:30:00Z", id="b")
        self.assertEqual(head([latest, earlier]), latest)
        self.assertEqual(head([earlier, latest]), latest)
        self.assertIsNone(head([]))
        with self.assertRaises(ValueError):
            head([latest, dict(latest, id="c")])

    def test_compiler_plan_coverage(self):
        from collections import Counter
        import json
        from pathlib import Path
        from check_compiler_pressures import LINKS, batches

        root = Path(__file__).resolve().parents[1] / "evidence/gen10-native"
        plan = json.loads((root / "compiler-pressure-plan.json").read_bytes())
        live = json.loads((root / "live-pressure-plan.json").read_bytes())
        for field in ("commons", "planner_sha256", "cli_sha256"):
            self.assertEqual(plan[field], live[field])
        rows = plan["links"]
        self.assertEqual(Counter(str(row["decision"]) for row in rows), plan["counts"])
        self.assertEqual({row["source"]["identity"] for row in rows
                          if row["source"]["identity"].startswith("CP-")},
                         {f"CP-{n:04d}" for n in range(1, 44)})
        self.assertEqual(len({r["pressure"] for r in rows if r["source"]["identity"] == "CP-0024"}), 2)
        observed = {(r["source"]["identity"], r["source"]["path"], r["pressure"]) for r in rows}
        self.assertEqual(set(LINKS) - observed, set())
        self.assertEqual(len(observed), len(rows))
        grouped = batches(rows)
        self.assertEqual(sum(map(len, grouped)), len(rows))
        for group in grouped:
            self.assertLessEqual(len(group), 128)
            self.assertEqual(len({(r["source"]["identity"], r["source"]["path"]) for r in group}), len(group))
        for row in rows:
            if row["decision"] == 0:
                self.assertTrue(row["admitted"])
                self.assertEqual(row["source"], row["prior"])
            elif row["decision"] == 1:
                self.assertIsNone(row["prior"])
            elif row["decision"] == 2:
                self.assertNotEqual(row["prior"]["sha256"], row["source"]["sha256"])

    def test_compiler_history_replay(self):
        from unittest.mock import patch
        import check_compiler_pressures as audit

        path = "pressure/0044-example.md"
        alias = "mncs-compiler:CP-0044"
        registry = [dict(id="p", legacyIds=[alias])]
        prior = dict(repository=audit.REPO, identity="CP-0044", path=path,
                     revision="a" * 40, sha256=audit.digest(b"old"))
        observation = dict(repository=audit.REPO, sourceRef=prior, pressureId="p",
                           observedAt="2026-12-29T01:00:00Z", id="obs")
        observation["metadata"] = dict(compilerPressureId="CP-0044", sourceSha256=prior["sha256"])
        heads = {"CP-0044": "obs"}
        records = dict(records=registry, observations=[observation])
        current = "b" * 40
        blobs = {prior["revision"]: b"old", current: b"old"}

        def git(repo, command, *args):
            if command == "show":
                import json
                self.assertEqual(args, ("snapshot:evidence/compiler-pressure-heads.json",))
                return json.dumps(heads).encode()
            if command == "ls-tree":
                return path.encode()
            if command == "log":
                return current.encode()
            self.assertEqual((command, args[0]), ("cat-file", "blob"))
            revision, name = args[1].split(":")
            self.assertEqual(name, path)
            return blobs[revision]

        def replay():
            return audit.collect("compiler", current, "commons", "snapshot")

        with patch.object(audit, "LINKS", ()), patch.object(audit, "git", git), \
                patch.object(audit, "records", lambda repo, rev, key: records[key]):
            rows, verified, skipped = replay()
            self.assertEqual((verified, skipped), (1, 0))
            self.assertEqual(rows[0]["source"], prior)
            with patch.dict(heads, {"CP-0044": "older"}), self.assertRaisesRegex(ValueError, "invalid Commons compiler head"):
                replay()
            with patch.dict(heads, {"CP-0045": "extra"}), self.assertRaisesRegex(ValueError, "inventories differ"):
                replay()
            with patch.dict(observation["metadata"], {"sourceSha256": "0" * 64}), self.assertRaisesRegex(ValueError, "invalid Commons compiler head"):
                replay()
            blobs[current] = b"new"
            self.assertEqual(replay()[0][0]["source"],
                             dict(prior, revision=current, sha256=audit.digest(b"new")))
            blobs[prior["revision"]] = b"invalid"
            with self.assertRaisesRegex(ValueError, "historical digest mismatch"):
                replay()
            registry.append(dict(id="second", legacyIds=[alias]))
            with self.assertRaisesRegex(ValueError, "ambiguous alias"):
                replay()
            registry.clear()
            with self.assertRaisesRegex(ValueError, "missing Commons alias"):
                replay()

    def test_commons_snapshot_is_pinned_and_checks_ids(self):
        import tempfile
        from pathlib import Path
        from check_live_pressures import git, records, revision

        with tempfile.TemporaryDirectory() as root:
            git(root, "init", "-q")
            path = Path(root, "pressures/records/p.json")
            path.parent.mkdir(parents=True)
            for name in ("p", "wrong"):
                path.write_text('{"id":"' + name + '"}')
                git(root, "add", "pressures")
                git(root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "--no-gpg-sign", "-qm", name)
            prior = revision(root, "HEAD~1")
            self.assertEqual(list(records(root, prior, "records")), [{"id": "p"}])
            with self.assertRaisesRegex(ValueError, "p.json"):
                list(records(root, revision(root), "records"))
