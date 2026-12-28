"""Differential x86-64 object evidence for Gen-10 LLVM selection sequences."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bootstrap/gen10"))
from check_llvm_selections import digest, inspect, require


def compile_object(ir, path):
    subprocess.run(["clang", "-O0", "-c", "-x", "ir", "-", "-o", path],
                   input=ir, check=True, timeout=90)
    asm = subprocess.check_output(["objdump", "-d", "--no-show-raw-insn", path],
                                  text=True, timeout=90)
    require("file format elf64-x86-64" in asm, "expected x86-64 ELF")
    return path.read_bytes(), asm.splitlines()


def check(directory):
    ssa, backend = [json.loads((directory / (name + ".json")).read_bytes())
                    for name in ("ssa", "backend")]
    report = inspect(ssa, backend)
    ir = bytes.fromhex(backend["bytes_hex"]).decode()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "selection.o"
        original, lines = compile_object(ir.encode(), path)
        require(compile_object(ir.encode(), path) == (original, lines), "unstable object")
        seen = set()
        for site in report["sites"]:
            symbol = site["symbol"]
            _, yes, no, _ = site["slots"]
            width = site["width"]
            body, = re.finditer(r"^define void @" + re.escape(symbol) + r"\(.*?^\}", ir, re.M | re.S)
            match, = re.finditer(
                rf"select i1 %selb\d+, (i{width} %selt\d+_v{yes}), (i{width} %self\d+_v{no})",
                body.group())
            swapped = (ir[:body.start()+match.start(1)] + match[2] + ", " + match[1]
                       + ir[body.start()+match.end(2):])
            other, altered = compile_object(swapped.encode(), path)
            require(len(original) == len(other) and len(lines) == len(altered), "layout shift")
            offset, = [i for i, (a, b) in enumerate(zip(original, other)) if a != b]
            require((original[offset], other[offset]) == (0x44, 0x45), "unexpected opcode")
            index, = [i for i, (a, b) in enumerate(zip(lines, altered)) if a != b]
            owner = next(s for s in reversed(lines[:index]) if s.endswith(">:"))
            require(owner.endswith(f"<{symbol}>:") and index not in seen, "ambiguous site")
            seen.add(index)
            before, after = lines[index], altered[index]
            require(re.search(r"\bcmove\s", before) and
                    before.replace("cmove", "cmovne").split() == after.split(), "wrong condition")
            instructions = [s.split(":", 1)[1].strip() for s in lines[index-3:index+2]]
            reg = "%rax" if width == 64 else "%eax"
            slot = r"0x[0-9a-f]+\(%rsp\)"
            patterns = [rf"mov\s+{slot},%ecx", rf"mov\s+{slot},{reg}",
                        r"cmp\s+\$0x0,%ecx", rf"cmove\s+{slot},{reg}", rf"mov\s+{reg},{slot}"]
            require(all(re.fullmatch(p, s) for p, s in zip(patterns, instructions, strict=True)),
                    "unexpected selection sequence")
            site.update(address=before.split(":")[0].strip(), fileOffset=offset,
                        instructions=instructions, swappedSha256=digest(other))
    report.update(machineCode="PASS", scope="identified ELF selection sequences only",
                  objectSha256=digest(original), optimization="-O0",
                  clang=subprocess.check_output(["clang", "--version"], text=True).splitlines()[:2],
                  objdump=subprocess.check_output(["objdump", "--version"], text=True).splitlines()[0])
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    check(Path(sys.argv[1]))
