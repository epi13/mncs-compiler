"""Bind Web and Commons scalar selection requests to LLVM IR and x86-64 ELF instructions."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

from check_llvm_selections import digest, inspect, require


def assemble(ir, path):
    subprocess.run(["clang", "-target", "x86_64-unknown-linux-gnu", "-O0",
                    "-Wno-override-module", "-x", "ir", "-c", "-", "-o", path],
                   input=ir, check=True, timeout=60)
    listing = subprocess.check_output(
        ["llvm-objdump", "-d", "--no-show-raw-insn", path], text=True, timeout=60)
    require("file format elf64-x86-64" in listing, "unexpected target")
    return listing.splitlines()


def locate(before, after, site):
    # Reject even one additional changed instruction or shifted address.
    require(len(before) == len(after), "instruction count changed")
    symbol = None
    result = []
    for left, right in zip(before, after):
        label = re.fullmatch(r"[0-9a-f]+ <([^>]+)>:", left)
        if label:
            symbol = label[1]
        if left == right:
            continue
        require(symbol == site["symbol"], "changed unrelated symbol")
        match = re.fullmatch(r"\s*([0-9a-f]+):\s+cmov(e|ne)(l|q)\s+(.+)", left)
        require(match and match[3] == {32: "l", 64: "q"}[site["width"]],
                "expected conditional move: " + left)
        opposite = "ne" if match[2] == "e" else "e"
        require(right == left[:match.start(2)] + opposite + left[match.end(2):],
                "changed operands or address")
        result.append(dict(offset=int(match[1], 16), instruction=left.split(":", 1)[1].strip()))
    require(len(result) == 1, "expected one changed conditional move")
    return result[0]


def opcode_offset(original, inverted):
    require(len(original) == len(inverted), "object size changed")
    changes = [i for i, (a, b) in enumerate(zip(original, inverted)) if a != b]
    require(len(changes) == 1, "expected one changed object byte")
    pos = changes[0]
    require(pos > 0 and original[pos - 1] == 0x0F
            and {original[pos], inverted[pos]} == {0x44, 0x45}, "not CMOVE/CMOVNE")
    return pos


def controls():
    site = dict(symbol="demo", width=64)
    before = ["0000 <demo>:", "  0: cmoveq %rax, %rcx"]
    after = ["0000 <demo>:", "  0: cmovneq %rax, %rcx"]
    locate(before, after, site)
    for lines in (before, after + ["  4: retq"], [after[0], "  0: cmovneq %rax, %rdx"],
                  [after[0], "  0: jne 0x8"], ["0000 <other>:", after[1]]):
        try:
            locate(before, lines, site)
        except ValueError:
            continue
        raise ValueError("accepted changed disassembly")
    for data in ("0f44ff", "0f4500", "0f46ff", "0f45"):
        try:
            opcode_offset(bytes.fromhex("0f44ff"), bytes.fromhex(data))
        except ValueError:
            continue
        raise ValueError("accepted invalid opcode delta")


def verify(cli, source, count, directory):
    subprocess.run([cli, "compile", source, "--target", "mncs-llvm-ir", "--emit",
                    "ssa,backend", "--output-dir", directory, "--quiet"],
                   stdout=subprocess.DEVNULL, check=True, timeout=180)
    ssa, backend = [json.loads((directory / (name + ".json")).read_bytes())
                    for name in ("ssa", "backend")]
    report = inspect(ssa, backend)
    require(len(report["sites"]) == count, "selection inventory changed")
    raw = bytes.fromhex(backend["bytes_hex"])
    path = directory / "module.o"
    baseline = assemble(raw, path)
    original = path.read_bytes()
    report.update(objectSha256=digest(original), sourceSha256=digest(source.read_bytes()))
    requests = {o["subject"]: o for o in ssa["obligations"] if ":machine-intent:" in o["identity"]}
    require(len(requests) == count, "duplicate selection subject")
    offsets = set()
    for site in report["sites"]:
        symbol = re.escape(site["symbol"].encode())
        body, = re.finditer(rb"^define void @" + symbol + rb"\(.*?^\}", raw, re.M | re.S)
        predicate = re.escape(site["predicate"].encode())
        test, = re.finditer(rb"^  " + predicate + rb" = icmp (ne) i32 %selc\w+, 0$", body[0], re.M)
        pos = body.start() + test.start(1)
        inverted = raw[:pos] + b"eq" + raw[pos + 2:]
        change = locate(baseline, assemble(inverted, path), site)
        change["opcodeFileOffset"] = opcode_offset(original, path.read_bytes())
        require(change["offset"] not in offsets, "reused machine instruction")
        offsets.add(change["offset"])
        request = requests[site["subject"]]
        site.update(change, obligation=request["identity"], requirement=request["requirement"],
                    opcode=original[change["opcodeFileOffset"] - 1:change["opcodeFileOffset"] + 1].hex())
    # The last mutation overwrote the scratch object. Retain only the baseline.
    path.write_bytes(original)
    report.update(conditionalMoveReplay="PASS")
    return report


def main(cli, web, lifecycle, objects=None):
    controls()
    modules = {}
    with tempfile.TemporaryDirectory() as root:
        for name, count in dict(method=4, version=1, uri=3, query=14, router=15,
                                transport=4, limits=2, message=16).items():
            source = Path(web) / "src" / "web" / (name + ".mncs")
            modules[name] = verify(cli, source, count, Path(root) / name)
        modules["lifecycle"] = verify(cli, Path(lifecycle), 3, Path(root) / "lifecycle")
        if objects is not None:
            destination = Path(objects)
            destination.mkdir(parents=True, exist_ok=False)
            for name, report in modules.items():
                data = (Path(root) / name / "module.o").read_bytes()
                require(digest(data) == report["objectSha256"], "baseline changed")
                path = destination / (name + ".o")
                path.write_bytes(data)
                report["objectFile"] = path.name
    print(json.dumps(dict(modules=modules, optimization="-O0", target="x86_64-unknown-linux-gnu",
                          clang=subprocess.check_output(["clang", "--version"], text=True).splitlines()[0],
                          sourceObligations="UNKNOWN", constantTime="UNKNOWN"), indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
