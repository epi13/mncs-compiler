"""Check compact transport against the actual result file and resolved inputs."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main(exe, test, stdlib):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "suite.mncs"
        source.write_bytes(b"""mncs 0.18;
module tests.compact_receipt;
use mncs.test.assertions;
use mncs.test.suite;
use checks.support as support;
test first_case() -> (result: TestResult) {
    return from_assertion(equals_i64(7, support.value(), 101));
}
test second_case() -> (result: TestResult) {
    return from_assertion(equals_i64(1, 1, 102));
}
""")
        dep = root / "support.mncs"
        dep.write_bytes(b"mncs 0.18;\nmodule checks.support;\nfn value() -> (r: i64) { return 7; }")
        output = root / "result.json"
        cache = root / "elaboration"
        env = os.environ.copy()
        env.pop("MNCS_STDLIB_BUNDLE", None)
        env["MNCS_LIBRARY_PATH"] = os.pathsep.join(map(str, [test, stdlib]))

        def run(*args, code=0):
            output.unlink(missing_ok=True)
            result = subprocess.run(
                [exe, "test", source, "--format", "receipt", "--result", output,
                 "--elaboration-cache-dir", cache, *args],
                capture_output=True, timeout=180, env=env,
            )
            assert result.returncode == code, (result.stderr, result.stdout)
            assert len(result.stdout) <= 1024
            receipt = json.loads(result.stdout)
            data = output.read_bytes()
            full = json.loads(data)
            assert receipt["schema_version"] == "mncs.native-test-receipt/1"
            assert receipt["evidence_id"] == "sha256:" + hashlib.sha256(data).hexdigest()
            assert receipt["verdict"] == full["verdict"]
            assert receipt["selected_test_count"] == full["selection"]["selected_test_count"]
            closure = receipt["resolution_closure"]
            if code in (0, 1):
                assert closure["complete"] is True
                assert receipt["inventory_identity"] == full["execution"]["inventory_identity"]
                exact = full["execution"]["resolution_closure"]
                assert {k: v for k, v in exact.items() if k != "modules"} == closure
                assert any(row["module"] == "checks.support" and row["artifact_identity"]
                           == "sha256:" + hashlib.sha256(dep.read_bytes()).hexdigest()
                           for row in exact["modules"])
            else:
                assert not closure["complete"] and not receipt["selected_test_count"]
            return closure

        inventory = json.loads(subprocess.check_output([exe, "test-inventory", source], env=env))
        first = run()
        assert first["closure_digest"] == inventory["inventory"]["resolution_closure"]["closure_digest"]
        assert run() == first
        assert run("--no-elaboration-cache") == first
        for other in [run("--filter", "first_case"), run("--step-budget", "12000000")]:
            assert other["closure_digest"] == first["closure_digest"]
            assert other["compile_configuration"] != first["compile_configuration"]
        run("--filter", "missing", code=2)
        dep.write_bytes(dep.read_bytes().replace(b"7;", b"8;"))
        assert run(code=1)["closure_digest"] != first["closure_digest"]
        dep.unlink()
        run(code=4)
        print("Native receipt checks passed")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    main(*(Path(arg).resolve(strict=True) for arg in sys.argv[1:]))
