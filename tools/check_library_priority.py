"""Run Environment pressure-sync with a shared cache and relocated libraries."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def replay(cli, environment, stdlib, root):
    app = Path("native-applications/pressure-sync.json")
    source = Path("src/environment/pressure_sync.mncs")
    inputs = {}
    for path in (app, source):
        target = root / "environment" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(environment / path, target)
        inputs[str(path)] = sha256(target.read_bytes()).hexdigest()
    library = root / "mncs-stdlib/library"
    other = root / "other"
    (library / "std").mkdir(parents=True)
    for name in ("application", "encoding", "hex", "sha256"):
        path = Path("std") / (name + ".mncs")
        shutil.copyfile(stdlib / "library" / path, library / path)
        inputs[str(path)] = sha256((library / path).read_bytes()).hexdigest()
    shutil.copytree(library, other)
    item = dict(repository="mncs-environment", identity="cache", path="probe",
                revision="a"*40, sha256="b"*64)
    inventory = dict(schema_version="mncs.pressures/1", sources=[item])
    authority = dict(schema_version="mncs.commons/1", revision="c"*40,
                     observations=[dict(source=item, accepted=True, pressure="current")],
                     visible=["current"])
    for name, data in (("inventory", inventory), ("commons", authority)):
        (root / (name + ".json")).write_text(json.dumps(data))
    plan = root / "plan.json"
    events = {}

    def run(label, roots, expected):
        plan.unlink(missing_ok=True)
        flags = [arg for path in roots for arg in ("--library", str(path))]
        result = subprocess.run([cli, "run-app", root / "environment" / app, *flags,
                                 "--cache-dir", "cache", "--grant-structured", "snapshot",
                                 "--", "inventory.json", "commons.json", plan.name],
                                cwd=root, input=b"", capture_output=True, timeout=120,
                                env=dict(os.environ, MNCS_NATIVE_CACHE_TRACE="1"))
        trace = re.findall(r"mncs-native-cache status=(hit|miss) key=(sha256:[a-f0-9]{64})",
                           result.stderr.decode())
        if expected is None:
            if result.returncode != 4 or plan.exists() or b"standard library source is unavailable" not in result.stderr:
                raise ValueError((label, result.returncode, result.stderr[-400:]))
            events[label] = "missing-library"
            return
        if (result.returncode or [s for s, _ in trace] != expected
                or json.loads(plan.read_bytes()) != dict(schema_version="mncs.plan/1", sources=[item],
                    commons_revision=authority["revision"], current=1, decisions=[0]+[6]*127)):
            raise ValueError((label, result.returncode, result.stderr[-400:]))
        events[label] = expected
        return [key for _, key in trace]

    cold, warm = ["miss", "miss"], ["hit", "hit"]
    direct = run("descriptor", [], cold)
    if run("warm", [], warm) != direct:
        raise ValueError("unstable descriptor identity")
    ab = run("first", [library, other], ["miss", "hit"])
    ba = run("reversed", [other, library], cold)
    if any(x == y for x, y in zip(ab, ba)):
        raise ValueError("library priority did not change both cache keys")
    selected = other / "std/sha256.mncs"
    original = selected.read_bytes()
    selected.write_bytes(original + b"\n// source revision control\n")
    changed = run("changed", [other, library], cold)
    if any(x == y for x, y in zip(changed, ba)):
        raise ValueError("source revision did not change both cache keys")
    selected.write_bytes(original)
    if run("restored", [other, library], warm) != ba:
        raise ValueError("restored library did not reuse both keys")
    (library / "std/sha256.mncs").rename(root / "withheld.mncs")
    run("absent", [], None)
    return dict(cli_sha256=sha256(cli.read_bytes()).hexdigest(), inputs=inputs, events=events)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        print(json.dumps(replay(*(Path(p).resolve() for p in sys.argv[1:]), Path(work)), indent=2))
