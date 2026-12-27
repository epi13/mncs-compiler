"""Offline build of a transactional Gen-10 socket actor."""

import argparse, json, subprocess, tempfile, hashlib
from pathlib import Path
import gen9
import mncs_c11_backend as c11

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--vm", required=True, type=Path)
parser.add_argument("--compiler", type=Path, default=root / ".build/gen10/stage3.elf")
parser.add_argument("--policy", required=True)
parser.add_argument("--reducer", required=True)
parser.add_argument("--schema", required=True, type=Path)
parser.add_argument("--output", required=True, type=Path)
parser.add_argument("sources", nargs="+", type=Path)
args = parser.parse_args()
runtime = Path(__file__).resolve().parent / "socket_runtime"
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    for name, target, count in [
        ("policy", args.policy, 5),
        ("reducer", args.reducer, 6),
    ]:
        files = [
            (f"{i:02d}_{p.name}", p.read_bytes())
            for i, p in enumerate(
                args.sources[:-1] if name == "policy" else args.sources
            )
        ]
        artifact = d / (name + ".json")
        print(
            gen9.build(
                files, target, args.compiler.resolve(), args.vm.resolve(), artifact
            )
        )
        m = c11.decode_dag_ssa_module(json.loads(artifact.read_bytes()))
        emitter = c11.C11Emitter(m)
        entry = emitter.fn_by_id[target]
        scalar = {"integer": {"bits": {"I": 64}, "signed": False}}
        if [i["ty"] for i in entry["inputs"]] != [scalar] * count or [
            i["ty"] for i in entry["outputs"]
        ] != [scalar]:
            raise ValueError("invalid actor ABI")
        code = emitter.emit_embedded_entry(target, require_arena_free=True)
        if name == "reducer":
            code += "\nuint64_t reduce6(uint64_t a,uint64_t b,uint64_t c,uint64_t d,uint64_t e,uint64_t f){return mncs_entry(a,b,c,d,e,f);}\n"
        (d / (name + ".c")).write_text(code)
    (d / "schema.h").write_text(
        "static const char schema[]="
        + json.dumps(args.schema.read_text(), ensure_ascii=False)
        + ";\n"
    )
    subprocess.run(
        [
            "cc",
            "-std=c11",
            "-D_GNU_SOURCE",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-unused-function",
            "-I",
            str(d),
            str(runtime / "reactor.c"),
            str(d / "reducer.c"),
            "-o",
            str(d / "actor"),
            "-pthread",
            "-lssl",
            "-lcrypto",
            "-l:libjson-c.so.5",
            "-l:libglib-2.0.so.0",
            "-I/usr/include/glib-2.0",
            "-I/usr/lib64/glib-2.0/include",
            "-l:libsqlite3.so.0",
            "-lm",
        ],
        check=True,
    )
    image = (d / "actor").read_bytes()
    with args.output.open("xb") as out:
        out.write(image)
    args.output.chmod(0o700)
    print(hashlib.sha256(image).hexdigest())
