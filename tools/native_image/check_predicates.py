"""Construct and execute the production source module's UTF-8 classifiers."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check import ROOT


def valid(lead, tail):
    if not 128 <= tail < 192:
        return False
    return {224: tail >= 160, 237: tail < 160, 240: tail >= 144, 244: tail < 144}.get(lead, True)


def check(files, word, predicate, work):
    source = ROOT / "src/compiler/source.mncs"
    values = [*range(256), 256, (1 << 64) - 1]
    for name, pin, oracle in [
        ("utf8_lead_continuations", "c00b9b88d5d85f012451a5e4c55973136205477b9b9fce9f05ab6ed2380abe00",
         lambda x: 1 if 194 <= x <= 223 else 2 if 224 <= x <= 239 else 3 if 240 <= x <= 244 else 0),
        ("utf8_continuation", "fc146b42cebc89a77f5cc2a086ba168855d618dc5c717687bcc8f46898344cb4",
         lambda x: 128 <= x <= 191),
        ("utf8_first_continuation_valid", "3b1203d7542b33108012282484649fcbcfe385ef19122a43b9303ea536a23759",
         valid),
    ]:
        path = work / (name + ".bin")
        target = "mncs:0.2:function:mncs.compiler.source.v1::" + name
        subprocess.run([files, target, path, source], check=True, stdout=subprocess.PIPE, timeout=60)
        raw = path.read_bytes()
        if raw[8:40].hex() != pin or sha256(raw[40:]).hexdigest() != pin:
            raise ValueError((name, "image drift"))
        req = work / "request"
        req.write_bytes(struct.pack("<Q", len(raw)) + raw + struct.pack("<Q", 32) + raw[8:40])
        good, bad = (word, predicate) if name == "utf8_lead_continuations" else (predicate, word)
        if subprocess.check_output([bad, req], timeout=10):
            raise ValueError((name, "wrong result contract accepted"))
        code = subprocess.check_output([good, req], timeout=10)
        if not code:
            raise ValueError((name, "refused"))
        exe = work / name
        exe.write_bytes(code)
        exe.chmod(0o700)
        cases = [(x,) for x in values]
        if oracle is valid:
            cases = [(x, y) for x in (194, 224, 225, 237, 240, 243, 244) for y in values]
        for args in cases:
            data = struct.pack("<" + "Q" * len(args), *args)
            if subprocess.check_output([exe], input=data, timeout=3) != struct.pack("<Q", oracle(*args)):
                raise ValueError((name, args))
        print(name, len(cases), "cases", len(code), "ELF bytes", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(*(Path(arg).resolve() for arg in sys.argv[1:]), Path(tmp))
