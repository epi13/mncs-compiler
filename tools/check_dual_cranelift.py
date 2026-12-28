"""Exercise two full compiler modules in a single pinned Cranelift probe."""
import json
import os
from pathlib import Path
import subprocess
import sys
from probe_paths import PROJECT_MODULES

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "mncs.compiler.project.v1"
SSA = "mncs.compiler.ssa.v1"


def integer(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def main(probe, library):
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("MNCS_PROBE_") and key != "MNCS_PROBE_CACHE_DIR":
            del env[key]
    env.update(
        MNCS_PROBE_BACKEND="cranelift",
        MNCS_PROBE_MODULES=PROJECT_MODULES,
        MNCS_PROBE_EXECUTION_MODULES=f"{PROJECT},{SSA}",
        MNCS_PROBE_LIBRARY_MODULES="mncs.std.text_utf8.v1",
        MNCS_LIBRARY_PATH=str(Path(library).resolve(strict=True)),
    )
    cases = [
        (PROJECT, "local_sig_bucket64", [2, 3, 4], 5),
        (SSA, "predecessor_or_zero", [9], 8),
        (PROJECT, "local_sig_bucket64", [1, 3, 4], 38),
        (SSA, "predecessor_or_zero", [0], 0),
    ]
    status = {"execution_status": True}
    requests = [status]
    for module, name, args, _ in cases:
        requests.append({"schema_version": "0.1", "target": {"module": module, "function": name},
                         "arguments": [integer(n) for n in args], "type_arguments": [],
                         "step_budget": 100000})
    requests.append(status)
    result = subprocess.run(
        [Path(probe).resolve(strict=True)], cwd=ROOT, env=env, check=True,
        input="".join(json.dumps(row) + "\n" for row in requests),
        stdout=subprocess.PIPE, text=True, timeout=1800,
    )
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    first = replies[0]
    assert len(replies) == len(requests) and replies[-1] == first, replies
    assert first["backend"] == "cranelift" and first["modules"] == first["retained_sessions"] == 2
    assert first["retained_by_module"] == {PROJECT: True, SSA: True}, first
    artifacts = {}
    for (module, name, _, expected), reply in zip(cases, replies[1:-1], strict=True):
        assert reply["status"] == "returned" and reply["returned"] == [integer(expected)], reply
        assert reply["target"] == {"module": module, "function": name}, reply
        assert reply["artifact_identity"] == artifacts.setdefault(module, reply["artifact_identity"])
    assert len(set(artifacts.values())) == 2
    print(json.dumps({"status": first, "artifacts": artifacts, "calls": len(cases)}, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    main(*sys.argv[1:])
