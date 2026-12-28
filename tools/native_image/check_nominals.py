"""Cross the historic 1024 project-type boundary using the native files compiler."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile


def check(compiler, count, mismatch=False, reverse=False):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        files = []
        imports = ""
        bindings = ""
        for i in range(8):
            module = f"mncs.wide.part{i}.v1"
            imports += f"use {module} as p{i};\n"
            path = base / f"part{i}.mncs"
            files.append(path)
            body = "".join(f"record R{j} {{ value: u64 }}\n"
                           for j in range(count//8 + (i < count%8)))
            path.write_text(f"mncs 0.19;\nmodule {module};\n" + body)
            # Distinct nominal types have identical names and shapes in every module.
            owner = 0 if mismatch and i == 7 else i
            bindings += f"    let v{i}: p{i}.R0 = p{owner}.R0 {{ value: a }};\n"
        if reverse:
            files.reverse()
        root = base / "root.mncs"
        root.write_text("mncs 0.19;\nmodule mncs.wide.root;\n" + imports
                        + "fn run(a: u64, b: u64) -> (result: u64) {\n" + bindings
                        + "    return v0.value +% v7.value;\n}\n")
        output = base / "out"
        result = subprocess.run([compiler, "mncs:0.2:function:mncs.wide.root::run",
                                 output, *files, root], capture_output=True, timeout=60,
                                env={"PATH": ""})
        if mismatch:
            if result.returncode != 1 or output.exists() or result.stdout:
                raise ValueError(("foreign nominal accepted", count, result))
        else:
            if result.returncode:
                raise ValueError(("wide project refused", count, result.stderr[:256]))
            image = output.read_bytes()
            if (len(image) < 52 or image[:8] != b"MNCSVM01"
                    or hashlib.sha256(image[40:]).digest() != image[8:40]
                    or result.stdout.strip() != image[8:40].hex().encode()):
                raise ValueError(("bad image", count))
        print(count, "reverse" if reverse else "forward",
              "mismatch refused" if mismatch else result.stdout.decode().strip(), flush=True)


if __name__ == "__main__":
    compiler = Path(sys.argv[1]).resolve(strict=True)
    for size in (1024, 1025, 1040, 2048):
        for reverse in (False, True):
            check(compiler, size, reverse=reverse)
            check(compiler, size, mismatch=True, reverse=reverse)
