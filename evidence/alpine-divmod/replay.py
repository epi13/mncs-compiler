"""Local experiment only. Never register the candidate as a trusted seed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
root = here.parents[1]
sys.path.insert(0, str(root / 'tools'))
import gen9
from mncs_c11_backend import C11Emitter, decode_dag_ssa_module
from rebuild_gen9 import sources_for


def require(ok, message):
    if not ok:
        raise ValueError(message)


def emit(exe, sources, target, vm, folder, compiler_entry):
    # This executable must be the exact experimental child in the receipt.
    data = exe.read_bytes()
    require(gen9.digest(data) == proof['matching_elf_sha256'], 'different candidate')
    folder.mkdir()
    request = folder / 'request'
    request.write_bytes(gen9.project_bytes(sources, target))
    wire = folder / 'wire'
    subprocess.run([exe, request, wire], check=True, timeout=240)
    result = json.loads(wire.read_bytes(), object_hook=gen9.decode)['value']
    product = gen9.package_native_vm_artifact(
        result, sources[-1][1], allow_multi_module=True,
        closure_source_digests=[(k, gen9.digest(b)) for k, b in sources],
        producer_identity='sha256:' + gen9.digest(data), producer_entry=compiler_entry,
        ssa_producer_entry='mncs.compiler.project.v1::compile_project_target_with_context')
    path = folder / 'artifact.json'
    path.write_text(json.dumps(product, sort_keys=True, separators=(',', ':')))
    admission = json.loads(subprocess.check_output([vm, 'admit', '--artifact', path], timeout=90))
    require(admission['status'] == 'admitted' and admission['artifact_id'] == product['artifact_id'],
            'VM admission failed')
    return path, product['artifact_id']


def compile_native(artifact, entry):
    folder = artifact.parent
    emitter = C11Emitter(decode_dag_ssa_module(json.loads(artifact.read_bytes())))
    source = folder / 'candidate.c'
    source.write_text(emitter.emit_runtime_binary(entry))
    require(gen9.digest(source.read_bytes()) == proof['matching_c_sha256'], 'C drift')
    exe = folder / 'candidate.elf'
    subprocess.run(['gcc', '-std=c11', '-O1', '-Wall', '-Wextra', '-Wno-unused-function',
                    '-Werror', source.name, '-o', exe.name, '-lm'], cwd=folder, check=True, timeout=300)
    require(gen9.digest(exe.read_bytes()) == proof['matching_elf_sha256'], 'ELF drift')
    return exe


def replay(projects, work):
    vm = projects / 'mncs-vm/target/release/mncs-vm'
    seed = projects / 'mncs-compiler/.build/gen10/stage3.elf'
    require(gen9.digest(vm.read_bytes()) == proof['vm_sha256'], 'different VM')
    snapshot = dict(sources=[dict(source_id=k, sha256=v) for k, v in proof['closure']])
    sources = sources_for(snapshot, projects / 'mncs-stdlib/library/std')
    entry = proof['target']
    first = work / 'first'
    first.mkdir()
    artifact = first / 'artifact.json'
    result = gen9.build(sources, entry, seed, vm, artifact, gen10=True)
    require(result['sha256'] == proof['sha256'], 'first artifact drift')
    child = compile_native(artifact, entry)
    path, identity = emit(child, sources, entry, vm, work / 'second', entry)
    require(identity == proof['self_artifact_id'] and gen9.digest(path.read_bytes()) ==
            proof['self_artifact_sha256'], 'second artifact drift')
    compile_native(path, entry)
    samples = json.loads((here / 'fixtures.json').read_bytes())
    for i, sample in enumerate(samples):
        fn = sample['callable']
        name = fn.split('::')[0].split('.')[-1]
        source = (root / 'tests/decl_literal_divmod.mncs' if i == 0 else
                  here / 'ssh_route.mncs').read_bytes()
        require(gen9.digest(source) == sample['source_sha256'], 'fixture drift')
        folder = work / name
        path, identity = emit(child, [('0_' + name + '.mncs', source)], 'mncs:0.2:function:' + fn,
                              vm, folder, entry)
        require(identity == sample['candidate']['id'], 'fixture artifact drift')
        for args, expected in zip(sample['arguments'], sample['candidate']['results'], strict=True):
            values = [{'boolean': {'value': x}} if type(x) is bool else
                      {'integer': {'type': {'bits': 64, 'signed': False}, 'value': x}} for x in args]
            inp = folder / 'args'
            inp.write_text(json.dumps(values))
            run = json.loads(subprocess.check_output(
                [vm, 'run', '--artifact', path, '--callable', fn, '--args', inp], timeout=20))
            require(run['record']['returned'] == expected, 'wrong operand order or value')
        print(fn, len(sample['arguments']), 'passed')


if __name__ == '__main__':
    proof = json.loads((here / 'convergence.json').read_bytes())
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('projects', type=Path)
    parser.add_argument('--keep', type=Path, help='new directory for verified C and host ELF')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp).resolve()
        replay(args.projects.resolve(), work)
        if args.keep:
            args.keep.mkdir(mode=0o700)
            for name in ('candidate.c', 'candidate.elf'):
                (args.keep/name).write_bytes((work/'second'/name).read_bytes())
            (args.keep/'candidate.elf').chmod(0o500)
