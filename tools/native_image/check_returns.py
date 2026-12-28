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
    "run16": ("13e8b499e8dafe2a188b12bec8af9a30016a7ce0e1f2005e9c67c614e74e3c5a",
                "aaedd6a5d3160ec1cd3c4e3386ec3142b62d2916d6a764b2ca651f19bab51d06"),
    "run17": ("1ac8bcba6923adf88c37c48e53e60331e19f4ebfa2afb295d7bf76585014dd93",
                "931e61a48d7e99ea3c853c67112bd279d8d65badcfe4d83098502fd327ecc276"),
    "run255": ("576f0e24c3a59387d78240c564a843c0159b3bc90d14b4060d318bb3de067027",
                "1928072a19f54525f912360e5e2c65624aaf45c05d43c3b94eeb0074bd0d5ff4"),
    "run256": ("5a491ba6f8d8ae8b77f969296c85210123495dc00589d7c5a12ccc90252f4c82",
                "97bb2ca335bab1c68a251c1a7002ca6faa19a19d6d4cbc68b8da4d73c5b44dcd"),
    "run257": ("2552445d480a2965a360ddc673303e80fe930de68ef927e116a91eb8d94dda7a",
                "ffcb3bc33b42ba7344107186fe30b6af97f0faff70dd9f8da6c9ee7fda0c1fa9"),
    "run4095": ("2381826bbe67767a74fb3f5ce31faf66d52ef8824ff3d322834a25df6fe517ea",
                "1d587df24a4e274d268d510aa8cdaf9ffa2618069dbc03c8d85e22f5b2f295fc"),
    "boundary": ("4b2d681753bac7a59fefa8b5b0a95f6ffa7eee93feaf678617c3a1d590953985",
                "49343181abcf6a369eb143ee325c133d9c2b99a2f51c4bd15b08883e36b4d605"),
    "checked": ("d72d8178ab50d14481eef34b3a15b102c1e8c2328c36762055412507984a5923",
                "1bc25e347d944ad110ea9e0cb083f9050c9bdde5eca23fed31580aa187f19d44"),
    "empty": ("efb9167b0808415da97fdca152fe6538a35a4b21e69ee19b391a4a9928e9d9c8",
                "d2efb1d25519a8fe997ef1feb32e2710a0896894c84fc68d28bcd75c6ed61b73"),
    "incompatible": ("286b742d58e761db6025a145b5eea8e2e63da3c260ac93eca957ecd5f3407d00",
                None),
    "looped": ("3d5fe1a599f618ba4b46cb295edc369d834d49816d86835fefed486ae5082459",
                "c477dd1b7cf13596dee65ba83761f46b385e1fd8cf6c304134316cdb407b167d"),
    "nested_run": ("a322ee3c29ed437f90d312319afe8dfff730b9f7d2763fa73b4e7bdc652754d4",
                "0846c054c997aa647e7a421efae350bb95183f6bed6a203ee0e36f3bf7d7bf51"),
    "overflow": ("f5857f1feec71da1b0936c2e0bf5a8b12e1734128e6811bbd02c9300291e367a",
                None),
    "packet": ("542adfba4fab21ef494032cbb7034a7188d4fb9b53983c9c889d7c62ed00f0c4",
                "abbef4eada1ce7ac84f481281427f77e4e6ce7c9d1517f645fafd311831159fd"),
    "visit": ("e4f932fb7e58fe58c2c4a981e8852901ad772a3e49a47e851a71f6c4e7dc0a7e",
                "5aed18659e404cff7855e4a1dd6f9f426b5dec16a12e49723a1582fedb744df0"),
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
    if name == "visit":
        return 2+b+[a & 255, 31, 129, b & 255][a & 3]
    if name == "empty":
        return a+b+(8 if a in (5, 9) else 0)
    if name == "checked":
        return 10+[a & 255, 0, 255][b] if b < 3 else None
    if name == "packet":
        return min(a, b)+(a ^ b)+[2, 3, 5, 7][b & 3]+(a & 255)
    if name == "nested_run" or name.startswith("run"):
        length = 4096 if name == "nested_run" else int(name[3:])
        return a+(a ^ 31)+(a & 255)+length if b < length else None
    if name == "looped":
        return b*31+a+(a ^ b)
    if name == "boundary":
        return a+b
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
    if name == "empty":
        cases.extend((op, b) for op in (5, 9) for b in (0, MASK))
    if name.startswith("run"):
        length = int(name[3:])
        cases.extend((MASK, i) for i in (length-1, length, length+1))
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
            providers = []
            if name in ("address", "accounting"):
                module = "native_address"
                providers = [ROOT / "src/compiler/source.mncs"]
            elif name in ("visit", "empty", "checked"):
                module = "native_codec"
                providers = [ROOT / "src/compiler/c11_codec_walk.mncs"]
            elif name.startswith("run") or name in ("packet", "nested_run", "looped", "boundary", "overflow", "incompatible"):
                module = "native_nested"
            else:
                module = "native_returns"
            source = ROOT / "tests/fixtures" / (module+".mncs")
            entry = name
            if name.startswith("run"):
                entry = "nested_run"
                text = source.read_text().replace(";4096", ";"+name[3:])
                source = root / (name+".mncs")
                source.write_text(text)
            target = f"mncs:0.2:function:mncs.compiler.live.{module}::{entry}"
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
            # An ordinal inside a flattened payload is not a source
            # field. Also reject scalar/aggregate and record/sequence swaps.
            "packet": [(17, 22, 4), (17, 22, 1027), (18, 14, 3), (20, 22, 4),
                       (26, 14, 3), (28, 22, 5), (33, 22, 17)],
            "nested_run": [(4, 22, 5), (8, 14, 3)],
            "boundary": [(2, 14, 16), (4, 14, 16), (2, 22, 1027)],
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
        print("25 incompatible or malformed returns refused")

        # Keep both projections on the penultimate Pair. Expanding the
        # unused final scalar to a Pair must independently fail the frame
        # budget (50 words instead of 48), even though both reads are valid.
        raw = bytearray((root / "boundary.bin").read_bytes())
        pos = start(raw)
        struct.pack_into("<H", raw, pos+4*32+4, 4)
        struct.pack_into("<H", raw, pos+4*32+14, 1)
        raw[8:40] = sha256(raw[40:]).digest()
        if not emit(raw):
            raise ValueError("48-word control refused")
        struct.pack_into("<H", raw, pos+6*32+17*2, 2)
        raw[8:40] = sha256(raw[40:]).digest()
        if emit(raw):
            raise ValueError("oversized nested snapshot")
        print("48-word control admitted and 50-word expansion refused")


if __name__ == "__main__":
    main()
