"""Exercise the direct sealed-image Linux AMD64 construction profile."""
import argparse
import hashlib
import json
import random
from pathlib import Path
import struct
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PINS = {
    "mix": "196c837af001c555f64355b709306df817be345b8f1a6071b4b93e8547e70389",
    "reuse": "e490e726bf8176ab96605608cb89df3fbed1b91200e8a7b680613f53869c42d3",
    "checked": "b504098de16ddf88c7c830a82b84f4a6663f72e95bfba7822fe854fb7c813cdf",
}


BRANCH = {
    "fold": "4ee5188e9dab4fb8b84445ee5880e7f3acee70d10e60a97fbfb37a143db9f4b2",
    "distance": "95b633cc6a5a7c2471cc17f9dc500638f05180f0904f3ab2126047ca35c78357",
    "maximum": "9e77b643590f6c37f67fb943f2ff2f399979b97684c63dc2e7225afd1a3259de",
    "classify": "0cbbdd617ad0715aa7d3e3e4f48004ca821deaa0335b933f0087150e3268f85e",
    "flags": "16fba4dac8375b71c612ae180952bd662ca799109e6adf29cebb739e490c9bfa",
}


CALLS = {
    "power": "ef69fd17a5160be524c94b23593d31eeb10e6eddbc7487d5dc22fe929ed1ce6b",
    "combine": "2a637eacf3b0b7943155d02471789aa5914d86f109066e289da2a915ee976693",
    "nested": "45d11c7372cb73b2eb8a7c51140340e05bf2b883b047c24b13efb1c05107f789",
    "choose": "a94d18e61a45964695a4259123482da8ac4a48f488eb118e4c8d910070b6feb0",
}


ARITH = {
    "clamp": "6a2c95f646190edf7c41640dea9ba173cd4c4978a8d12f95901984042bca0baa",
    "difference": "4af0c86bc7577f6e2f6571d425ca30e0d3973fa005f692fc4535e34edd270676",
    "mask": "b1c3632a70393f62b27810f4cfca298616c6740b7e69a2fedf02c3e3fc63d988",
    "predicate": "0cbe30b94818994713904fef314531b0b66336bc5b4eec3ec26f72b24fa7c9ff",
    "product": "d50c28ed4ec3e6831f7a14bb0bf78f7e9dc1aa18df51576f13362bcde16ced67",
    "quotient": "3ffc4053713502d9843dd23f8d8c0546e1ee9bd7360e431587a9a0aac1d2e34a",
    "remainder": "007d9b378964d2b02cebf40c9166e6a40c17c3128f3bf237d4a1955511d22f06",
    "shift": "0f8087a2267bed9119ef81e339d5dfc3fed266ee790bf92e2c658d28363e081b",
    "truth": "12225a285f4625e561c34ab928791d6d349001d1fd670bbe216854571728f9e9",
}

IMAGES = PINS | BRANCH | CALLS | ARITH


def fixture(name):
    if name in ARITH:
        return "arith"
    if name in CALLS:
        return "calls"
    return "native_branch" if name in BRANCH else "native_chain"


EXPECTED = {
    "clamp": "ef898c350219ea4f08f6547d80e273a712fe8ee967859bad3bae3b3985068d86",
    "difference": "e52cf71afdcfde8f808bb5b45490b752641e19184390125f518efbf2edd6fe30",
    "mask": "e5c8743e025a63ff9e7ef7c0c5b175e9dffd13c8956cea6cd7d4f437e5659e75",
    "predicate": "aa7a1cf50de6544715bb35cfe3a7fb6c062bfbbc15e88154287145b681bfdec2",
    "product": "420dfc66712ee9f5f82e23a90f92090ac5f14f334382d4bfa3077a5155bb6f42",
    "quotient": "e09d021deb49016acbe031460211e3457bd1584642e955048a5de68a1884724e",
    "remainder": "164ecb02bbc46bf2ae8d7db5674a66ef36c2861539951a098e0337265c1a7891",
    "shift": "7816ad10481e4fbb7d6650879771424f52f29dd3ea0c0ab6a459b85f06e6db1e",
    "truth": "994168ec0b46fd77b46efa0185cc56d37cf240751a7ebbeb77a9252af7c3d1ae",
    "power": "22a8fc8c36130171982593c9b83b791b6ec43a32270d432c0a69b292af2f050e",
    "combine": "ee70346b50c590832c8cfc53619ab566ac64df02361d67db3d77e30b677c6397",
    "nested": "31c80d9fbb03857698be877116b3b3d6142b3349b598f586189a552dcbd48b20",
    "choose": "d1cedd11c5ae70d05123ebca7978054a49353d38261471f2d866db7cc9d8a890",
    "fold": "058b86f45b3a302363b1c06af9a22bb35ece83d8c21b9a955f17d1340e688ab0",
    "checked": "93f77406ab1d971523c2b6dd03115f0be1418cac191df0debf8f8aaf259cdc92",
    "distance": "5283d774dedd1ca8884fa0ce63100f514a0577ba7a56a153a3b392e18dea91cc",
    "maximum": "a301f594ee71955b42ca87c11ac2ea21597e6cbdeec4bdd5861311d8bf8f1c04",
    "classify": "3131e4f98a3938b983b654f744069f60a8bcd1556724cd36d5e73386fda9554d",
    "flags": "5fa8680f570d245b9557d16c1cea703b26824b7a8ac1556d4b5e9c08975d32e9",

    "mix": "db96be292bd0dab367bb9dcbc926a343dc895ea3e220a27b83674a76b0d56ddd",
    "reuse": "e86b0dd196e82fbd93b7c0fc817c1b5d15f0be991e319e2ce2572ef38091e3b8",
}


def qualify(name, code, folder):
    digest = hashlib.sha256(code).hexdigest()
    if digest != EXPECTED[name]:
        raise ValueError((name, len(code), digest))
    exe = folder / name
    exe.write_bytes(code)
    exe.chmod(0o500)
    mask = (1 << 64) - 1
    words = [0, 1, 2, 19, 37, 255, 256, 65535, 2**32, 2**63-1, 2**63, mask]
    pairs = [(a, b) for a in words for b in words]
    rng = random.Random(20)
    pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(1024))
    for a, b in pairs:
        if ((name == "checked" and a+b > mask)
                or (name == "difference" and a < b)
                or (name == "product" and a*b > mask)
                or (name in ("quotient", "remainder") and b == 0)):
            failed = subprocess.run([exe], input=struct.pack("<QQ", a, b),
                                    capture_output=True, timeout=3)
            if failed.returncode != 2 or failed.stdout:
                raise ValueError(("arithmetic failure", name, a, b, failed))
            continue
        value = {
            "difference": a-b,
            "product": a*b,
            "quotient": a//b if b else None,
            "remainder": a%b if b else None,
            "clamp": min(mask,a+b) ^ max(0,a-b) ^ min(mask,a*b),
            "mask": a ^ b,
            "shift": (a << (b%64)) | (a >> (b%64)),
            "predicate": a if a >= b and (b or a == 0) else b,
            "truth": a if a == 0 else b,
            "checked": a+b,
            "fold": a,
            "power": a*b**6,
            "combine": b*(a*b+a)+b+a,
            "nested": a*b+b,
            "choose": max(a,b)-b,
            "mix": (a+b)*37-a,
            "reuse": ((a-b)**2+b+19)*(a-b),
            "distance": abs(a-b),
            "maximum": max(a,b),
            "classify": 10 if a == b else 20 if a > b else 30,
            "flags": int(a != b) + 2*int(a <= b),
        }[name]
        if name == "fold":
            for i in range(7):
                value = (value*b + i) & mask
        out = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
        if out != struct.pack("<Q", value & mask):
            raise ValueError((a, b, out))
    for n in range(16):
        short = subprocess.run([exe], input=bytes(n), capture_output=True, timeout=3)
        if short.returncode != 1 or short.stdout:
            raise ValueError(("short record admitted", n))
    print(name, len(code), digest, len(pairs), "16 short records refused", flush=True)


def seq(data):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in data]}}


def check_edges(emit, raw, work):
    # The pinned distance image has one function, five 24-byte blocks
    # and three 32-byte instructions. Reseal each change so these tests
    # exercise lowering beyond the ordinary payload identity check.
    block = 66
    instr = block + 5*24
    args = instr + 3*32

    def changed(edits):
        image = bytearray(raw)
        for offset, value in edits:
            struct.pack_into("<H", image, offset, value)
        image[8:40] = hashlib.sha256(image[40:]).digest()
        return emit(bytes(image), bytes(image[8:40]))

    for offset, value in [
        (block+12, 0),        # backward edge
        (block+14, 5),        # missing target
        (block+18, 1),        # wrong arity
        (block+10, 0),        # integer condition
        (block+24+10, 256),   # return outside this block's live slots
        (instr+10, 7),        # unknown unsigned comparison
        (args, 2),            # boolean supplied as a u64 parameter
        (args, 64),           # out-of-range argument
    ]:
        if changed([(offset, value)]):
            raise ValueError(("invalid control flow accepted", offset, value))

    # Move (b,a) onto (a,b). Sequential writes would lose the old a.
    swapped = changed([(block+24, 0), (instr+32+4, 0), (instr+32+6, 1)])
    if not swapped:
        raise ValueError("overlapping transfer refused")
    exe = work / "overlap"
    exe.write_bytes(swapped)
    exe.chmod(0o500)
    for a, b in [(1, 9), (2**63, 2**64-1), (18, 3)]:
        out = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
        if out != struct.pack("<Q", abs(a-b)):
            raise ValueError(("overlap", a, b, out))
    print("8 malformed images refused and 3 overlapping transfers verified", flush=True)


def check_scalar(emit, raw):
    # The predicate fixture starts with compare, not, constant, compare.
    start = 52 + 14 + 2*24
    for offset, value in [
        (32+4, 0),        # Boolean not on a u64
        (32+22, 1027),    # Boolean not with integer result
        (6*32+10, 1),     # invalid Boolean operator
        (6*32+6, 1),      # integer argument to Boolean or
    ]:
        data = bytearray(raw)
        struct.pack_into("<H", data, start+offset, value)
        data[8:40] = hashlib.sha256(data[40:]).digest()
        if emit(bytes(data), bytes(data[8:40])):
            raise ValueError(("invalid predicate", offset, value))
    print("4 malformed Boolean expressions refused", flush=True)


def check_calls(emit, raw):
    # combine contains two functions with four blocks and five instructions.
    block = 52 + 2*14
    call = block + 4*24
    args = call + 5*32
    for offset, value in [
        (call+14, 0),       # recursion
        (call+14, 2),       # nonexistent callee
        (call+20, 1),       # arity
        (call+18, 4),       # arguments outside table
        (args, 2),          # use before definition
        (call+22, 17),      # boolean result
        (66+2, 1),          # incompatible helper signature
        (66+6, 1),          # overlapping function ranges
        (block+8, 1),       # branch into a helper without a call
    ]:
        data = bytearray(raw)
        struct.pack_into("<H", data, offset, value)
        if offset == block+8:
            struct.pack_into("<H", data, block+12, 2)
            struct.pack_into("<H", data, block+18, 2)
        data[8:40] = hashlib.sha256(data[40:]).digest()
        if emit(bytes(data), bytes(data[8:40])):
            raise ValueError(("invalid call", offset, value))
    print("9 malformed calls and frame boundaries refused", flush=True)


def check_loop(emit, raw, work):
    # The last eight bytes declare the sole region. Reseal each mutation.
    def changed(offset, value):
        data = bytearray(raw)
        struct.pack_into("<H", data, offset, value)
        data[8:40] = hashlib.sha256(data[40:]).digest()
        return emit(bytes(data), bytes(data[8:40]))

    assert struct.unpack_from("<4H", raw, -8) == (1, 8, 0, 0)
    for offset, value in [(-8, 0), (-8, 2), (-6, 0), (-2, 1), (64, 0)]:
        if changed(offset, value):
            raise ValueError(("invalid region", offset, value))
    exe = work / "exhausted"
    exe.write_bytes(changed(-6, 7))
    exe.chmod(0o500)
    failed = subprocess.run([exe], input=bytes(16), capture_output=True, timeout=3)
    if failed.returncode != 3 or failed.stdout:
        raise ValueError(("iteration budget", failed))
    print("5 invalid regions refused and header budget enforced", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "vm", "library"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--application", action="store_true")
    mode.add_argument("--emitter", type=Path, help="exercise the admitted native raw emitter")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def emit(image, pin):
            if args.emitter:
                request = work / "request"
                request.write_bytes(struct.pack("<Q", len(image))+image+struct.pack("<Q", len(pin))+pin)
                return subprocess.check_output([args.emitter.resolve(), request], timeout=10)
            if args.application:
                cmd = ["mncs-gen10", "run-app", HERE / "filter.json", "--library", ROOT / "src",
                       "--library", args.vm / "src", "--library", args.library,
                       "--step-budget", "10000000", "--", pin.hex()]
                result = subprocess.run(cmd, input=image, capture_output=True, timeout=90)
                if result.returncode:
                    if result.returncode not in (3, 4) or result.stdout or result.stderr not in (b"P", b"E"):
                        raise ValueError((result.returncode, result.stderr[:500]))
                    return b""
                return result.stdout
            inputs = work / "args"
            inputs.write_text(json.dumps([seq(image), seq(pin)]))
            cmd = ["mncs-gen10", "call", HERE / "emit.mncs", "--library", ROOT / "src",
                   "--library", args.vm / "src", "--library", args.library,
                   "--module", "mncs.compiler.native_image.v1", "--function", "emit",
                   "--args", inputs, "--step-budget", "10000000"]
            call = json.loads(subprocess.check_output(cmd, timeout=90))["call"]
            return bytes(b["byte"]["value"] for b in call["returned"][0]["sequence"]["values"])

        (work / "executables").mkdir()
        for name, digest in IMAGES.items():
            stem = fixture(name)
            path = work / name
            subprocess.run([args.compiler.resolve(), f"mncs:0.2:function:mncs.compiler.live.{stem}::{name}",
                            path, ROOT / "tests/fixtures" / (stem+".mncs")], check=True, stdout=subprocess.PIPE)
            raw = path.read_bytes()
            pin = bytes.fromhex(digest)
            if raw[8:40] != pin or hashlib.sha256(raw[40:]).digest() != pin:
                raise ValueError("unexpected source image")
            code = emit(raw, pin)
            qualify(name, code, work / "executables")
            if name == "mix":
                if emit(raw, bytes(32)) or emit(raw[:-1], pin) or emit(raw[:-1]+bytes([raw[-1]^1]), pin):
                    raise ValueError("foreign pin or truncated input admitted")
            if name == "predicate":
                check_scalar(emit, raw)
            if name == "combine":
                check_calls(emit, raw)
            if name == "fold":
                check_loop(emit, raw, work)
            if name == "distance":
                check_edges(emit, raw, work)
        print("foreign pin, truncation, malformed edges refused")


if __name__ == "__main__":
    main()
