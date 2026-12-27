"""Exercise the direct sealed-image Linux AMD64 construction profile."""
import argparse
import hashlib
import json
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


def seq(data):
    return {"sequence": {"values": [{"byte": {"value": b}} for b in data]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "vm", "library"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--application", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def emit(image, pin):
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

        mask = (1 << 64) - 1
        words = [0, 1, 2, 19, 37, 255, 256, 65535, 2**32, 2**63-1, 2**63, mask]
        for name, digest in PINS.items():
            path = work / name
            subprocess.run([args.compiler.resolve(), "mncs:0.2:function:mncs.compiler.live.native_chain::"+name,
                            path, ROOT / "tests/fixtures/native_chain.mncs"], check=True, stdout=subprocess.PIPE)
            raw = path.read_bytes()
            pin = bytes.fromhex(digest)
            if raw[8:40] != pin or hashlib.sha256(raw[40:]).digest() != pin:
                raise ValueError("unexpected source image")
            code = emit(raw, pin)
            if name == "checked":
                if code:
                    raise ValueError("checked arithmetic admitted")
                continue
            if name == "mix":
                if emit(raw, bytes(32)) or emit(raw[:-1], pin) or emit(raw[:-1]+bytes([raw[-1]^1]), pin):
                    raise ValueError("foreign pin or truncated input admitted")
            if code[:4] != b"\x7fELF" or len(code) > 4096:
                raise ValueError("missing native output")
            exe = work / (name + ".elf")
            exe.write_bytes(code)
            exe.chmod(0o500)
            for a in words:
                for b in words:
                    expect = (a+b)*37-a if name == "mix" else ((a-b)**2+b+19)*(a-b)
                    out = subprocess.check_output([exe], input=struct.pack("<QQ", a, b), timeout=3)
                    if out != struct.pack("<Q", expect & mask):
                        raise ValueError((name, a, b, out))
            bad = subprocess.run([exe], input=bytes(15), capture_output=True, timeout=3)
            if bad.returncode != 1 or bad.stdout:
                raise ValueError("short input accepted")
            print(name, len(code), hashlib.sha256(code).hexdigest(), len(words)**2, flush=True)
        print("foreign pin, truncation, checked arithmetic and short input refused")


if __name__ == "__main__":
    main()
