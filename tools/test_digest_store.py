"""Offline transport controls. These fixtures do not establish a VM verdict."""
import base64
import json
import unittest

from check_digest_store import CAPABILITY, CHUNK, REPORT, digest, verify


class StoreReplay(unittest.TestCase):
    def setUp(self):
        self.artifact = json.dumps({'artifact_id': 'example', 'padding': 'x' * CHUNK}).encode()
        self.cli = dict(output_sha256=['a', 'b', 'c'], missing_grant_exit=2,
                        occupied_destination_exit=3, invalid_request_exit=4)
        self.build = dict(artifact_identity='example', artifact_bytes=len(self.artifact),
                          artifact_file_sha256=digest(self.artifact))
        self.cases = [dict(case_index=i, artifact_identity='example', output_sha256=str(i),
                           stage0_output_sha256=str(i), effect_outcomes=['completed'] * 2,
                           effect_operations=['structured_read', 'structured_write'])
                      for i in range(3)]
        self.batch = dict(artifact_identity='example', calls_in_one_process=7)

    def replay(self, change=None):
        execution = dict(retained_session_batch=self.batch, exact_result_agreement=True,
                         canonical_vm_cases=self.cases, stage0_result_sha256=['0', '1', '2'])
        report = json.dumps(dict(build=self.build, execution=execution,
                                 native_cli_replay=self.cli)).encode()
        files = {REPORT: report, 'test-digest-app.vm.json.part-00': self.artifact[:CHUNK],
                 'test-digest-app.vm.json.part-01': self.artifact[CHUNK:]}
        entries = [dict(path=k, byte_count=len(v), sha256=digest(v)) for k, v in files.items()]
        result = dict(self.build, status='passed', case_count=3, native_cli_replay=self.cli,
                      environment_artifacts=entries)
        ref = 'mncs-store:session:capability-invocation-artifacts:example'
        invocation = dict(capability=CAPABILITY, status='ok', returncode=0, truncated=False,
                          binding_id='binding', artifact_store_ref=ref, stdout=json.dumps(result),
                          artifact_file_count=3, artifact_byte_count=len(report) + len(self.artifact))

        def read(session, binding, name):
            data = files[name]
            row = dict(schema_version='mncs.environment.artifact-read/1', path=name,
                       binding_id=binding, session_id=session, store_reference=ref,
                       capability=CAPABILITY, byte_count=len(data), sha256=digest(data),
                       content_base64=base64.b64encode(data).decode())
            if change and name.endswith('01'):
                row[change] = 'AAAA'
            return row

        return verify(invocation, 'session', report, self.artifact, read)

    def test_last_part_must_match_invocation(self):
        self.assertEqual(self.replay()['parts'], 2)
        for field in ('binding_id', 'capability', 'path', 'session_id', 'store_reference',
                      'byte_count', 'sha256', 'content_base64'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.replay(field)

    def test_consistent_transport_cannot_mask_wrong_vm_result(self):
        self.cases[1]['output_sha256'] = 'other'
        with self.assertRaisesRegex(ValueError, 'VM case mismatch'):
            self.replay()

    def test_missing_cli_control(self):
        self.cli['missing_grant_exit'] = 0
        with self.assertRaisesRegex(ValueError, 'native CLI replay'):
            self.replay()
