"""Qualify test-inventory resolver coverage without a source scanner."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def main(executable):
    env = os.environ.copy()
    env.pop("MNCS_STDLIB_BUNDLE", None)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        library = root / "lib"
        (library / "suite").mkdir(parents=True)
        env["MNCS_LIBRARY_PATH"] = str(library)
        source = root / "one" / "tests.mncs"
        source.parent.mkdir()
        source.write_bytes(
            b"mncs 0.18;\nmodule tests.native_inventory_build; use suite.middle as mid; "
            b"test first_case() -> (result: u64) { return mid.value(); }"
        )
        middle = library / "suite/middle.mncs"
        leaf = library / "suite/leaf.mncs"
        middle.write_bytes(
            b"mncs 0.18;\nmodule suite.middle.v1;\nuse suite.leaf as dep; "
            b"fn value() -> (r: u64) { return dep.answer(); }"
        )
        leaf.write_bytes(b"mncs 0.18;\nmodule suite.leaf.v1;\nfn answer() -> (r: u64) { return 7; }")
        unused = library / "suite/unused.mncs"
        unused.write_bytes(b"mncs 0.18;\nmodule suite.unused;")

        def inventory(path, valid=True):
            result = subprocess.run([executable, "test-inventory", str(path)], env=env,
                                    capture_output=True, timeout=90)
            report = json.loads(result.stdout)
            assert result.returncode == (0 if valid else 1) and report["valid"] is valid, report
            if not valid:
                assert report["diagnostics"] and report["inventory"] is None
                return
            data = report["inventory"]
            assert [test["name"] for test in data["tests"]] == ["first_case"]
            closure = data["resolution_closure"]
            assert closure["schema_version"] == "mncs.compiler.resolution-closure/1"
            assert closure["complete"] is True
            rows = [{"artifact_identity": digest(file.read_bytes()), "module": name, "source_path": key}
                    for name, key, file in [
                        ("suite.leaf.v1", "suite.leaf", leaf),
                        ("suite.middle.v1", "suite.middle", middle),
                        ("tests.native_inventory_build", "root", path),
                    ]]
            assert closure["modules"] == rows
            assert closure["closure_digest"] == digest(json.dumps(
                rows, sort_keys=True, separators=(",", ":")).encode())
            assert closure["compile_configuration"].startswith("sha256:")
            return closure

        baseline = inventory(source)
        moved = root / "two" / "moved.mncs"
        moved.parent.mkdir()
        moved.write_bytes(source.read_bytes())
        unused.write_bytes(unused.read_bytes() + b"\n")
        assert inventory(moved) == baseline
        leaf.write_bytes(leaf.read_bytes() + b"\r\n")
        edited = inventory(moved)
        assert edited["closure_digest"] != baseline["closure_digest"]
        assert edited["compile_configuration"] == baseline["compile_configuration"]
        other = root / "other"
        (other / "suite").mkdir(parents=True)
        (other / "suite/leaf.mncs").write_bytes(leaf.read_bytes().replace(b"7;", b"9;"))
        env["MNCS_LIBRARY_PATH"] += os.pathsep + str(other)
        inventory(source, False)
        env["MNCS_LIBRARY_PATH"] = str(library)
        leaf.unlink()
        inventory(source, False)
        print(json.dumps(baseline, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    main(Path(sys.argv[1]).resolve(strict=True))
