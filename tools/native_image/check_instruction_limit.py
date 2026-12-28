"""Execute compact blocks across the old 110 and current 128 instruction limits."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def request(count, duplicate=False):
    # One u64 input, compact logical slots, one block returning the final
    # literal. Every previous definition is dead and can reuse a frame slot.
    body = struct.pack("<6H7H12H", 1, 1, 32768 + count, 0, 1, 0,
                       0, 1, 256, 0, 1, 0, 0,
                       0, 1, 0, count, 0, 256 + count, 0, 0, 0, 0, 0, 0)
    for i in range(count):
        dst = i if duplicate and i == count - 1 else i + 1
        body += struct.pack("<BB6x5H", 1, dst, 0, 0, 0, 3 + 16 * 64, i + 17)
    body += struct.pack("<3Q", 0, 42, 0)
    pin = hashlib.sha256(body).digest()
    image = b"MNCSVM01" + pin + body
    return struct.pack("<Q", len(image)) + image + struct.pack("<Q", 32) + pin


def check(emitter):
    with tempfile.TemporaryDirectory() as directory:
        req = Path(directory) / "request"
        exe = Path(directory) / "result"
        for n, duplicate in [(110, False), (111, False), (128, False),
                             (129, False), (128, True)]:
            req.write_bytes(request(n, duplicate))
            code = subprocess.check_output([emitter, req], timeout=10)
            if n > 128 or duplicate:
                if code:
                    raise ValueError(("invalid block accepted", n, duplicate))
                continue
            if not code:
                raise ValueError(("valid block refused", n))
            exe.write_bytes(code)
            exe.chmod(0o700)
            if subprocess.check_output([exe], input=bytes(8), timeout=3) != struct.pack("<Q", n + 16):
                raise ValueError(("wrong final definition", n))
    print("110/111/128 executed, 129 and duplicate final definition refused")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
