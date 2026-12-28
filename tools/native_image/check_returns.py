"""Qualify caller-owned result buffers and scalar helper results on AMD64."""
import argparse
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from check import ROOT
from check_values import MASK, start

PINS = {
    "accounting": ("83b79d59031197e4d26892c015af656df628c6221c0ec700e1ee0a7975a3a833",
                   "905451ad4b55234371176174fa1f0f5225aae441d5668913bf5962599d2fab3b"),
    "address": ("7a482447891202947bbcca45026645a8634ef382d3f2440523fa1f6f808c8c5e",
                "034d58e71647049f7f205656374ca3bf8ceb08eaaf8d4d40c5f1e69095d43762"),
    "conflict": ("f8e03561175198daaa4a5f3ef3596760d66093a14a2f94f20cb9b6a973081ab5",
                None),
    "deep": ("5a7e7e68077a91a88767cfd68da449e29902b7a7f6b2d631229d705a195f8e32",
                "2da88878f64c650a8e52a586b71824181de3bc1cda28505cebac085577ae26b0"),
    "excess": ("36788eca8061d81642f5a4227ca9d87ff6d569149cfcb272b7ce4713bb2c34ed",
                None),
    "flags": ("cbe2772310db63d832fb81b3a9bda0fee071f1bb94ec6d661f1dc088559c7694",
                "aa199d7a6aadf4d130c5eb6d44710a1e01badd1317f7ddf04e7da77c50a311b2"),
    "folded": ("8796d2a01054ded8b1f6b232a0fd72e21c24a910612eacb4e22a80b0a71a9a39",
                "2847d855a1e5dab5f5c3a4d28ef9894b2ed745eb82475301fa8b0cf5631f917b"),
    "full": ("5fb855789aca569e2cb7125c70344348b54e5832730417605f9242b16999dbd8",
                "dde87ec2f6d9d75e4071bbf2315decf716bf0da442bb977554eccb529b263643"),
    "lookup": ("fbf1fd878f98afddbb2b1c9348c3bd760b87c8d9aa2fa19290a8d204f6bea655",
                "37dca5253cf397569a641c51e713fa2175d82fd414ff790f4a062a20811a3fc7"),
    "pairs": ("607b5edfcf38b5b4c45a833a6b00ba7ad451654698c7d563d72ab93c6b958cd8",
                "aacb1b4b47158d6b0d6ddff270bb3d549b685b0c6c83c24531e7c684a8771826"),
    "repeated": ("92486000a992107dcd3b63e1331c3b3805e24fdb450611c6b17501b92d08028d",
                "c16e6a4930cffd586d57397ad038b5267fb7cc84f88fab0b7abf42c2813a25f7"),
    "seed_pair": ("b668f995e6ab9aa6cf91c515dca6639718db1398549800c12ffa9fcac934b0a4",
                "f59b4afb748c2c89527a46c38d28c7cdf2554aa34e26c24f77720606392e8088"),
}


def oracle(name, a, b):
    if name == "accounting":
        pages = (b+a-1)//a if a else 0
        capacity = pages*a
        return None if capacity > MASK else capacity ^ pages ^ b ^ 1
    if name == "address":
        if a == 0 or b >= 4096:
            return b
        page, intra = divmod(b, a)
        return page*8192+intra
    if name == "pairs":
        return (a ^ b)*(b+19)+a+b+(b ^ 19)
    if name == "deep":
        return (a ^ b)*23+a+b
    if name == "seed_pair":
        return (a & 15)+(b & 255)
    if name == "folded":
        return b*7+a
    if name == "flags":
        return min(a & 255, b & 255)
    if name == "lookup":
        return [a & 255, 17, 255, b & 255][b & 3]
    if name == "full":
        return (a & 255)+(b & 255)+((a ^ b) & 255)
    if name == "repeated":
        return (a & 255)+4096 if b < 4096 else None
    raise ValueError(name)


def verify(name, exe):
    rng = random.Random(42)
    edges = [0, 1, 2, 3, 7, 15, 16, 127, 128, 255, 256, 4095, 4096, 2**63, MASK]
    cases = [(a, b) for a in edges for b in edges]
    cases.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(256))
    cases.extend((rng.randrange(2048), rng.randrange(4096)) for _ in range(256))
    for a, b in cases:
        value = oracle(name, a, b)
        reply = subprocess.run([exe], input=struct.pack("<QQ", a, b), capture_output=True, timeout=3)
        want = (2, b"") if value is None else (0, struct.pack("<Q", value & MASK))
        if (reply.returncode, reply.stdout) != want:
            raise ValueError((name, a, b, reply, want))
    for size in range(16):
        reply = subprocess.run([exe], input=bytes(size), capture_output=True, timeout=3)
        if reply.returncode != 1 or reply.stdout:
            raise ValueError((name, size, reply))
    print(name, len(cases), "comparisons, 16 short inputs refused", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", type=Path)
    parser.add_argument("emitter", type=Path)
    parser.add_argument("--constructor", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def emit(image):
            request = root / "request"
            request.write_bytes(struct.pack("<Q", len(image))+image+struct.pack("<Q", 32)+image[8:40])
            return subprocess.check_output([args.emitter.resolve(), request], timeout=10)

        for name, (pin, elf) in PINS.items():
            module = "native_address" if name in ("address", "accounting") else "native_returns"
            source = ROOT / "tests/fixtures" / (module+".mncs")
            providers = [ROOT / "src/compiler/source.mncs"] if name in ("address", "accounting") else []
            target = f"mncs:0.2:function:mncs.compiler.live.{module}::{name}"
            path, exe = root / (name+".bin"), root / name
            subprocess.run([args.files.resolve(), target, path, *providers, source],
                           check=True, stdout=subprocess.PIPE, timeout=180)
            raw = path.read_bytes()
            if raw[8:40].hex() != pin or sha256(raw[40:]).hexdigest() != pin:
                raise ValueError((name, "image digest"))
            code = emit(raw)
            if args.constructor:
                result = subprocess.run([args.constructor.resolve(), source, target, pin, exe, *providers],
                                        env={"PATH": ""}, timeout=180)
                if result.returncode != (4 if elf is None else 0):
                    raise ValueError((name, "constructor status", result.returncode))
            elif code:
                exe.write_bytes(code)
                exe.chmod(0o500)
            if elf is None:
                if code or exe.exists():
                    raise ValueError((name, "unexpected publication"))
                print(name, "refused", flush=True)
                continue
            if sha256(code).hexdigest() != elf or exe.read_bytes() != code:
                raise ValueError((name, "ELF mismatch"))
            verify(name, exe)

        # Reseal call kind changes, conflicting record widths and field
        # tags, an invalid return slot and a call back into the caller.
        for name, mutations in {
            "address": [(1, 22, 4), (1, 22, 1027), (17, 20, 3), (21, 20, 3),
                        (22, 32, 21), (1, 14, 0)],
            "flags": [(0, 22, 17), (1, 22, 1027), (2, 22, 130)],
            "pairs": [(0, 22, 4), (11, 14, 1), (10, 22, 1027)],
        }.items():
            for index, field, value in mutations:
                raw = bytearray((root / (name+".bin")).read_bytes())
                struct.pack_into("<H", raw, start(raw)+32*index+field, value)
                raw[8:40] = sha256(raw[40:]).digest()
                if emit(raw):
                    raise ValueError((name, index, field, value))
        raw = bytearray((root / "address.bin").read_bytes())
        raw[52+2*14+3*24+10] = 63
        raw[8:40] = sha256(raw[40:]).digest()
        if emit(raw):
            raise ValueError("dead return slot")
        print("13 incompatible or malformed returns refused")


if __name__ == "__main__":
    main()
