"""Compare native aggregate lowering with an independent scalar oracle."""
import argparse
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from check import ROOT

MASK = 2**64 - 1
PINS = {
    "different": ("bfe2bbf11119f9c6b58a92fe60e445df66d8e4f7fa83f3869f151d5e23de7ba8", None),
    "compare": ("14f35058308710602b8fc49c24fe64018ac409b480e650c0b2a35443c77b213e",
                "1ac9b95341329db06bf74dff66303b390a6d433ce133f4f006850bcbbf301ad5"),
    "cycle": ("0f29125891dfe5281dff7c230e72adf0c4a386456cb95b43336340c5b6bf8fd9",
                "2cd8916d68ce35cd3bb2c04d179bf63bf609c9e97485f8d5f57588da11f9ffa0"),
    "depth": ("127ccefca238733e53899084a6895511e66e73053d445e3f9932c081b5aa4b0d",
                "6483093cc236c349f24ea9006655b90b1424d1ec1fe0696358467b7ff9595d41"),
    "excess": ("63bf04ff29ab75dcd5154ba86d733bcf6f64514b358c05c8edc00f853748bd56",
                None),
    "mixed": ("44d5b028bca2bb8180ca3bf3f2627f7ae5cc86901c815e11a9947e2fe0fd7f82",
                "fae482a306c56c058da0481caee8b736ecbc002b11a9ca405d7db0f75420006c"),
    "nested": ("9a3912fc4c9a992900f7bf40e82b8993adf6c7cfe605ca500a65ec11c69bc9d0",
                "9abea55dcf331154c77f83940d2e3a7e87c4166a01ce1d106f9fe6807c63eb12"),
    "packed": ("5f358677242d36073cef21e813ef5d8d0741d5632b728aca55e5a568151fda16",
                "91bd79c1996a1eb241578b2376aef63f2a9db72eddadfd1697f8926f551108f2"),
    "run": ("ee80162d2ad1fb18f442cd6ca31c1360b101cba8fac376bf259c65221cf2cdc4",
                "569acb96b64a0deb5dbc55e6093b4e63dcc4485668ff02e7b009ef9fba1b9162"),
    "scalar": ("05cb725675157c4f9e1872110ed8b9a10ef5f2e1f9def2ac279f84da86ffb45d",
                "23c4474746a94c70076d5d41ec81e3a4f22ade16a387e60472a8facb7d85f4cb"),
    "twice": ("21661026429a27281976d9a510732309526966b4c785b78b797a2d254a0a82f3",
                "31adb2c3c3f8c5959eed395bee6225ef5807948b515368f2274329b5157931ec"),
    "across": ("9cf93d44f3d3e963ee9ab8ee364374e16124283c12113b4f7ae98d8352c34201",
                "1e9e09e5550d1e3d0a819917582c33d89648830e8e1850dbed383d7f55369b23"),
    "bounded": ("b08d772cfe38f8b1dd486a2d0cc860cdfa1716e0da6817766248f80f48f1c7d4",
                "49f2c9def201c0b5b3c85458c90d08d2aeb950c84c7308719fb1a99b563d5ccf"),
    "count": ("31f6592d39f31040131939b9b39a03e90dcbcf7a371dec53bc13dbbcb6966506",
                "b48f32798c97156cba621d79147a76b538f7bf958cbce8f03e39d5bbcc1b776e"),
    "lead": ("7a567ae905913a77ce4a7a3e09c207e0fc0a59bfe27efa14c229f5f482cc858f",
                "ed445cfb2e406c4e049f2196b7229b9684011e5eb3fb27e9c26b53d1cad262c2"),
    "lookup": ("7dcc26cccf18399f9a70daa3566bcda1e51b89646d7e476c23e8ba707024f208",
                "49f2c9def201c0b5b3c85458c90d08d2aeb950c84c7308719fb1a99b563d5ccf"),
    "low": ("1dbf7957c52cc723ddad2041c6f5df5ae036d18b4620a55702d460ce3d1218ba",
                "96d63b63bd41f17db78b3e3bff6e3cecf1d8c7db6a3daa4efef234e5f46e2467"),
    "r16": ("e240828caeca0015964819358b3c21d3caf4e6deb12ef98a61a5abdf3343c787",
                "3df9cabb51edb6e0f43d542a89d2ea8b1ee7f63b0c12e56f7cc8c8502e75ccc1"),
    "r17": ("d1e64c752ce1b9a6abb6e7f9802427b86428937c1135c7fb45e666c154fb4fe7",
                "74ced62eb90821360e6cf277c4a27a49d916552296a1138aa42682c698051946"),
    "r256": ("50cea9f603a42079ceeaaae37bfce877f1e6d4b6142bc71445670bec7bd81e8a",
                "12b9080d6d1339a7c8fa551ef39b174f7d70f5883813873b6b2726033f7b7bcd"),
    "r257": ("21447123e6747802f09e05ba6ea126c0a49d6d7e1860a9e9f20d9e6bfa83767c",
                "0d594da99c57b3f53efde4a6b45237d10dbdb57333618ce131f8a7a8ce094090"),
    "r4096": ("a958d57f77d8c85de07fcd376f28a2fd1d7b6b7f84f2088ac2e30f6ac230880c",
                "a826d4821b935681f9ea58957535a39d7fadae6ffff4ff5e1e48e47b128966a8"),
    "r64": ("60471e594834c46ba2007dd2a5b7de0f0269d5307c7919e265b1b1909eac8642",
                "cbf16ab0410b3f88269f317a248214e1988c49540f40821cdfd841f9a02588c8"),
    "record_mix": ("1507dbe64f49f0e89521b3f70a2922ac8cf10c7dcd4851cadf6e264d9bc9e096",
                "32a476e64b649bca9db25875766eceec1414ae46b85e7e40d996dcd4d9584ccc"),
    "repeated": ("2aa7e9940c15526c120e538019036dd31fa0ce34743acec5dba5b79bdddb6f96",
                "82c3951e49c9fe561f5c387451428612af38c4d9bd9c98e8d45097d1fbc68b56"),
    "update": ("9dcdeb97e67eb0418db7ab627cfea8f853578e377d6d79997228480adfe3766b",
                "13a64ed48f81489a41687e4742cfef9cb47861e242e352fbb2fda197dba32e7e"),
}


def expected(name, a, b):
    x, y = a & 255, b & 255
    if name == "compare":
        return 41 if x == y else 14 if x < y else 50
    if name == "depth":
        return 4096 if x > 127 or y > 31 else 1+x+128*y
    if name == "twice":
        return (a*17+b) ^ (b*31+a)
    if name == "mixed":
        return (y if a < b else a) + [5, 19, 137, 255][b & 3]
    if name == "cycle":
        for i in range(7):
            a, b = b, a+i
        return a ^ b
    if name == "run":
        return x+4096 if b < 4096 else None
    if name == "nested":
        return (a*(b*13+a)+b) ^ a
    if name == "packed":
        return x+7+y
    if name == "scalar":
        return x if a < b else b
    if name == "record_mix":
        return (a ^ b)*31 + a + b
    if name == "update":
        return a ^ (b+b) ^ b
    if name == "across":
        return ((a & 255) if a < b else b) + ((a+b) ^ 17)
    if name == "count":
        return 4+a+b
    if name == "low":
        return [b & 255, 55, 77][a] if a < 3 else None
    if name in ("lookup", "bounded"):
        return [17, 33, 129, 255][a]+b if a < 4 else None
    if name == "lead":
        if a >= 4:
            return None
        v = [65, 194, 224, b & 255][a]
        return a+1+(1 if 194 <= v <= 223 else 2 if 224 <= v <= 239 else 3 if 240 <= v <= 244 else 0)
    if name == "repeated":
        return 19+b if a < 4096 else None
    return 29+b if a < int(name[1:]) else None


def start(raw):
    functions, blocks = struct.unpack_from("<HH", raw, 40)
    return 52+14*functions+24*blocks


def verify(exe, name):
    rng = random.Random(40)
    edges = [0, 1, 2, 3, 4, 15, 16, 17, 63, 64, 255, 256, 257, 4095, 4096, MASK]
    grid = [(a, b) for a in edges for b in (0, 1, MASK)]
    grid.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(256))
    grid.extend((3 if name == "lead" else i % 4, i) for i in range(256))
    if name in ("compare", "depth", "run"):
        grid.extend((a, b) for a in (0, 127, 128, 255) for b in (0, 31, 32, 127, 128, 255, 4095, 4096))
    for a, b in grid:
        value = expected(name, a, b)
        result = subprocess.run([exe], input=struct.pack("<QQ", a, b), capture_output=True, timeout=3)
        want = (2, b"") if value is None else (0, struct.pack("<Q", value & MASK))
        if (result.returncode, result.stdout) != want:
            raise ValueError((name, a, b, result, want))
    for n in range(16):
        result = subprocess.run([exe], input=bytes(n), capture_output=True, timeout=3)
        if not result.returncode or result.stdout:
            raise ValueError((name, "short read", n))
    return len(grid)


def main():
    parser = argparse.ArgumentParser()
    for arg in ("files", "emitter", "constructor"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)

        def emit(data):
            request = root / "request"
            request.write_bytes(struct.pack("<Q", len(data))+data+struct.pack("<Q", 32)+data[8:40])
            return subprocess.check_output([args.emitter.resolve(), request], timeout=10)

        for name, (digest, elf) in PINS.items():
            source = ROOT / "tests/fixtures/native_values.mncs"
            entry = "native_values::"+name
            providers = []
            if name in ("twice", "mixed", "cycle", "run", "nested", "scalar", "packed", "depth", "compare", "excess", "different"):
                module = "native_params"
                if name == "depth":
                    module = "native_depth"
                    providers = [ROOT / "src/compiler/c11_render.mncs"]
                elif name in ("compare", "excess", "different"):
                    module = "native_limits"
                source = ROOT / "tests/fixtures" / (module+".mncs")
                entry = module+"::"+name
            elif name == "lead":
                source = ROOT / "tests/fixtures/native_lead.mncs"
                entry = "native_lead::advance"
                providers = [ROOT / "src/compiler/source.mncs"]
            elif name.startswith("r") and name[1:].isdigit():
                n = int(name[1:])
                text = source.read_text().replace("[byte;64] = [29;64]", f"[byte;{n}] = [29;{n}]")
                source = root / (name+".mncs")
                source.write_text(text)
                entry = "native_values::medium"
            target = "mncs:0.2:function:mncs.compiler.live."+entry
            image, exe = root / (name+".bin"), root / name
            subprocess.run([args.files.resolve(), target, image, *providers, source],
                           stdout=subprocess.PIPE, check=True, timeout=180)
            raw = image.read_bytes()
            if raw[8:40].hex() != digest or sha256(raw[40:]).hexdigest() != digest:
                raise ValueError((name, "image"))
            if entry.endswith("::medium"):
                offset = start(raw)+32
                fields = struct.unpack_from("<12HQ", raw, offset)
                if (fields[0], fields[5], fields[10], fields[12]) != (19, int(n > 16), 1 if n > 16 else n, n):
                    raise ValueError((name, fields))
            code = emit(raw)
            result = subprocess.run([args.constructor.resolve(), source, target, digest, exe, *providers],
                                    env={"PATH": ""}, timeout=180)
            if elf is None:
                if code or result.returncode != 4 or exe.exists():
                    raise ValueError((name, "expected construction refusal", result.returncode))
                print(name, "refused by both paths")
                continue
            result.check_returncode()
            if sha256(code).hexdigest() != elf or exe.read_bytes() != code:
                raise ValueError((name, "ELF"))
            total = verify(exe, name)
            print(name, total, "comparisons and 16 short reads passed", flush=True)

        # Reuse the original left operand slot for the multiplier after
        # constructing the pair. The projected left field must stay intact.
        raw = bytearray((root / "record_mix.bin").read_bytes())
        struct.pack_into("<H", raw, start(raw)+4*32+2, 2)
        struct.pack_into("<H", raw, start(raw)+5*32+6, 2)
        raw[8:40] = sha256(raw[40:]).digest()
        exe = root / "snapshot"
        exe.write_bytes(emit(raw))
        exe.chmod(0o500)
        verify(exe, "record_mix")

        # Repeat the 16-field construction up to and past the frame limit.
        for copies in (3, 4):
            raw = bytearray((root / "r16.bin").read_bytes())
            at = start(raw)+32
            raw[at:at+32] = raw[at:at+32]*copies
            for offset in (44, 66+6, 90+4):  # total, entry length, next block start
                struct.pack_into("<H", raw, offset, 4+copies)
            raw[8:40] = sha256(raw[40:]).digest()
            code = emit(raw)
            if copies == 4:
                if code:
                    raise ValueError("accepted 64 fields")
            else:
                exe = root / "full_frame"
                exe.write_bytes(code)
                exe.chmod(0o500)
                verify(exe, "r16")
        print("snapshot and 48-field boundary passed")

        # Re-seal malformed images so rejection exercises the operand checks.
        for name, changes in {
            # Change the second call's first operand or field count,
            # a loop backedge operand, and the type of a byte comparison.
            "twice": [(11, 12, 0), (1, 20, 1), (11, 12, 63)],
            "cycle": [(14, 0, 11)],
            "depth": [(16, 0, 4), (16, 6, 8)],
            "mixed": [(13, 22, 130), (21, 14, 11)],
            "lookup": [(0,24,256), (4,14,3), (4,16,3), (4,10,2), (5,4,0), (5,6,2), (6,4,6)],
            "record_mix": [(3,14,2), (3,4,0), (3,22,130), (8,0,15), (2,22,4)],
            "repeated": [(1,24,0), (1,24,4097), (1,20,0)],
        }.items():
            for index, field, value in changes:
                raw = bytearray((root / (name+".bin")).read_bytes())
                struct.pack_into("<H", raw, start(raw)+32*index+field, value)
                raw[8:40] = sha256(raw[40:]).digest()
                if emit(raw):
                    raise ValueError((name, "accepted", index, field, value))
        print("23 malformed images refused")

        # Force out-of-frame destinations and invalid result types at
        # every comparison, call, construction and projection in these images.
        refused = 0
        for name in ("depth", "mixed", "packed", "cycle", "twice", "compare", "run", "nested", "scalar"):
            image = (root / (name+".bin")).read_bytes()
            count = struct.unpack_from("<H", image, 44)[0] & 0x7fff
            for i in range(count):
                pos = start(image)+32*i
                if struct.unpack_from("<H", image, pos)[0] not in (4, 5, 13, 14, 15, 16, 18, 19):
                    continue
                for field, value in ((2, 64), (22, 0)):
                    raw = bytearray(image)
                    struct.pack_into("<H", raw, pos+field, value)
                    raw[8:40] = sha256(raw[40:]).digest()
                    if emit(raw):
                        raise ValueError((name, "accepted", i, field))
                    refused += 1
        print(refused, "invalid destinations and result types refused")


if __name__ == "__main__":
    main()
