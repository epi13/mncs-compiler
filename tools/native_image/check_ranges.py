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
SAVINGS = dict(affine=47, boundary=27, joined=34, unknown_arm=20, unchecked_input=0,
               product=13, overflow=0, remainder=20, quotient=20, zero_divisor=20,
               wrapped=0, opaque_call=14, short_data=0, zero_factor=47, across=20,
               guarded=20, reversed=20, inclusive=0, floor_guard=14, rejoined=0)
EDGES = ('guarded', 'reversed', 'inclusive', 'floor_guard', 'rejoined')
DIVISORS = dict(self_div=20, self_mod=20, limited_div=20, limited_mod=20,
                edge_div=0, edge_mod=0, preserved=48)
SAVINGS.update(DIVISORS)
RESIDUES = dict(offset=62, short=42, under=48, buckets=34, small=14, maximum=20, wide=0)
SAVINGS.update(RESIDUES)
INTERVALS = dict(equal=20, not_equal=20, equal_limit=0, intersection=20, exclude_low=14,
                 exclude_high=14, hole=0, joined_eq=0, checked_sub=20, saturating_sub=20,
                 wrapping_sub=0, checked_add=14, saturating_add=14, wrapping_add=0,
                 checked_mul=14, saturating_mul=14, wrapping_mul=0, self_sub=34)
SAVINGS.update(INTERVALS)
OPERANDS = dict(
    div_survivor=14,
    mod_survivor=14,
    div_numerator=0,
    div_stronger=0,
    sub_index=20,
    sub_variable=20,
    sub_limit=0,
    sub_wrap=0,
    sub_clamp=0,
    sub_floor=14,
    add_left=14,
    add_right=14,
    add_limit=0,
    add_clamp=0,
    add_wrap=0,
    double_bound=13,
    mul_left=13,
    mul_right=13,
    mul_limit=0,
    mul_zero=0,
    square_bound=13,
    square_wrap=0,
    square_clamp=0,
    div_branch=14,
    div_join=0,
)
SAVINGS.update(OPERANDS)
PINS = {
    "div_survivor": "0eb86e61c7c804c3cc3521e198a165e7856e933bb91a83a16c7fa8f36356521c",
    "mod_survivor": "1096e4e4b3a5bd91f16cffd7a29b2695eb6a1ab5f49a15c1b8f2256171d760c6",
    "div_numerator": "d68d1bb3dcd831f1bf93f36068dc023283add7c61c3465c112abfd3df85ff84b",
    "div_stronger": "fec43e9eb5548461183a28e267ee083675ddda66c2c7242162f170284299b8d3",
    "sub_index": "65b57d9ba9256af9be1aed6d5f953ad74e97591a9b00712d6a79049f645c0a69",
    "sub_variable": "99550640ce4d8d6c0feb8ee93486007fdcb1eedae029353ee3e102b95048568b",
    "sub_limit": "2a131c1ea4d101df3ae2b41d2487f3928f7b033f2749b7f293e9d60fb90541a0",
    "sub_wrap": "f248630c7ba555bd06cf767635df329e54c6c06a20063ba27efc2779b4a1ac5b",
    "sub_clamp": "8e8f5b94d50cdd722d2b9e5e5d6cf6fe16cbcc1a90468e10d30ac104cf27c1e1",
    "sub_floor": "5e8e4000348a2148be5c2c96d9aaf3aebbba13714aeccc6a9756fe1b1a7e2851",
    "add_left": "1601d2db8c6dd1826221486ed3f53a7db6f1d141e5aabe441f87bcc6c5bb7fb4",
    "add_right": "3c63cbccfac69f7b850896a274d9116b27e1543426d7458fb03c7d7060a1a7ec",
    "add_limit": "b863b4a3dc27c15eeab1597d00ffc8bf3bf3e91b6251c6051f532dcc61135320",
    "add_clamp": "572032dcbf6f448f90ab88c5f61cf93dae39fd09e66c706268ff3d5ace78a417",
    "add_wrap": "179fe72b1553be46d8d33b5b11bebe2c0ebc5af89d3509cb20f25bf73221c9ea",
    "double_bound": "f85be253458d43dda8fb213f460d427bacca50841ec48d1d784a44bde65f1f19",
    "mul_left": "2a3f87093d2adc7e3b47fc9231f7296baeed4fffb5a55d5a99decc609838835e",
    "mul_right": "cef1d245c4b7cd69e3486019fd6c349089182aa71da290de3692c32de559090d",
    "mul_limit": "3ecbf8c006086115a078bd12049fd85fbcbff3f405e96a40feae5a9836295c1b",
    "mul_zero": "7befd377d9ddcb4fcd315d70343c3547fb39aff5e16ddaa4ff7827e47dbbacea",
    "square_bound": "f4345e3e0c1de950cc2278855262258f8b8bc66bee55bf4db4b72fa196ddf66d",
    "square_wrap": "39584a433adb45ab86c34e019b2d955f01082b02c396006d6c793de21d6d6fe5",
    "square_clamp": "c63703537ead0addd7de05c7fc53f06502a4583494ed68479209f43bacc8b9a4",
    "div_branch": "204080484886dad829cbe797515ffc6c342c64247316e8f9ff527b3304fd6a87",
    "div_join": "ee3c8e1ca10101bca0cdb9570c5cc16f1d07a137cc7ec4898525aec72f9be92e",
    "checked_add": "0bd548f04463200bf2730e26b163d845ec5b15bf52750f4a87b5e63d16026e1b",
    "checked_mul": "dd3cace8a6827a966e4e313acaa6820e14709d3d552d7707c08a141014349914",
    "checked_sub": "22c465a2582d07b0c47c91473310f37598bd16c829c5073f72808aaab459d4f5",
    "equal": "84d5444af817c0b26cc423c976207fa9ce1d8827a998cd7e476aee342290b3ee",
    "equal_limit": "c3fb95fe07f91ecd58674a6b865fecd9beb780699b09c211b0af56a8926ac33a",
    "exclude_high": "954ef6146809add714b34e3d0e113e8c51f24897cc46fad2e57ced26a6e94f62",
    "exclude_low": "84f1237be72a1094ae53ab141f892b3927696a9bcdc572ec398e23ba53fdeeba",
    "hole": "c54b1d89532d2124e66ae85374d119a163af539beb6cb8be0a32efe74fa666d4",
    "intersection": "bcc7c2ec8d131f832ce6221fe179994bb79486622fbfb9872dcb567fbc2ad886",
    "joined_eq": "50ad8fd7e9f689ee08da69bd1b186bb216ccf6ecb48130a405d91473ba972ab2",
    "not_equal": "9bd28edef1c20f628d627b17550ace50e65fb0a0b949537210333ead5fd4f705",
    "saturating_add": "4ada3a6780b9aa3e4aee1a66111845ed81f4f953d4de705f237f636fe074ff2a",
    "saturating_mul": "b3f28d8124407cd4b2d97ae38905b3b92261e21b6d7baa1700bd39c6640d105b",
    "saturating_sub": "229e35a78a8d953354f94e9a73d9d150affc94270c0105dfa3ab2cc1462d508b",
    "self_sub": "45efd317a0c15966896e2c49e0c75e3fc931e6fb62492c6639adf5c526c2d115",
    "wrapping_add": "9758d9a08f7f61911630697c50dfa02145181e0a9980c1223d4219778051df86",
    "wrapping_mul": "863583b7616a83734af0b0414de21a26a5fbc8036a3826f49038fa570d88a7bf",
    "wrapping_sub": "a6e3c0ce6c787c91b65bdc7307dd4f877069cbf29c7b6f0b8cff4ada880d21b9",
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


def operand_oracle(name, a, b):
    # Use unbounded integers so the oracle never inherits machine wrapping.
    if name.startswith(("div_", "mod_")):
        if b == 0 and (name != "div_join" or a == 0):
            return None
        if name == "div_branch" and a == 0:
            return a
        value = (a if name == "div_numerator" else b) - (2 if name == "div_stronger" else 1)
    elif name == "sub_floor":
        return a - 6 if a >= 7 else None
    elif name.startswith("sub_"):
        left = (a & 7) if name == "sub_variable" else (8 if name == "sub_limit" else 7)
        if name not in ("sub_clamp", "sub_wrap") and left < b:
            return None
        return DATA[b] if b < len(DATA) else None
    elif name.startswith("add_"):
        if name not in ("add_clamp", "add_wrap") and a + 7 > MASK:
            return None
        value = a + {"add_left": 6, "add_limit": 8}.get(name, 7)
    elif name == "double_bound":
        value = 2 * a
    elif name.startswith("mul_"):
        if a * ((b & 7) if name == "mul_zero" else 7) > MASK:
            return None
        value = a * {"mul_left": 6, "mul_right": 7, "mul_limit": 8, "mul_zero": 2}[name]
    else:
        assert name in ("square_bound", "square_wrap", "square_clamp")
        value = a * a
    return value if 0 <= value <= MASK else None


def oracle(name, a, b):
    if name in OPERANDS:
        return operand_oracle(name, a, b)
    if name in ("equal", "not_equal"):
        return DATA[7] if a == 7 else b
    if name == "equal_limit":
        return None if a == 8 else b
    if name == "intersection":
        return DATA[a] if a == (b & 7) else b
    if name == "exclude_low":
        return a - 1 if a else b
    if name == "exclude_high":
        return a + 1 if a != MASK else b
    if name == "hole":
        return b if a == 1 else (a - 1 if a else None)
    if name == "joined_eq":
        return DATA[a] if a < 8 else None
    if name == "self_sub":
        return DATA[0]
    if name in INTERVALS:
        mode, op = name.split("_")

        def word(value):
            if mode == "saturating":
                return max(0, min(value, MASK))
            if mode == "wrapping":
                return value & MASK
            return value if 0 <= value <= MASK else None

        if op == "sub":
            index = word((a & 7) - b)
            return DATA[index] if index is not None and index < 8 else None
        if op == "add":
            value = word(a + 7)
        else:
            # The wrapping fixture saturates its first addition.
            value = word(a + 1) if mode == "checked" else min(a + 1, MASK)
            if value is not None:
                value = word(value * 7)
        return value - 7 if value is not None and value >= 7 else None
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
    if name in INTERVALS:
        edges += (MASK // 7 - 1, MASK // 7, MASK // 7 + 1, MASK - 7, MASK - 6)
    if name in OPERANDS:
        edges += (MASK // 7 - 1, MASK // 7, MASK // 7 + 1, MASK - 7, MASK - 6,
                  MASK // 2, MASK // 2 + 2, MASK // 8, MASK // 8 + 1)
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
    """Exercise both outcomes, operand orders and all six unsigned predicates."""
    import operator
    start = 52 + 14 + 5 * 24
    compare = start + 10 * 32
    assert struct.unpack_from("<4H", raw, compare) == (4, 12, 0, 11)
    exe = root / "branch"
    cases = 0
    for code, predicate in enumerate((operator.eq, operator.ne, operator.lt, operator.le, operator.gt, operator.ge), 1):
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
                # A successful product is an exact multiple of the factor.
                # For example doubling cannot produce the odd word MASK.
                high = min(product, MASK - MASK % factor) if factor else 0
                saved = 13*(product <= MASK) + 14*(high + right <= MASK) + 20*(high + right < 8)
                if not after or len(before) - len(after) != saved:
                    raise ValueError((left, factor, right, "incorrect guard count"))
                exe.write_bytes(after)
                exe.chmod(0o700)
                vectors = [(MASK, MASK), (0, 0), (1, 1), (2, 0), (MASK, 0), (0, MASK)]
                if product > MASK:
                    vectors.extend([(MASK // factor, MASK), (MASK // factor + 1, MASK)])
                for a, b in vectors:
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
            if name in INTERVALS:
                source = ROOT / "tests/fixtures/native_intervals.mncs"
            if name in OPERANDS:
                source = ROOT / "tests/fixtures/native_operands.mncs"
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
            images = [raw] if name in ("product", "overflow", "chain", "tail", "maximum", "wide", "exclude_high") else [raw, compact_image(raw)]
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
                    if name in INTERVALS or name in OPERANDS:
                        wrong = subprocess.run([args.constructor.resolve(), source, target, "0" * 64, exe],
                                               env={"PATH": ""}, timeout=120)
                        if wrong.returncode != 4 or exe.exists() or exe.is_symlink():
                            raise ValueError((name, "wrong digest accepted or output published"))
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
