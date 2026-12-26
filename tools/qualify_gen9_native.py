"""Experimental C11 succession. Preserve the VM parent and never update the generation catalog."""
from pathlib import Path
import hashlib
import json
import subprocess
import time
import compiler_succession as cs
import qualify_native_c11_compiler as native

ROOT = Path(__file__).resolve().parents[1]
PARENT = '3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def main():
    started = time.monotonic()
    revision = subprocess.check_output(['git', 'log', '-1', '--format=%H', '--', 'src/compiler'], cwd=ROOT, text=True).strip()
    subprocess.run(['git', 'diff', '--exit-code', revision, '--', 'src/compiler'], cwd=ROOT, check=True)
    closure = cs.freeze_compiler_closure(sealing_compiler_revision=revision)
    manifest = closure['manifest_sha256']
    root = cs.BATCH.single_emit.MAIN_ROOT
    parent = root / '.build/artifact-custody/compiler-succession/gen-839a18e71119-from-93a3e0c68825/vm_emit_4096_1024_gen_839a18e71119.artifact.json'
    require(digest(parent) == PARENT, 'Gen 8 parent changed')
    work = ROOT / '.build' / ('gen9-native-' + manifest[:12])
    work.mkdir(parents=True, exist_ok=True)
    vm = Path(cs.BATCH.single_emit.VM_BIN).resolve()
    pinned = work / 'admission-vm'
    import shutil
    if not pinned.exists():
        shutil.copy2(vm, pinned)
    receipt = dict(schema='mncs-compiler.gen9-native-experiment/1', revision=revision,
                   manifest=manifest, sources=closure['closure_source_summary'],
                   parent=PARENT, vm=digest(pinned), builds=[], passed=False)
    path = work / 'receipt.json'

    complete = False
    if path.is_file():
        previous = json.loads(path.read_text())
        for key in ('schema','revision','manifest','sources','parent','vm'):
            require(previous[key] == receipt[key], 'checkpoint mismatch: ' + key)
        receipt['builds'] = previous['builds']
        complete = previous['passed'] and len(receipt['builds']) == 3
        started -= previous['elapsed_seconds']

    def save():
        if complete:
            return
        receipt['elapsed_seconds'] = time.monotonic() - started
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(receipt, indent=2) + '\n')
        tmp.replace(path)

    def admit(artifact, expected_id=None):
        result = subprocess.run([str(pinned), 'admit', '--artifact', str(artifact)],
                                capture_output=True, text=True, check=True)
        admitted = json.loads(result.stdout)
        require(admitted.get('status') == 'admitted', 'VM admission failed')
        if expected_id is not None:
            require(admitted['artifact_id'] == expected_id, 'admitted identity changed')

    print(work, flush=True)
    save()
    admit(parent)
    artifact = parent
    for stage in range(1, 4):
        name = 'stage' + str(stage)
        elf = work / (name + '.elf')
        if len(receipt['builds']) >= stage:
            entry = receipt['builds'][stage - 1]
            require(entry['input'] == digest(artifact), 'wrong checkpoint parent')
            require(digest(elf) == entry['compiler']['elf_sha256'], 'ELF changed')
            require(digest(work / (name + '.c')) == entry['compiler']['c_sha256'], 'C source changed')
            artifact = work / (name + '.artifact.json')
            require(entry['output']['sealed_sha256'] == digest(artifact), 'checkpoint changed')
            admit(artifact, entry['output']['artifact_id'])
            continue
        info = native._build_native_compiler_elf(artifact, work / (name + '.c'), elf)
        entry = dict(input=digest(artifact), compiler={k:v for k,v in info.items() if k != 'emitter'})
        artifact = work / (name + '.artifact.json')
        entry['output'] = native._run_native_compiler_elf(
            elf, info['emitter'], info['entry_id'], closure['sources'],
            closure['selected_source_index'], closure['target_callable'],
            sealing_rev=revision, closure_digests=closure['closure_digests'],
            emitter_source_sha256=closure['emitter_source_sha256'],
            stage0_revision=closure['locked_stage0_revision'], out_art_path=artifact)
        admit(artifact, entry['output']['artifact_id'])
        require(entry['output']['sealed_sha256'] == digest(artifact), 'sealed output changed')
        receipt['builds'].append(entry)
        save()
        print(name, entry['output'], flush=True)
    a,b,c = receipt['builds']
    checks = {key: b['output'][key] == c['output'][key]
              for key in ('sealed_sha256','wire_json_sha256','artifact_id','sealed_bytes','function_count')}
    checks['c11'] = b['compiler']['c_sha256'] == c['compiler']['c_sha256']
    checks['parent_child_parity'] = a['output']['sealed_sha256'] == b['output']['sealed_sha256']
    checks['source_unchanged'] = cs.freeze_compiler_closure()['manifest_sha256'] == manifest
    checks['admission_vm_unchanged'] = digest(pinned) == receipt['vm']
    receipt.update(checks=checks, passed=all(checks.values()))
    save()
    require(receipt['passed'], checks)
    for i, build in enumerate(receipt['builds'], 1):
        sidecar = dict(schema='mncs-compiler.experimental-native-provenance/1',
                       compiler_revision=revision, compiler_source_manifest_sha256=manifest,
                       artifact_sha256=build['output']['sealed_sha256'],
                       artifact_id=build['output']['artifact_id'], producer_sha256=build['input'],
                       receipt_sha256=digest(path), stage=i, canonical_promotion=False)
        (work / f'stage{i}.artifact.provenance.json').write_text(
            json.dumps(sidecar, indent=2) + '\n')


if __name__ == '__main__':
    main()
