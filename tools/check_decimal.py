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
        vmroot = projects / "mncs-vm"
        suite = projects / "mncs-test/native/mncs/test"
        path = vmroot / "tests/native/scalar_tests.mncs"
        raw = path.read_bytes()
        if not all(f"types.float_value({v})".encode() in raw for v in ("1.5", "2.5")):
            raise ValueError("missing VM scalar literals")
        paths = [
            suite / "assertions.mncs",
            suite / "suite.mncs",
            vmroot / "src/vm/types.mncs",
            vmroot / "src/vm/scalar.mncs",
            path,
        ]
        scanner = materialize(vm, projects / "mncs-stdlib/library/std")
        for key, name, code in (
            ("unsigned", "unsigned_arithmetic_intents", 20101),
            ("signed", "signed_arithmetic_and_comparisons", 20102),
            ("scalar", "float_and_byte_seq_compare", 20103),
        ):
            fn = "mncs.vm.tests.scalar::" + name
            inventory, sources, selected, test = selected_snapshot(
                paths, scanner, "mncs:0.2:function:" + fn
            )
            if not selected or not test:
                raise ValueError("VM scalar test not selected")
            if inventory[-1]["source_sha256"] != gen9.digest(raw):
                raise ValueError("VM scalar fixture changed during discovery")
            answer = execute(key, sources, fn, test)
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
                    "assertion_code": code,
                }.items()
            ):
                raise ValueError("VM scalar test did not pass")
            results[key]["snapshot"] = [(label, gen9.digest(raw)) for label, raw in sources]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("compiler", "vm", "projects"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
