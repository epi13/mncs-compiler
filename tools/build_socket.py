"""Link a Gen-10 MNCS frame policy to the Linux socket runtime, offline."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import sys

import gen9
import mncs_c11_backend as c11

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "tools" / "socket_runtime"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, default=ROOT / ".build/gen10/stage3.elf")
    parser.add_argument("--vm", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--handler", help="build a socket-activated responder using this MNCS byte handler")
    parser.add_argument("--handler-source", type=Path, action="append", default=[])
    parser.add_argument("--check", action="store_true", help="run isolated socket conformance tests")
    parser.add_argument("sources", nargs="+", type=Path, help="dependencies first, entry last")
    args = parser.parse_args()
    if bool(args.handler) != bool(args.handler_source):
        parser.error("--handler requires one or more --handler-source files")
    sources = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(args.sources)]
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        artifact = work / "policy.json"
        report = gen9.build(sources, args.target, args.compiler.resolve(), args.vm.resolve(), artifact)
        module = c11.decode_dag_ssa_module(json.loads(artifact.read_bytes()))
        emitter = c11.C11Emitter(module)
        entry = emitter.fn_by_id[args.target]
        scalar = {"integer": {"bits": {"I": 64}, "signed": False}}
        if ([item["ty"] for item in entry["inputs"]] != [scalar] * 5
                or [item["ty"] for item in entry["outputs"]] != [scalar]):
            raise ValueError("expected five u64 stream facts and one u64 command")
        code = emitter.emit_embedded_entry(args.target, require_arena_free=True)
        (work / "policy.c").write_text(code)
        flags = ["cc", "-D_GNU_SOURCE", "-std=c11", "-O2", "-Wall", "-Wextra",
                 "-Werror", "-Wno-unused-function", "-I", str(work)]
        def compile_one(name):
            subprocess.run([*flags, str(RUNTIME / (name + ".c")), "-o", name,
                            "-lssl", "-lcrypto", "-lm"], cwd=work, check=True)

        def compile_server(name, target, paths):
            artifact = work / (name + ".json")
            files = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(paths)]
            info = gen9.build(files, target, args.compiler.resolve(), args.vm.resolve(), artifact)
            backend = c11.C11Emitter(c11.decode_dag_ssa_module(json.loads(artifact.read_bytes())))
            fn = backend.fn_by_id[target]

            view = {"sequence": {"bound": {"up_to": {"I": 4096}}, "element": "byte"}}
            if ([item["ty"] for item in fn["inputs"]] != [view, view, scalar]
                    or len(fn["outputs"]) != 1 or "record" not in fn["outputs"][0]["ty"]):
                raise ValueError("expected (state, chunk, event) -> socket step record")
            (work / "handler.c").write_text(backend.emit_embedded_entry(target))
            subprocess.run([*flags, str(RUNTIME / "serve.c"), str(RUNTIME / "adapter.c"),
                            "-o", name, "-lssl", "-lcrypto", "-lm"], cwd=work, check=True)
            return info

        compile_one("request")
        if args.check:
            compile_one("transport_test")
            subprocess.run(["sh", str(RUNTIME / "check.sh")], cwd=work, check=True, timeout=30)
            compile_server("serve-test", "mncs:0.2:function:mncs.socket.test.v1::handle",
                           [RUNTIME / "handler.mncs"])
            subprocess.run([sys.executable, str(RUNTIME / "activation_test.py")],
                           cwd=work, check=True, timeout=30)
        if args.handler:
            report["handler"] = compile_server("serve", args.handler, args.handler_source)
        image = (work / ("serve" if args.handler else "request")).read_bytes()
        with args.output.open("xb") as output:
            output.write(image)
        args.output.chmod(0o700)
        report["executable_sha256"] = gen9.digest(image)
        print(json.dumps(report))


if __name__ == "__main__":
    main()
