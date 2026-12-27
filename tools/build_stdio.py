"""Build one resident Content-Length service from trusted MNCS sources."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import gen9
import mncs_c11_backend as c11

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "tools/stdio_runtime"
FRAMER = ROOT / "tests/fixtures/compiler/stream_frames.mncs"


def view(n):
    return {"sequence": {"bound": {"up_to": {"I": n}}, "element": "byte"}}


def embed(work, name, files, target, vm):
    sources = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(files)]
    artifact = work / (name + ".json")
    info = gen9.build(sources, target, gen9.GEN10_SEED, vm, artifact)
    emitter = c11.C11Emitter(c11.decode_dag_ssa_module(json.loads(artifact.read_bytes())))
    entry = emitter.fn_by_id[target]
    if name == "handler":
        if ([x["ty"] for x in entry["inputs"]] != [view(1024), view(64)]
                or [x["ty"] for x in entry["outputs"]] != [view(1024)]):
            raise ValueError("expected (frame[1024], workspace[64]) -> response[1024] byte views")
    (work / (name + ".c")).write_text(emitter.emit_embedded_entry(target))
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", required=True, type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        feed = embed(work, "feed", [FRAMER],
                     "mncs:0.2:function:mncs.compiler.stream_frames.v1::feed", args.vm)
        handler = embed(work, "handler", args.sources, args.target, args.vm)
        product = work / "resident"
        subprocess.run(["cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-O2", "-Wall",
                        "-Wextra", "-Werror", "-Wno-unused-function", "-I", work,
                        RUNTIME / "serve.c", RUNTIME / "handle.c", "-lm", "-o", product], check=True)
        with args.output.open("xb") as stream:
            stream.write(product.read_bytes())
        args.output.chmod(0o700)
        print(json.dumps(dict(feed=feed, handler=handler, sha256=gen9.digest(product.read_bytes()))))


if __name__ == "__main__":
    main()
