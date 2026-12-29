"""Build Test's effectful digest with native SSA and replay the retained VM batch."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import test_vm_test_digest_app as app


def digest(value):
    return app.sha(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def replay(path, runner):
    artifact = json.loads(path.read_bytes())
    nodes = artifact['code']['mncs-selected-ssa']['module']['nodes']
    prefix = 'mncs:0.2:record-type:mncs.std.application.v1::ApplicationContext::'
    identity, = {node['S'] for node in nodes
                 if isinstance(node, dict) and node.get('S', '').startswith(prefix)}
    # The batch harness only needs the context record identity to encode argv.
    app.current_interface = {'types': {'records': [
        {'name': 'ApplicationContext', 'identity': identity}
    ]}}
    corpus = json.loads(app.FIXTURE_PATH.read_bytes())['execution']['inputs']
    inputs = [app.digest_request(row, artifact) for row in corpus]
    reference = json.loads(
        (app.ROOT / 'evidence/gen10-native/checkout-test-digest.json').read_bytes()
    )['cases']
    plans = [dict(case=f'success-{i}', provider_mode='success', argument=value)
             for i, value in enumerate(inputs)]
    plans[1:1] = [
        dict(case='denied', provider_mode='none', argument=inputs[0]),
        dict(case='invalid', provider_mode='success', argument=app.unsigned(7)),
        dict(case='write', provider_mode='fail-write', argument=inputs[0]),
        dict(case='interrupt', provider_mode='success', argument=inputs[0], step_budget=1),
    ]
    capability = 'mncs:0.2:capability:mncs.test.digest::digest_app::test_artifact'
    batch, rows, outputs, _, _ = app.sample_runner_batch(
        runner, capability, 'test_artifact', plans, artifact_path=path)
    if batch['artifact_id'] != artifact['artifact_id']:
        raise AssertionError('runner executed another artifact')
    expected = ['completed', 'capability_denied', 'provider_failure', 'completed',
                'budget_exhausted', 'completed', 'completed']
    if [row['outcome']['kind'] for row in rows] != expected or outputs[1:5] != [None] * 4:
        raise AssertionError('unexpected outcome or publication during failure controls')
    if app.support.decode_wire(rows[3]['returned_wire'][0])['exit_code'] != 3:
        raise AssertionError('write failure did not reach the application')
    for index, case in zip((0, 5, 6), reference, strict=True):
        row = rows[index]
        effects = row['record']['effects']
        if (digest(plans[index]['argument']) != case['input_sha256']
                or digest(outputs[index]) != case['stage0_output_sha256']
                or [e['request']['operation'] for e in effects] != case['effect_operations']
                or [e['outcome_tag'] for e in effects] != case['effect_outcomes']
                or app.support.decode_wire(row['returned_wire'][0])['exit_code'] != 0):
            raise AssertionError(f'digest replay mismatch at call {index}')
    return dict(artifact_id=batch['artifact_id'], outcomes=expected,
                output_sha256=[digest(outputs[i]) for i in (0, 5, 6)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('compiler', 'vm', 'runner'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'digest.vm.json'
        subprocess.run([
            sys.executable, app.ROOT / 'tools/gen9.py', '--compiler', args.compiler.resolve(),
            '--vm', args.vm.resolve(), '--target', 'mncs:0.2:function:mncs.test.digest::digest_app',
            '--output', path, app.MODULE_PATHS['mncs.core.sequences.v1'],
            app.MODULE_PATHS['mncs.std.application.v1'], app.MODULE_PATHS['mncs.test.assertions'],
            app.MODULE_PATHS['mncs.test.suite'], app.ROOT_SOURCE_PATH,
        ], check=True, stdout=subprocess.PIPE)
        print(json.dumps(replay(path, args.runner.resolve()), indent=2))


if __name__ == '__main__':
    main()
