"""CP-0024 single-session Project differential regression."""
import hashlib
import json
import os

import test_project as t
from probe_paths import PROJECT_MODULES


def run(backend):
    os.environ["MNCS_PROBE_BACKEND"] = backend
    os.environ["MNCS_PROBE_EXECUTION_MODULES"] = t.PROJECT_MODULE
    os.environ.pop("MNCS_PROBE_BACKEND_ROOTS", None)
    os.environ["MNCS_PROBE_MODULES"] = PROJECT_MODULES
    os.environ["MNCS_PROBE_GENERIC_SEEDS"] = json.dumps([{
        "module": t.PROJECT_MODULE,
        "function": "compile_project",
        "type_arguments": [{"kind": "nat", "value": 1024}] * 2,
    }])
    probe = t.Probe()
    try:
        status = probe.send({"execution_status": True})
        print(status, flush=True)
        if backend == "cranelift":
            assert status["backend"] == backend and status["modules"] == status["retained_sessions"] == 1
            assert status["retained_by_module"] == {t.PROJECT_MODULE: True}
        else:
            assert status["backend"] is None and status["retained_sessions"] == 0
        identities = t.identity_map(probe)
        caller = "mncs 0.18; module demo.root; use demo.dep as dep; fn main() -> (r: u64) { return dep.answer(42); }"
        results = []
        for name, texts, valid in [
            ("single", [t._DEPENDENCY_SRC], True),
            ("import", [t._DEPENDENCY_SRC, caller], True),
            ("missing", [caller], False),
        ]:
            sources = [(f"{i}.mncs", None, text.encode()) for i, text in enumerate(texts)]
            request = t.request_value(identities, sources)
            reply = probe.send(request)
            assert reply["status"] == "returned", str(reply)[:500]
            value = t.decode(reply["returned"][0])
            assert value["valid"] is valid, str(t.flist(value["diagnostics"]))[:500]
            if valid:
                assert len(t.flist(value["modules"])) == len(texts)
            else:
                assert t.flist(value["diagnostics"])
            encoded = json.dumps(reply["returned"], sort_keys=True, separators=(",", ":")).encode()
            print(backend, name, hashlib.sha256(encoded).hexdigest(), flush=True)
            results.append(encoded)
        assert probe.send({"execution_status": True}) == status
        return results
    finally:
        probe.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable Python assertions to verify backend retention")
    actual = run("cranelift")
    expected = run("reference_interpreter")
    if actual != expected:
        raise SystemExit("Project returned values differ")
