"""Check the compact instruction boundary and every redirected addition."""
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def check(compiler, work, n, repeat):
    source = work / "sum.mncs"
    body = "".join(f"    let x{i+1}: u64 = x{i if i else ''} + {1 if repeat else i+1};\n"
                   for i in range(n))
    source.write_text("mncs 0.19;\nmodule test.literals;\nfn add(x: u64) -> (result: u64) {\n"
                      + body + f"    return x{n};\n}}\n")
    path = work / f"{n}-{repeat}.bin"
    run = subprocess.run([compiler, "mncs:0.2:function:test.literals::add", path, source],
                         capture_output=True, timeout=30)
    if n == 65 and not repeat:
        assert run.returncode == 1 and not path.exists(), run
        return
    run.check_returncode()
    image = path.read_bytes()
    assert image[:8] == b"MNCSVM01" and sha256(image[40:]).digest() == image[8:40]
    nf, nb, tag, nargs, calls, regions = struct.unpack_from("<6H", image, 40)
    assert (nf, nb, nargs, calls, regions) == (1, 2, 0, 1, 0)
    if n == 64:
        # These two pins predate literal sharing, even for 64 copies of 1.
        assert tag == 32768 + 128
        assert image[8:40].hex() == (
            "5e639d86d9be064832c12e7aae76fc5039b33cbd3a0d454b2045aa7c673b5071" if repeat else
            "8ed499d90691cdb4cdb30012b2d5675be158bafa42fcd91c401cedc38739ed92")
        return
    assert tag == 32768 + 66
    assert struct.unpack_from("<6H", image, 66) == (0, 1, 0, 66, 0, 256 + 130)
    code = 52 + 14 * nf + 24 * nb
    assert struct.unpack_from("<8B5H", image, code) == (1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1027, 1)
    for i in range(1, 66):
        row = struct.unpack_from("<8B5H", image, code + 18 * i)
        assert row == (3, 2*i, 2*i-2, 1, 0, 1, 1, 0, 0, 0, 0, 1027, 0), row


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        for count in (64, 65):
            for repeated in (False, True):
                check(Path(sys.argv[1]).resolve(strict=True), Path(folder), count, repeated)
    print("compact literal boundary passed")
