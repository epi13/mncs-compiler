"""Reconstruct the historical oracle inputs without changing current sibling checkouts."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import ecosystem_gen7_expansion as ecosystem

ROOT = Path(__file__).resolve().parents[1]
MAIN = ecosystem.hosted.BATCH.single_emit.MAIN_ROOT


def sha(data):
    return hashlib.sha256(data).hexdigest()


def restore(path, expected, directory):
    if path.exists() and sha(path.read_bytes()) == expected:
        return path
    relative = path.resolve().relative_to(MAIN.parent)
    repo = MAIN.parent / relative.parts[0]
    local = relative.relative_to(relative.parts[0])
    revisions = subprocess.check_output(['git', 'log', '--format=%H', 'main', '--', str(local)], cwd=repo, text=True)
    for rev in revisions.splitlines():
        result = subprocess.run(['git', 'show', f'{rev}:{local}'], cwd=repo, capture_output=True)
        if result.returncode == 0 and sha(result.stdout) == expected:
            target = directory / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(result.stdout)
            return target
    raise ValueError(f'could not restore {path} at {expected}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    work = args.directory.resolve()
    receipt = json.loads((work / 'receipt.json').read_text())
    if not receipt['passed'] or len(receipt['builds']) != 3:
        raise ValueError('finish the native fixed point before replay')
    artifact = work / 'stage1.artifact.json'
    if sha(artifact.read_bytes()) != receipt['builds'][0]['output']['sealed_sha256']:
        raise ValueError('candidate changed')
    proof = json.loads((ROOT / 'artifacts/gen8/stage0-corpus.sources.json').read_text())
    import gzip
    raw = gzip.decompress((ROOT / 'artifacts/gen8/stage0-corpus.json.gz').read_bytes())
    if sha(raw) != proof['corpus_sha256']:
        raise ValueError('oracle changed')
    corpus = json.loads(raw)
    with tempfile.TemporaryDirectory() as tmp:
        inputs = {}
        for row in corpus['targets']:
            for pair in row['source_paths']:
                original = pair[1]
                if original not in inputs:
                    inputs[original] = restore(Path(original), proof['source_sha256'][original], Path(tmp))
                pair[1] = str(inputs[original])
        snapshot = Path(tmp) / 'inputs.json'
        snapshot.write_text(json.dumps(corpus))
        result = ecosystem.run_gen7_ecosystem_qualification(
            compiler_artifact=artifact, generation='experimental_gen9_' + receipt['manifest'][:12],
            workers=2, load_stage0_corpus=snapshot)
        result['source_proof_sha256'] = sha((ROOT / 'artifacts/gen8/stage0-corpus.sources.json').read_bytes())
        result['oracle_sha256'] = sha(raw)
        (work / 'ecosystem.json').write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    main()
