"""Exercise two full compiler modules in a single pinned Cranelift probe."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from probe_paths import PROJECT_MODULES

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "mncs.compiler.project.v1"
SSA = "mncs.compiler.ssa.v1"


def integer(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def main(probe, library, mode="dual"):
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
    expected = {PROJECT, SSA}
    source, lexer = "mncs.compiler.source.v1", "mncs.compiler.lexer.v1"
    if mode == "implicit":
        env.pop("MNCS_PROBE_EXECUTION_MODULES")
        env["MNCS_PROBE_MODULES"] = "source,lexer"
        expected = {source, lexer, "mncs.std.text_utf8.v1", "mncs.std.utf8_primitives.v1",
                    "mncs.std.utf8_scalar.v1"}
        cases = [(source, "utf8_lead_continuations", [240], 3),
                 (lexer, "punctuation", [45, 62], 80),
                 (source, "utf8_lead_continuations", [245], 0),
                 (lexer, "punctuation", [61, 61], 84)]
    elif mode in ("missing", "missing-canonical"):
        if mode == "missing-canonical":
            env["MNCS_PROBE_BACKEND"] = "mncs-cranelift"
        env["MNCS_PROBE_MODULES"] = "source"
        env["MNCS_PROBE_EXECUTION_MODULES"] = source + ",mncs.compiler.absent.v1"
        env.pop("MNCS_PROBE_LIBRARY_MODULES")
        cases = [(source, "utf8_lead_continuations", [240], 3)]
    elif mode not in ("dual", "dual-cold", "dual-warm"):
        raise ValueError(mode)
    status = {"execution_status": True}
    requests = [status]
    for module, name, args, _ in cases:
        requests.append({"schema_version": "0.1", "target": {"module": module, "function": name},
                         "arguments": [integer(n) for n in args], "type_arguments": [],
                         "step_budget": 100000})
    requests.append(status)
    result = subprocess.run(
        [Path(probe).resolve(strict=True)], cwd=ROOT, env=env, stderr=subprocess.PIPE,
        input="".join(json.dumps(row) + "\n" for row in requests),
        stdout=subprocess.PIPE, text=True, timeout=1800,
    )
    if mode in ("missing", "missing-canonical"):
        error = json.loads(result.stderr.splitlines()[-1])
        assert result.returncode == 2 and not result.stdout, result
        assert error == {"schema_version": "mncs.compiler.probe-admission/1",
                         "status": "error", "backend": "cranelift",
                         "module": "mncs.compiler.absent.v1", "reason": "module_not_loaded"}, error
        print(json.dumps(error, sort_keys=True))
        return
    if result.returncode or "panicked at" in result.stderr:
        raise RuntimeError((result.returncode, result.stderr[-2000:]))
    if mode in ("dual-cold", "dual-warm"):
        counts = re.findall(r"backend_artifact_cache_hits=(\d+) frontend_program_cache_hits=(\d+) "
                            r"cache_misses=(\d+)", result.stderr)
        expected_counts = ("0", "0", "2") if mode == "dual-cold" else ("2", "0", "0")
        if counts != [expected_counts]:
            raise ValueError((mode, counts, result.stderr[-1000:]))
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    first = replies[0]
    assert len(replies) == len(requests) and replies[-1] == first, replies
    assert first["backend"] == "cranelift" and first["modules"] == first["retained_sessions"] == len(expected)
    assert first["retained_by_module"] == dict.fromkeys(expected, True), first
    artifacts = {}
    for (module, name, _, value), reply in zip(cases, replies[1:-1], strict=True):
        assert reply["status"] == "returned" and reply["returned"] == [integer(value)], reply
        assert reply["target"] == {"module": module, "function": name}, reply
        assert reply["artifact_identity"] == artifacts.setdefault(module, reply["artifact_identity"])
    assert len(set(artifacts.values())) == 2
    print(json.dumps({"status": first, "artifacts": artifacts, "calls": len(cases)}, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    main(*sys.argv[1:])
