"""Check native literal emission and execution with the VM's original workload."""

import argparse
import json
from pathlib import Path
import struct
import subprocess
import tempfile

import gen9
from gen9_discovery import selected_snapshot, materialize


def verify(compiler, vm, projects):
    results = {}
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        args = scratch / "args"
        args.write_text("[]")

        def execute(name, sources, fn, test=None):
            path = scratch / (name + ".json")
            info = gen9.build(
                sources,
                "mncs:0.2:function:" + fn,
                compiler,
                vm,
                path,
                test_declaration=test,
                gen10=True,
            )
            run = json.loads(
                subprocess.check_output(
                    [vm, "run", "--artifact", path, "--callable", fn, "--args", args], timeout=60
                )
            )
            returned = run["record"]["returned"]
            results[name] = dict(artifact=info["artifact_id"], returned=returned)
            return returned

        for literal in (
            "0.0",
            "0.5",
            "1.0",
            "1.5",
            "2.0",
            "2.5",
            "1.25e2",
            "1.25e-2",
            "9007199254740992.0",
        ):
            raw = f"mncs 0.19;\nmodule mncs.vm.pressure.float_lit;\nfn repro() -> (result: f64) {{ return {literal}; }}\n".encode()
            result = execute(literal, [("00_probe.mncs", raw)], "mncs.vm.pressure.float_lit::repro")
            bits = int.from_bytes(struct.pack(">d", float(literal)), "big")
            if result != [{"FloatBits": bits}]:
                raise ValueError(f"wrong bits for {literal}: {result}")
        # Restore literals in a scratch copy. Keep the VM checkout untouched.
        vmroot = projects / "mncs-vm"
        suite = projects / "mncs-test/native/mncs/test"
        raw = (vmroot / "tests/native/scalar_tests.mncs").read_text()
        for old, new in [
            ("(n3 as f64) / (n2 as f64)", "1.5"),
            ("(n5 as f64) / (n2 as f64)", "2.5"),
            ("(n4 as f64)", "4.0"),
            ("(n1 as f64)", "1.0"),
        ]:
            if old not in raw:
                raise ValueError("VM fixture changed: " + old)
            raw = raw.replace(old, new)
        path = scratch / "scalar_tests.mncs"
        path.write_text(raw)
        fn = "mncs.vm.tests.scalar::float_and_byte_seq_compare"
        paths = [
            suite / "assertions.mncs",
            suite / "suite.mncs",
            vmroot / "src/vm/types.mncs",
            vmroot / "src/vm/scalar.mncs",
            path,
        ]
        _, sources, selected, test = selected_snapshot(
            paths, materialize(vm, projects / "mncs-stdlib/library/std"), "mncs:0.2:function:" + fn
        )
        if not selected or not test:
            raise ValueError("VM scalar test not selected")
        answer = execute("scalar", sources, fn, test)
        if len(answer) != 1:
            raise ValueError("expected one TestResult")
        fields = dict(answer[0]["Record"]["fields"])
        if fields["verdict"]["Finite"][
            "variant_id"
        ] != "mncs:0.2:finite-variant:mncs.test.assertions::Verdict::PASS" or any(
            fields[k]["Integer"]["value"] != v
            for k, v in {
                "assertions": 1,
                "failures": 0,
                "verdict_code": 0,
                "failure_code": 0,
                "assertion_code": 20103,
            }.items()
        ):
            raise ValueError("VM scalar test did not pass")
        results["scalar"]["snapshot"] = [(label, gen9.digest(raw)) for label, raw in sources]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler", "vm", "projects"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
