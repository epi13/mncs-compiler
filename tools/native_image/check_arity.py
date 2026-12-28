"""Verify the standalone scalar ABI against the raw emitter and production compiler kernels."""
import argparse
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from check import ROOT, check_calls

MASK = 2**64 - 1
PINS = {
    "bucket": (3, "a5cadcb71882fdd70ad1c88b438ae89b631c25dbb65d79e1b3d2bcb67c941bce",
                  "a258d3f69aac3d2a9e8fbf03361356a4bb9eb1e8cc4305abee493747ca467903"),
    "combine3": (3, "4582f18de8f94863647a4c84bfc076a2fdf85444f0901281621f06f5add85852",
                  "f9144a61f3f4a65cfdddc0d704cc8befef33468f3cadb45f56a9fbac50728ba4"),
    "combine7": (7, "6d1bc778e664cd56ad1b6a52cceb86e52a7f4ab4d1c508b09944c7644c32a5d3",
                  "ff156593cd3f6df1f5fc373e48e6895f99e97d1b04ef6bd9e4276ebdd249c905"),
    "local": (2, "5293a7aa422df1dde1a9a44ebebd23cd35c6e98c17cfd353ec3690b272357ebb",
                  "5ce1d8a60e68d9350141fe88b73f17f2353646219f0811ac4010589790f0a840"),
    "loop_calls": (2, "4e60a32cb8503f5e0b0dcff74985c7defe01b7ac0b4750b79dfeeda09501953b",
                  "2014c7ea5a96f1ce9dd9aa2a83b658f891fbb9cae97e7ee67ead2ae966f3060e"),
    "page_count": (2, "38f1269e816c679ebedc8ce9ed316d75c0ec1589e597fb5bff88d69459a7c2ad",
                  "b9005946679b8e7c1ede4b97a46686619b69db15aef2b2975a7b48658e0c7c79"),
    "permute": (3, "dad6df22ee752a979103a976f39539d581714e06acc437aceda522a3170d8855",
                  "81ceafcbb4f84b9a86ad0ce050205f7ef61c7c363724bcbb57d9ae14f8880456"),
    "scale": (1, "a46f53d0d8da7a59d63fd35aa1deb83e98c03101fb31e12b1a8a19bf7cd24a5f",
                  "f1d92586373850b9e7b58fa48a68647067a6f216ed5ef8dc4cab24befb095a3d"),
    "seed": (0, "cf446b852f97bd32cbf283e3aaef32dcecd7735d99c87d5759fecf743a4dfe24",
                  "0a852fba5e98f176bf7c5e29fe153907a9fc088cb2b4777856e7213da4412033"),
    "wide16": (16, "b9b50ecc1c7fa8a7bf4199d8c2fa3f090402ffed1a56c3fa6aaef73f54a04124",
                  "e702ee3e5fbefdddd0bf5886ff9ab95bdd7f21d1db4995df70447f970dcf47aa"),
}


def combine3(x, y, z):
    return (x*37+y-z) & MASK


def combine7(a, b, c, d, e, f, g):
    return combine3(g, d, a) ^ combine3(b, e, c) ^ f


def permute(a, b, c):
    return combine7(b, a, c, b, c, a, a) + combine7(a, b, c, b, a, c, c)


def loop_calls(a, b):
    for i in range(5):
        a = combine3(a, b, i)
    return a


def bucket(a, b, c):
    value = a*31+b+c
    return None if value > MASK else value % 64


ORACLE = dict(seed=lambda: 37, scale=lambda x: x*37, combine3=combine3, combine7=combine7,
              loop_calls=loop_calls, permute=permute, wide16=lambda *xs: xs[-1], bucket=bucket,
              local=lambda a, b: max(a-b, 0), page_count=lambda a, b: (b+a-1)//a if a else 0)


def inputs(name, root, std):
    src = ROOT / "src/compiler"
    if name == "bucket":
        providers = [std / (k+".mncs") for k in ("utf8_primitives", "utf8_scalar", "text_utf8")]
        providers += [src / (k+".mncs") for k in ("source", "decl_lex", "lexer", "parser",
                      "decl", "decl_prove", "segment", "flow", "ssa")]
        return "project.v1::local_sig_bucket64", src / "project.mncs", providers
    if name in ("local", "page_count"):
        entry = "page_count_for" if name == "page_count" else "line_col_page_local_start"
        return "source.v1::" + entry, src / "source.mncs", []
    if name == "wide16":
        path = root / "wide16.mncs"
        params = ", ".join(f"x{i}: u64" for i in range(16))
        path.write_text("mncs 0.19;\nmodule mncs.compiler.live.wide;\n"
                        f"fn end({params}) -> (result: u64) {{ return x15; }}\n")
        return "live.wide::end", path, []
    return "live.native_arity::"+name, ROOT / "tests/fixtures/native_arity.mncs", []


def exercise(name, exe, n):
    rng = random.Random(39)
    cases = [tuple([x]*n) for x in (0, 1, 2**63, MASK)] if n else [()]
    if n:
        cases.extend(tuple(rng.getrandbits(64) for _ in range(n)) for _ in range(256))
    if name == "bucket":
        cases.extend((i, i*13, i*13+7) for i in range(64))
        cases.extend([(0, MASK, 1), (1, MASK, 0), (MASK//31, 0, 0)])
    for args in cases:
        expected = ORACLE[name](*args)
        reply = subprocess.run([exe], input=struct.pack(f"<{n}Q", *args),
                               capture_output=True, env={"PATH": ""}, timeout=3)
        status, data = (2, b"") if expected is None else (0, struct.pack("<Q", expected & MASK))
        if (reply.returncode, reply.stdout) != (status, data):
            raise ValueError((name, args, expected, reply))
    for size in range(8*n):
        reply = subprocess.run([exe], input=bytes(size), capture_output=True, timeout=3)
        if reply.returncode != 1 or reply.stdout:
            raise ValueError((name, size, reply))
    print(name, len(cases), "cases,", 8*n, "short reads refused", flush=True)


def check_bounds(root, files, emit):
    # Start with an ordinary one-argument identity helper, then exercise
    # VM frame widths beyond the source frontend's parameter limits.
    source = root / "widecall.mncs"
    source.write_text("""mncs 0.19;
module mncs.compiler.live.widecall;
fn last(a: u64) -> (result: u64) { return a; }
fn run(a: u64,b: u64) -> (result: u64) { return last(a); }
""")
    image = root / "widecall.bin"
    subprocess.run([files, "mncs:0.2:function:mncs.compiler.live.widecall::run", image, source],
                   check=True, stdout=subprocess.PIPE)
    raw = image.read_bytes()
    if raw[8:40].hex() != "62a65f3647966c8506d235b2297d131ba7e7f1b3376c9777a8723b36b10f06eb":
        raise ValueError("unexpected identity helper")
    for n in (1, 2, 3, 15, 16, 17, 31, 32, 63, 64, 65):
        data = bytearray(raw)
        for offset in (46, 68, 130, 196):
            struct.pack_into("<H", data, offset, n)
        data[138] = n-1
        data[208:210] = struct.pack(f"<{n}H", *([0]*(n-1)+[1]))
        data[8:40] = sha256(data[40:]).digest()
        code = emit(data, data[8:40])
        if n > 16:
            if code:
                raise ValueError("oversized helper admitted")
            continue
        exe = root / f"helper{n}"
        exe.write_bytes(code)
        exe.chmod(0o500)
        result = subprocess.check_output([exe], input=struct.pack("<QQ", 7, MASK), timeout=3)
        if result != struct.pack("<Q", MASK):
            raise ValueError(("last argument lost", n))
    # The loader limits call operands to 16. Entry slots are independent.
    entry = (root / "wide16.bin").read_bytes()
    for n in (17, 31, 32, 63, 64, 65):
        data = bytearray(entry)
        for offset in (54, 68):
            struct.pack_into("<H", data, offset, n)
        data[76] = n-1
        data[8:40] = sha256(data[40:]).digest()
        code = emit(data, data[8:40])
        if n > 64:
            if code:
                raise ValueError("oversized entry admitted")
            continue
        exe = root / f"entry{n}"
        exe.write_bytes(code)
        exe.chmod(0o500)
        record = struct.pack(f"<{n}Q", *range(n))
        if subprocess.check_output([exe], input=record, timeout=3) != record[-8:]:
            raise ValueError(("last input lost", n))
        short = subprocess.run([exe], input=record[:-1], capture_output=True, timeout=3)
        if short.returncode != 1 or short.stdout:
            raise ValueError(("short wide input accepted", n))
    print("16-operand helper and 64-slot entry boundaries PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("files", "emitter", "stdlib"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--constructor", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def emit(raw, pin):
            request = root / "request"
            request.write_bytes(struct.pack("<Q", len(raw))+raw+struct.pack("<Q", 32)+pin)
            return subprocess.check_output([args.emitter.resolve(), request], timeout=10)

        for name, (n, digest, expected) in PINS.items():
            entry, source, providers = inputs(name, root, args.stdlib)
            target = "mncs:0.2:function:mncs.compiler."+entry
            path, exe = root / (name+".bin"), root / name
            subprocess.run([args.files.resolve(), target, path, *providers, source],
                           stdout=subprocess.PIPE, check=True, timeout=180)
            raw = path.read_bytes()
            if raw[8:40].hex() != digest or sha256(raw[40:]).hexdigest() != digest:
                raise ValueError((name, "unexpected image"))
            code = emit(raw, raw[8:40])
            if sha256(code).hexdigest() != expected:
                raise ValueError((name, "unexpected ELF"))
            if args.constructor:
                subprocess.run([args.constructor.resolve(), source, target, digest, exe, *providers],
                               env={"PATH": ""}, check=True, timeout=180)
                if exe.read_bytes() != code:
                    raise ValueError((name, "constructor mismatch"))
            else:
                exe.write_bytes(code)
                exe.chmod(0o500)
            exercise(name, exe, n)
            if name == "permute":
                # Five function records, ten blocks. The first call takes seven operands.
                call = 52 + 5*14 + 10*24
                if raw[call] != 13:
                    raise ValueError("unexpected call position")
                for offset, value in [(54, 65), (68, 6), (call+18, 65535),
                                      (call+20, 0), (call+20, 6), (call+20, 65)]:
                    altered = bytearray(raw)
                    struct.pack_into("<H", altered, offset, value)
                    altered[8:40] = sha256(altered[40:]).digest()
                    if emit(altered, altered[8:40]):
                        raise ValueError(("invalid arguments admitted", offset, value))
        image = root / "combine.bin"
        subprocess.run([args.files.resolve(), "mncs:0.2:function:mncs.compiler.live.calls::combine",
                        image, ROOT / "tests/fixtures/calls.mncs"], check=True, stdout=subprocess.PIPE)
        check_calls(emit, image.read_bytes())
        check_bounds(root, args.files.resolve(), emit)


if __name__ == "__main__":
    main()
