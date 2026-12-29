"""Compare the two compiler wires, including transitive nominal lookup and memory."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import bootstrap_gen10
import build_full_image
import gen9


def example(count, case):
    # Keep the caller last, with its directly imported provider at index 62
    # in the full project. Header is declared by a transitive dependency.
    modules = [f"module pad.p{i}; fn dummy() -> (r: u64) {{ return 1; }}"
               for i in range(count - 3)]
    cycle = "use proof.mid as m;" if case == "cycle" else ""
    header = "Absent" if case == "missing" else "Header"
    modules.extend([
        "module proof.leaf; " + cycle + " record Header { code: u64 } "
        "fn mk() -> (r: Header) { return Header { code: 7 }; }",
        "module proof.mid; use proof.leaf as a; record Unit { header: a.Header } "
        "fn mk_u() -> (r: Unit) { return Unit { header: a.mk() }; }",
        "module proof.top; use proof.mid as b; fn run() -> (r: u64) { "
        "let u: b.Unit = b.mk_u(); let h: b." + header + " = u.header; return h.code; }",
    ])
    return [(f"{i:02}_module.mncs", ("mncs 0.19; " + module).encode())
            for i, module in enumerate(modules)]


def compare(root, compilers, sources, target, *, case=None):
    payload, closure = gen9.project_snapshot(sources, target)
    request = root / "request"
    request.write_bytes(payload)
    result = dict(input_sha256=gen9.digest(payload))
    for role, compiler in compilers.items():
        reply = root / role
        reply.unlink(missing_ok=True)
        usage = root / "usage"
        subprocess.run(["/usr/bin/time", "-f", "%M", "-o", usage, compiler, request, reply],
                       check=True, timeout=300)
        wire = reply.read_bytes()
        if case is None:
            result[role + "_peak_kib"] = int(usage.read_text())
        if role == "parent":
            result["output_sha256"] = gen9.digest(wire)
        elif gen9.digest(wire) != result["output_sha256"]:
            raise ValueError("compiler output drift for " + target)
    value = json.loads(wire, object_hook=gen9.decode)["value"]
    if value["ok"] != (case in (None, "ok")) or (value["ok"] and not value["instruction_count"]):
        raise ValueError("unexpected compilation status for " + target)
    result.update(instructions=value["instruction_count"], error=value["error_code"])
    if case is None:
        result.update(target=target, closure=closure)
    return result


def check(parent, child, std, vm_repo):
    _, _, _, sources, expected = bootstrap_gen10.inputs()
    if gen9.digest(parent.read_bytes()) != gen9.SUBNORMAL_SHA256:
        raise ValueError("expected subnormal parent")
    if gen9.digest(child.read_bytes()) != gen9.PROVIDER_STACK_SHA256:
        raise ValueError("expected provider stack child")
    compilers = dict(parent=parent.resolve(), child=child.resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = {f"{n}-{case}": compare(root, compilers, example(n, case),
                                       "mncs:0.2:function:proof.top::run", case=case)
                 for n in (3, 64) for case in ("ok", "missing", "cycle")}
        compiler = compare(root, compilers, sources, expected["target"])
        project = compare(root, compilers, build_full_image.project_closure(std, vm_repo),
                          build_full_image.PROJECT_TARGET + "_proven")
    return dict(schema="mncs.compiler.provider-stack-memory/1",
                measurement="GNU time %M, one run per compiler per input, Linux x86-64",
                parent=gen9.SUBNORMAL_SHA256, child=gen9.PROVIDER_STACK_SHA256,
                cases=cases, compiler=compiler, project=project)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "child", "std", "vm-repo"):
        parser.add_argument("--" + name, type=Path, required=True)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2))
