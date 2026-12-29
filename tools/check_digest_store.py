"""Check a Store-backed Environment digest invocation against its local outputs."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

CAPABILITY = ('mncs-compiler:verification-executor/'
              'mncs-compiler.native-test-digest-effectful-app-canonical-vm')
REPORT = 'native-app-readiness-test-digest-app.json'
CHUNK = 768 * 1024


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(invocation, session, local_report, local_artifact, read):
    require(invocation['capability'] == CAPABILITY and invocation['status'] == 'ok'
            and invocation['returncode'] == 0 and invocation['truncated'] is False,
            'incomplete digest invocation')
    result = json.loads(invocation['stdout'])
    require(result['status'] == 'passed' and result['case_count'] == 3, 'digest cases')
    binding = invocation['binding_id']
    reference = invocation['artifact_store_ref']
    require(reference.startswith(f'mncs-store:{session}:capability-invocation-artifacts:'),
            'unexpected Store session')
    parts = (len(local_artifact) + CHUNK - 1) // CHUNK
    require(1 <= parts <= 3 and len(local_report) <= CHUNK, 'artifact bounds')
    names = [REPORT] + [f'test-digest-app.vm.json.part-{i:02d}' for i in range(parts)]
    entries = result['environment_artifacts']
    require([item['path'] for item in entries] == names
            and invocation['artifact_file_count'] == len(names)
            and invocation['artifact_byte_count'] == len(local_report) + len(local_artifact),
            'unexpected artifact inventory')
    for i, (name, entry) in enumerate(zip(names, entries, strict=True)):
        row = read(session, binding, name)
        require(row['schema_version'] == 'mncs.environment.artifact-read/1'
                and row['session_id'] == session and row['binding_id'] == binding
                and row['capability'] == CAPABILITY and row['store_reference'] == reference
                and row['path'] == name, 'artifact binding changed')
        expected = local_report if i == 0 else local_artifact[(i-1)*CHUNK:i*CHUNK]
        require(row['byte_count'] == entry['byte_count'] == len(expected)
                and row['sha256'] == entry['sha256'] == digest(expected)
                and base64.b64decode(row['content_base64'], validate=True) == expected,
                'artifact bytes differ')
    report = json.loads(local_report)
    build = report['build']
    identity = json.loads(local_artifact)['artifact_id']
    require(build['artifact_identity'] == result['artifact_identity'] == identity
            and build['artifact_file_sha256'] == result['artifact_file_sha256'] == digest(local_artifact)
            and build['artifact_bytes'] == result['artifact_bytes'] == len(local_artifact),
            'VM artifact mismatch')
    execution = report['execution']
    batch = execution['retained_session_batch']
    require(batch['artifact_identity'] == identity and batch['calls_in_one_process'] == 7
            and execution['exact_result_agreement'] is True, 'retained VM session')
    cases = execution['canonical_vm_cases']
    require([case['case_index'] for case in cases] == [0, 1, 2], 'case order')
    for case, oracle in zip(cases, execution['stage0_result_sha256'], strict=True):
        require(case['artifact_identity'] == identity
                and case['output_sha256'] == case['stage0_output_sha256'] == oracle
                and case['effect_operations'] == ['structured_read', 'structured_write']
                and case['effect_outcomes'] == ['completed', 'completed'], 'VM case mismatch')
    cli = report.get('native_cli_replay')
    require(cli and cli == result.get('native_cli_replay') and len(cli['output_sha256']) == 3
            and [cli[k] for k in ('missing_grant_exit', 'occupied_destination_exit',
                                  'invalid_request_exit')] == [2, 3, 4], 'native CLI replay')
    return dict(artifact_identity=identity, artifact_sha256=digest(local_artifact),
                report_sha256=digest(local_report), parts=parts, cases=len(cases),
                session_calls=batch['calls_in_one_process'], native_cli_replay=cli)


def read_store(session, binding, name):
    return json.loads(subprocess.check_output(
        ['mncs-env', 'artifact-read', session, CAPABILITY, binding, name], timeout=90))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session')
    for field in ('invocation', 'report', 'artifact'):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(json.loads(args.invocation.read_bytes()), args.session,
                            args.report.read_bytes(), args.artifact.read_bytes(), read_store)))
