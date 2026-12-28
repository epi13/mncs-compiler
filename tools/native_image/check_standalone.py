"""Execute the standalone constructor and independently check each resulting ELF."""
import argparse
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile

from check import EXPECTED, IMAGES, ROOT, fixture, qualify

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("constructor", type=Path)
args = parser.parse_args()
constructor = args.constructor.resolve(strict=True)


def invoke(source, target, pin, output, expected, *providers):
    result = subprocess.run([constructor, source, target, pin, output, *providers], env={"PATH": ""},
                            cwd=output.parent, capture_output=True, timeout=90)
    if result.returncode != expected or result.stdout:
        raise ValueError((source, target, result.returncode, result.stderr[:512]))
    if expected and output.exists():
        raise ValueError("refusal published output")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for name, pin in IMAGES.items():
        stem = fixture(name)
        source = ROOT / "tests/fixtures" / (stem + ".mncs")
        target = f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}"
        output = root / (name + ".elf")
        invoke(source, target, pin, output, 0)
        if output.stat().st_mode & 0o777 != 0o500:
            raise ValueError("unexpected ELF permissions")
        qualify(name, output.read_bytes(), root)
        result = subprocess.run([constructor, source, target, pin, output], env={"PATH": ""},
                                cwd=root, capture_output=True, timeout=5)
        if result.returncode != 2 or hashlib.sha256(output.read_bytes()).hexdigest() != EXPECTED[name]:
            raise ValueError("existing output was not preserved")
    failed = root / "failed"
    invoke(source, target, "0"*64, failed, 4)
    invoke(source, target, "G"*64, failed, 3)
    invoke(source, target + "_missing", pin, failed, 4)
    for data, status in ((b"", 2), (bytes(1048577), 2), (b"bad source", 4)):
        invalid = root / "invalid.mncs"
        invalid.write_bytes(data)
        invoke(invalid, target, pin, failed, status)
    project = ROOT / "tests/fixtures/native_project.mncs"
    provider = project.with_name("native_provider.mncs")
    relay = project.with_name("native_relay.mncs")
    entry = "mncs:0.2:function:mncs.compiler.live.native_project::combine"
    digest = IMAGES["combine"]
    invoke(project, entry, digest, failed, 4)
    invoke(project, entry, digest, failed, 2, *([provider] * 64))
    alias = root / "alias.mncs"
    alias.symlink_to(provider)
    invoke(project, entry, digest, failed, 2, alias, relay)
    invoke(project, entry, digest, failed, 2, root, relay)
    padded = root / "padded.mncs"
    unit = provider.read_bytes()
    for size in (1024, 1025, 4097, 65536):
        lines, tail = divmod(size - len(unit), 64)
        padding = (b"//" + b"a" * 61 + b"\n") * lines + b" " * tail
        padded.write_bytes(unit.replace(b"fn derive", padding + b"fn derive"))
        elf = root / f"project-{size}"
        invoke(project, entry, digest, elf, 0, padded, relay)
        if hashlib.sha256(elf.read_bytes()).hexdigest() != EXPECTED["combine"]:
            raise ValueError(("paged provider", size))
    # Exercise the global lexer beyond both historic trivia limits.
    large = root / "large.mncs"
    line = b"//" + b"x"*61 + b"\n"
    lines, tail = divmod(1048576 - len(unit), len(line))
    cases = [
        line * lines + b" " * tail,
        b"/**/" * 2050,
        b"//" + b"x"*8192 + b"fn broken(\n",
        b"//" + b"x"*8191 + "☀".encode() + b"x"*8193 + b"\n",
    ]
    for index, trivia in enumerate(cases):
        large.write_bytes(unit.replace(b"fn derive", trivia + b"fn derive"))
        elf = root / f"trivia-{index}"
        invoke(project, entry, digest, elf, 0, large, relay)
        if hashlib.sha256(elf.read_bytes()).hexdigest() != EXPECTED["combine"]:
            raise ValueError(("comment changed executable", index))
    for invalid in (b"//" + b"x"*8192 + b"\xff\n", line*2049 + b"fn broken(\n"):
        large.write_bytes(unit.replace(b"fn derive", invalid + b"fn derive"))
        invoke(project, entry, digest, failed, 4, large, relay)
    print("1 MiB module, dense trivia, long comments and lexical refusals PASS")
    # Only the middle module imports the leaf in this closure.
    indirect = root / "indirect.mncs"
    body = project.read_bytes()
    indirect.write_bytes(body[:body.index(b"use ")] + b"// padding\n" * 128
                         + body[body.index(b"use mncs.compiler.live.native_relay"):body.index(b"fn combine")]
                         + body[body.index(b"fn nested"):])
    nested = entry.replace("::combine", "::nested")
    invoke(indirect, nested, IMAGES["nested"], failed, 4, relay)
    output = root / "transitive"
    invoke(indirect, nested, IMAGES["nested"], output, 0, padded, relay)
    indirect_runs = root / "indirect-runs"
    indirect_runs.mkdir()
    qualify("nested", output.read_bytes(), indirect_runs)
    extras = []
    for i in range(61):
        extra = root / f"extra{i}.mncs"
        extra.write_text(f"mncs 0.19;\nmodule mncs.compiler.live.extra{i};\n"
                         "fn noop() -> (result: u64) { return 0; }\n")
        extras.append(extra)
    limit = root / "limit"
    invoke(project, nested, IMAGES["nested"], limit, 0, *extras, provider, relay)
    if limit.read_bytes() != output.read_bytes():
        raise ValueError("unused modules changed the executable")
    full = root / "full.mncs"
    full.write_bytes(bytes(1048576))
    invoke(project, entry, digest, failed, 2, full, full, full, full)
    changed = root / "changed.mncs"
    changed.write_bytes(unit.replace(b"+% a", b"-% a"))
    invoke(project, entry, digest, failed, 4, changed, relay)
    new_pin = "5d92c9363d5e879f2012fdbd42b7ac5947fcac03ae87bfec1728c9fcc58d7903"
    elf = root / "changed"
    invoke(project, entry, new_pin, elf, 0, changed, relay)
    for a, b in ((0, 0), (2, 5), (2**64-1, 19), (7, 2**63)):
        expected = (b * (a*b-a) - b + a) % 2**64
        data = subprocess.check_output([elf], input=struct.pack("<QQ", a, b), timeout=3)
        if data != struct.pack("<Q", expected):
            raise ValueError(("changed provider", a, b))
    print("paged provider, changed dependency and stale pin PASS")
    if list(root.glob("*.tmp.*")):
        raise ValueError("temporary output leaked")
    print("exclusive publication and malformed inputs PASS")
