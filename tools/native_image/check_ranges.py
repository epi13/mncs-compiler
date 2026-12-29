"""Run native unsigned range proofs against independent executable outcomes."""
import argparse
from hashlib import sha256
from pathlib import Path
import random
import struct
import subprocess
import tempfile

from check_returns import compact_image, MASK, ROOT

DATA = (2, 3, 5, 7, 11, 13, 17, 19)
# Expected bytes saved. Zero means the original trap sequence must remain.
SAVINGS = dict(affine=47, boundary=27, joined=34, unknown_arm=0, unchecked_input=0,
               product=13, overflow=0, remainder=20, quotient=20, zero_divisor=20,
               wrapped=0, opaque_call=14, short_data=0, zero_factor=47, across=20,
               guarded=20, reversed=20, inclusive=0, floor_guard=14, rejoined=0)
EDGES = ('guarded', 'reversed', 'inclusive', 'floor_guard', 'rejoined')
DIVISORS = dict(self_div=20, self_mod=20, limited_div=20, limited_mod=20,
                edge_div=0, edge_mod=0, preserved=48)
SAVINGS.update(DIVISORS)
RESIDUES = dict(offset=62, short=42, under=28, buckets=34, small=14, maximum=20, wide=0)
SAVINGS.update(RESIDUES)
PINS = {
    "buckets": "c0a0be0e3366d7d499ad96e7ea5db7efea18444e4fe8e7bc8849730f31158827",
    "maximum": "c02d31c783310a57af47ea488ddbe8eb264c0426343b59f794d43f1b776848c0",
    "offset": "81af80e5af5c0242e597a8cf63df6ae250026b01931d7939c88dbac9e1d62efc",
    "short": "401b732ad6b1d1d8b781ce9d2a1ae17c3958668a98be97706c62f49f868fb781",
    "small": "92ba85c8988d971bff1725ec335cc2650a3908c429e1ba2c5b408bc079271d08",
    "under": "4f5cc15ea48b4ae8170fa90832ea9ca92885404f71256464126bba89f46f01f1",
    "wide": "28bfd23174c6461eb790d8edcd5bed8dc598faa83e4ad5bcba3270ef769e28a3",
    "self_div": "acf6086ab7ef0843f1aee2b824b36e726fa197324aa346fd0ac371a812f834e6",
    "self_mod": "b1e07030dab815b14e2ab234e9d34cfef1bc0ab7dc64981cdff96c3e10898b2d",
    "limited_div": "2fcb66b82cddd7c314a51ce95d05f3fe9360443eac617c055b0c0b66f173253d",
    "limited_mod": "23b9cd29a5120c1b88860804985076036b483b154e5d313f68344f25928c1b9b",
    "edge_div": "950ea46c8076835325392ad4ffd83bd17c6f89395a057a68d384cf3c64ff2545",
    "edge_mod": "d80e60f707482acdb03d2c5395bbd163444673fe4a490303e8ad9a51293df4d6",
    "preserved": "71364697bafb5aad8408a3aef46a86201eb873a859f6f2cfcd3fb9ca8366afc8",
    "guarded": "477b6590675f0c9a7b2a411a3218471f1ce1e14351a2ce3d48dfaa75d9713a68",
    "reversed": "22899ee146f329f21d7e6bef5369fd38dace73cb53241b580598e4668dcc778c",
    "inclusive": "72ae42cf8017729d69ea00f45bcd48ec5602ffa0627dffc63edeaa881790ecb7",
    "floor_guard": "18d51163b8efbc8c0cb2ca4d2eb8b88d14fad71640bedcb4c410522a5909813e",
    "rejoined": "ce079f5f4b6c7b116687bcb377de1b0a7ede0ca6f615252fa9665b9526170fb4",
    "tail": "f2eb6508b16742d87f868dc953fe242b4550264bee0fc7dc38836184065475d1",
    "short_data": "2a4ea5716046355481dbf3a29ae9937d49f7e9f09c221948ad1961ec3274f604",
    "zero_factor": "7f4c64603b2da134cc94d6dc8ae3eff36c68fd412e1e8ff71de06397d58e583e",
    "across": "b4823cc515a27b2e83b83502c86d98c083e90597c0483b38dd212feac1bc6442",
    "affine": "201a4e65e17a976927429be75617656d83e9753f432767c413c44c6fb819b11a",
    "boundary": "d161196740fb9d1ba766a0e5ba2b1348ccff5c8895fa553ed244d499b447d94d",
    "chain": "d8e5925b6a8597ea58719f2bb25c453b064461431776d4627f09c8a7472d87fb",
    "joined": "5129a609187398915f37e77f5aebd8e2db5eb215679d4725ff003bad9aedbc8f",
    "opaque_call": "325cb9ca259275456ab9e2c882487e5fb0a6936c9299577a41700d8997c151a3",
    "overflow": "9546f9e057e00a900d60344597fd6bcaf2877628bc0c00a2ec48621af87ad442",
    "product": "d26fb77c4d8ac8b70668f95a67ac6a1c254e909491ecacdc3f156891460dfed4",
    "quotient": "1372e3e0c561e211f041a9e176b1548e45252008ae52869152c276d2b06a8a40",
    "remainder": "af9ac8f0ced1533cb390b0c5980df87b6875c7c816062099c3b208f7ad27c737",
    "unchecked_input": "2bc54bbf133735f9c888f0cd66e46a221796ce6bfdfb0398db58b7decc016823",
    "unknown_arm": "e09b21fab3c6187a20989f65668756a9a9480a2bf79c0aa1b31e484fe3b7dd56",
    "wrapped": "0f67853539c1cf1a7420ef34ec35a906d9b1802393d8fbab39763c17b5826fc6",
    "zero_divisor": "b4b85f62730ba96da500bf14544853af1097a48550715d77488a7b888190d00a",
}


def oracle(name, a, b):
    if name in RESIDUES:
        if name in ("offset", "short", "under"):
            index = ((a & 1) + 17) % ((b & 1) + 7) - (2 if name == "under" else 1)
            size = 3 if name == "short" else 4
        elif name in ("buckets", "small"):
            index = 21 % ((b & 3) + 6)
            size = 5 if name == "small" else 6
        elif name == "maximum":
            return DATA[0]
        else:
            if not (b & 7):
                return None
            index, size = MASK % (b & 7), 4
        return DATA[index] if 0 <= index < size else None
    if name == "preserved":
        return DATA[a & 3]
    if name in DIVISORS:
        left = a if name.startswith("self") else a & (7 if name.startswith("limited") else 15)
        right = a if name.startswith("self") else b
        if not right:
            return None
        index = left // right if name.endswith("div") else left % right
        return DATA[index] if index < len(DATA) else None
    if name == "chain":
        return 127 * (a & 15)
    if name == "tail":
        value = 126 * (a & 15) + b
        return value if value <= MASK else None
    if name == "short_data":
        return (DATA[a & 7] + b) & MASK if (a & 7) < 4 else None
    if name == "zero_factor":
        return DATA[b & 7]
    if name == "floor_guard":
        return a - 7 if a >= 7 else b
    if name in EDGES:
        if name != "rejoined" and a >= (9 if name == "inclusive" else 8):
            return b
        return DATA[a] if a < 8 else None
    if name == "across":
        index = (a & 7) if (a & 7) < b else a
        return DATA[index] if index < 8 else None
    if name == "product":
        return (a & 0xffffffff) * (b & 0xffffffff)
    if name == "overflow":
        product = (a & 0x1ffffffff) * (b & 0xffffffff)
        return product if product <= MASK else None
    if name in ("affine", "boundary"):
        index = (a & 3) * 2 + (b & (1 if name == "affine" else 2))
    elif name in ("joined", "unknown_arm"):
        index = 7 - ((a & 3) if a < b else ((b & 7) if name == "joined" else b))
    elif name == "unchecked_input":
        index = a + b
    elif name == "wrapped":
        index = (a + 1 + b) & MASK
    elif name == "opaque_call":
        return DATA[b] + (a & 7) + 1 if b < 8 else None
    elif name == "zero_divisor":
        return DATA[a % (b & 7)] if b & 7 else None
    elif name in ("remainder", "quotient"):
        index = a % 8 if name == "remainder" else (a & 15) // 2
        return (DATA[index] + b) & MASK
    else:
        raise ValueError(name)
    return DATA[index] if 0 <= index < len(DATA) else None


def verify(exe, name):
    edges = (0, 1, 2, 3, 6, 7, 8, 15, 16, 2**32-1, 2**32, 2**33-1, 2**63, MASK-1, MASK)
    rng = random.Random(131)
    cases = [(a, b) for a in edges for b in edges]
    cases.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(128))
    traps = 0
    for a, b in cases:
        value = oracle(name, a, b)
        want = (2, b"") if value is None else (0, struct.pack("<Q", value))
        result = subprocess.run([exe], input=struct.pack("<QQ", a, b), capture_output=True, timeout=3)
        if (result.returncode, result.stdout) != want:
            raise ValueError((name, a, b, result, want))
        traps += value is None
    return len(cases), traps


def emit(tool, root, image):
    request = root / "request"
    request.write_bytes(struct.pack("<Q", len(image)) + image + struct.pack("<Q", 32) + image[8:40])
    return subprocess.check_output([tool.resolve(), request], timeout=20)


def check_branches(args, root, raw, index_on_true):
    """Exercise both outcomes, operand orders and all four unsigned predicates."""
    import operator
    start = 52 + 14 + 5 * 24
    compare = start + 10 * 32
    assert struct.unpack_from("<4H", raw, compare) == (4, 12, 0, 11)
    exe = root / "branch"
    cases = 0
    for code, predicate in enumerate((operator.lt, operator.le, operator.gt, operator.ge), 3):
        for swapped in (False, True):
            for limit in (0, 1, 7, 8, 9, MASK - 1, MASK):
                data = bytearray(raw)
                struct.pack_into("<Q", data, compare - 8, limit)
                struct.pack_into("<H", data, compare + 10, code)
                if swapped:
                    struct.pack_into("<2H", data, compare + 4, 11, 0)
                data[8:40] = sha256(data[40:]).digest()
                for image in ([data, compact_image(data)] if limit < 65536 else [data]):
                    after = emit(args.proven, root, image)
                    if not after:
                        raise ValueError("branch image refused")
                    exe.write_bytes(after)
                    exe.chmod(0o700)
                    for a in (0, 1, 6, 7, 8, 9, 2**63, MASK - 1, MASK):
                        yes = predicate(limit, a) if swapped else predicate(a, limit)
                        value = (DATA[a] if a < 8 else None) if yes == index_on_true else 42
                        want = (2, b"") if value is None else (0, struct.pack("<Q", value))
                        run = subprocess.run([exe], input=struct.pack("<QQ", a, 42),
                                             capture_output=True, timeout=3)
                        if (run.returncode, run.stdout) != want:
                            raise ValueError((code, swapped, limit, a, index_on_true, run, want))
                        cases += 1
    print("branch comparisons", cases, flush=True)


def check_thresholds(args, root, raw):
    """Vary the independent masks and multiplier on the pinned affine image."""
    functions, blocks, count = struct.unpack_from("<3H", raw, 40)
    if (functions, blocks, count) != (1, 2, 18):
        raise ValueError("unexpected affine shape")
    start = 52 + 14 * functions + 24 * blocks
    cases = 0
    exe = root / "threshold"
    for left in (0, 1, 2, 3, 7, 2**32-1, MASK):
        for factor in (0, 1, 2, 3, 2**32+1, MASK):
            for right in (0, 1, 2, 7, MASK):
                data = bytearray(raw)
                for index, value in ((9, left), (11, factor), (13, right)):
                    struct.pack_into("<Q", data, start + 32*index + 24, value)
                data[8:40] = sha256(data[40:]).digest()
                before = emit(args.default, root, data)
                after = emit(args.proven, root, data)
                product = left * factor
                # A failed product proof discards that range. Adding zero
                # is still safe for every value that reaches the addition.
                high = product if product <= MASK else MASK
                saved = 13*(product <= MASK) + 14*(high + right <= MASK) + 20*(high + right < 8)
                if not after or len(before) - len(after) != saved:
                    raise ValueError((left, factor, right, "incorrect guard count"))
                exe.write_bytes(after)
                exe.chmod(0o700)
                for a, b in ((MASK, MASK), (0, 0), (1, 1), (2, 0), (MASK, 0), (0, MASK)):
                    index = (a & left) * factor + (b & right)
                    want = (0, struct.pack("<Q", DATA[index])) if index < 8 else (2, b"")
                    got = subprocess.run([exe], input=struct.pack("<QQ", a, b), capture_output=True, timeout=3)
                    if (got.returncode, got.stdout) != want:
                        raise ValueError((left, factor, right, a, b, want, got))
                    cases += 1
    print("threshold comparisons", cases, flush=True)


def check_divisors(args, root, raw):
    """Reseal each dividend mask and exercise zero and nonzero divisors."""
    if struct.unpack_from("<3H", raw, 40) != (1, 2, 14):
        raise ValueError("unexpected division fixture layout")
    start = 52 + 14 + 2 * 24
    exe = root / "divisor"
    count = 0
    for mask in (0, 1, 6, 7, 8, 9, 15, 255, MASK):
        for op in (4, 5):
            image = bytearray(raw)
            struct.pack_into("<Q", image, start + 32 * 9 + 24, mask)
            struct.pack_into("<H", image, start + 32 * 11 + 10, op)
            image[8:40] = sha256(image[40:]).digest()
            before = emit(args.default, root, image)
            after = emit(args.proven, root, image)
            if not after or len(before) - len(after) != 20 * (mask < len(DATA)):
                raise ValueError((mask, op, "unexpected index check"))
            exe.write_bytes(after)
            exe.chmod(0o700)
            for a in (0, 1, 7, 8, 15, MASK):
                for b in (0, 1, 2, 7, 8, 9, MASK):
                    index = len(DATA) if b == 0 else divmod(a & mask, b)[op - 4]
                    want = (0, struct.pack("<Q", DATA[index])) if index < len(DATA) else (2, b"")
                    got = subprocess.run([exe], input=struct.pack("<QQ", a, b),
                                         capture_output=True, timeout=3)
                    if (got.returncode, got.stdout) != want:
                        raise ValueError((mask, op, a, b, got, want))
                    count += 1
    print("divisor comparisons", count, flush=True)


def check_residues(args, root, raw):
    """Cross the 16-quotient budget and exercise every concrete divisor."""
    at = 52 + 14 + 2 * 24 + 7 * 32 + 24
    if struct.unpack_from("<Q", raw, at)[0] != 21:
        raise ValueError("unexpected residue fixture layout")
    exe = root / "residue-sweep"
    count = 0
    for dividend in [*range(321), MASK - 1, MASK]:
        image = bytearray(raw)
        struct.pack_into("<Q", image, at, dividend)
        image[8:40] = sha256(image[40:]).digest()
        before = emit(args.default, root, image)
        after = emit(args.proven, root, image)
        saved = len(before) - len(after)
        if not after or saved not in (14, 34):
            raise ValueError((dividend, saved))
        if saved == 34 and any(dividend % d >= 6 for d in range(6, 10)):
            raise ValueError((dividend, "unsafe index proof"))
        if dividend // 6 - dividend // 9 >= 16 and saved != 14:
            raise ValueError((dividend, "missing budget fallback"))
        exe.write_bytes(after)
        exe.chmod(0o700)
        for b in range(4):
            index = dividend % (b + 6)
            want = (0, struct.pack("<Q", DATA[index])) if index < 6 else (2, b"")
            result = subprocess.run([exe], input=struct.pack("<QQ", 0, b),
                                    capture_output=True, timeout=3)
            if (result.returncode, result.stdout) != want:
                raise ValueError((dividend, b, result, want))
            count += 1
    print("residue comparisons", count, flush=True)


def main():
    parser = argparse.ArgumentParser()
    for key in ("files", "default", "proven"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--constructor", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        chain = root / "range_chain.mncs"
        chain.write_text(
            "mncs 0.19; module mncs.compiler.live.range_chain;\n"
            "fn chain(a: u64, b: u64) -> (result: u64) {\n    let v0: u64 = a & 15;\n"
            + "".join(f"    let v{i}: u64 = v{i-1} + v0;\n" for i in range(1, 126))
            + "    return v125 + v0;\n}\n"
        )
        for name in (*SAVINGS, "chain", "tail"):
            if name == "tail":
                chain.write_text(chain.read_text().replace("return v125 + v0;", "return v125 + b;"))
            source = chain if name in ("chain", "tail") else ROOT / "tests/fixtures/native_ranges.mncs"
            if name in RESIDUES:
                source = ROOT / "tests/fixtures/native_residues.mncs"
            if name in DIVISORS:
                source = ROOT / "tests/fixtures/native_divisors.mncs"
            if name in EDGES:
                source = ROOT / "tests/fixtures/native_edges.mncs"
            target = f"mncs:0.2:function:mncs.compiler.live.{source.stem}::{'chain' if name == 'tail' else name}"
            path = root / (name + ".bin")
            subprocess.run([args.files.resolve(), target, path, source], check=True,
                           stdout=subprocess.PIPE, timeout=120)
            raw = path.read_bytes()
            if raw[8:40].hex() != PINS[name] or sha256(raw[40:]).hexdigest() != PINS[name]:
                raise ValueError((name, "wrong image"))
            if name in ("guarded", "reversed"):
                check_branches(args, root, raw, name == "guarded")
            if name == "buckets":
                check_residues(args, root, raw)
            if name == "limited_mod":
                check_divisors(args, root, raw)
            if name == "affine":
                check_thresholds(args, root, raw)
            # Compact immediates are 16 bits. The long chain is already compact.
            images = [raw] if name in ("product", "overflow", "chain", "tail", "maximum", "wide") else [raw, compact_image(raw)]
            for i, image in enumerate(images):
                before = emit(args.default, root, image)
                after = emit(args.proven, root, image)
                if name in ("chain", "tail"):
                    length = 2942 if name == "chain" else 2956
                    if before or len(after) != length or struct.unpack_from("<H", image, 44)[0] != 0x8080:
                        raise ValueError("128-instruction range boundary")
                elif not after or len(before) - len(after) != SAVINGS[name] or (
                        SAVINGS[name] == 0 and before != after):
                    raise ValueError((name, len(before), len(after)))
                exe = root / f"{name}-{i}"
                if args.constructor and i == 0:
                    subprocess.run([args.constructor.resolve(), source, target, PINS[name], exe],
                                   env={"PATH": ""}, check=True, timeout=120)
                    if exe.read_bytes() != after:
                        raise ValueError((name, "standalone mismatch"))
                else:
                    exe.write_bytes(after)
                    exe.chmod(0o500)
                cases, traps = verify(exe, name)
                print(name, i, len(before), len(after), cases, traps, flush=True)


if __name__ == "__main__":
    main()
