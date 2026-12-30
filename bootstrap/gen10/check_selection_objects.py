"""Recheck saved selection evidence without the source tree or compiler."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys


def require(value, message):
    if not value:
        raise ValueError(message)


def check(path, report):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == report["objectSha256"], "object digest mismatch")
    info, = json.loads(subprocess.check_output(
        ["llvm-readobj", "--sections", "--elf-output-style=JSON", path], timeout=60))
    require(info["FileSummary"]["Format"] == "elf64-x86-64", "unexpected format")
    text, = (s["Section"] for s in info["Sections"] if s["Section"]["Name"]["Name"] == ".text")
    lines = subprocess.check_output(
        ["llvm-objdump", "-d", "--section=.text", "--no-show-raw-insn", path],
        text=True, timeout=60).splitlines()
    symbol = None
    moves = {}
    for line in lines:
        label = re.fullmatch(r"[0-9a-f]+ <([^>]+)>:", line)
        if label:
            symbol = label[1]
        move = re.fullmatch(r"\s*([0-9a-f]+):\s+(cmov(e|ne)(l|q)\s+.+)", line)
        if move:
            moves[int(move[1], 16)] = (symbol, move)
    for site in report["sites"]:
        address = site["offset"]
        symbol, move = moves.pop(address)
        require(symbol == site["symbol"] and move[2].split() == site["instruction"].split(),
                "wrong instruction or symbol")
        require(site["width"] == {"l": 32, "q": 64}[move[4]], "wrong width")
        relative = address - text["Address"]
        require(0 <= relative < text["Size"], "address outside text")
        start = text["Offset"] + relative
        # A 64-bit operand or extended register can require a REX prefix.
        opcode = start + int(0x40 <= raw[start] <= 0x4f)
        expected = "0f44" if move[3] == "e" else "0f45"
        require(opcode + 1 == site["opcodeFileOffset"]
                and raw[opcode:opcode + 2].hex() == site["opcode"] == expected,
                "opcode does not match instruction address")


def main(report, directory):
    modules = json.loads(Path(report).read_bytes())["modules"]
    counts = dict(method=4, version=1, uri=3, query=14, router=15,
                  transport=4, limits=2, message=16, lifecycle=3)
    require({name: len(r["sites"]) for name, r in modules.items()} == counts,
            "incomplete selection inventory")
    for name, entry in modules.items():
        require(entry["objectFile"] == name + ".o", "unexpected object name")
        check(Path(directory) / entry["objectFile"], entry)
    print(f"Verified {sum(counts.values())} conditional moves in {len(counts)} objects")


if __name__ == "__main__":
    main(*sys.argv[1:])
