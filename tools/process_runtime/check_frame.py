"""Exercise compact block parameters independently of process effects."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check import seq

compiler, vm, library, cli = [Path(arg).resolve(strict=True) for arg in sys.argv[1:]]
fixture = Path(__file__).with_name("frame.mncs").read_text()
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    source = work / "frame.mncs"
    args = work / "args.json"
    for case, expected in (("sum", 80036), ("last_arm", 8), ("too_many", None)):
        text = fixture
        if case == "last_arm":
            text = text.replace("h <= a", "h > a")
        if case == "too_many":
            more = "".join(f"    let extra{i}: u64 = deadline_ms + {i};\n" for i in range(5))
            text = text.replace("    if a >= b", more + "    if a >= b")
        source.write_text(text)
        path = work / case
        result = subprocess.run([compiler, "mncs:0.2:function:mncs.compiler.frame::check",
                                 path, source], capture_output=True, timeout=30)
        if expected is None:
            assert result.returncode == 1 and not path.exists(), result
            continue
        result.check_returncode()
        image = path.read_bytes()
        assert image[:8] == b"MNCSVM01" and sha256(image[40:]).digest() == image[8:40]
        nf, nb, tag = struct.unpack_from("<3H", image, 40)
        assert nf == 1 and tag == 32768 + 39
        params = [struct.unpack_from("<HH", image, 66 + 24*i) for i in range(nb)]
        assert params[0] == (0, 4) and params.count((16, 12)) == 24, params
        args.write_text(json.dumps([seq(image), seq(image[8:40]), seq(b"guest"), seq(b"."),
                                    {"boolean": {"value": False}}]))
        reply = subprocess.run([cli, "call", vm / "tests/live/paged.mncs",
                                "--library", vm / "src", "--library", vm / "profiles/paged",
                                "--library", library, "--module", "mncs.vm.live.paged",
                                "--function", "progress", "--args", args,
                                "--step-budget", "100000000"], capture_output=True, timeout=600)
        if reply.returncode:
            raise ValueError((reply.stdout[-1400:], reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [v["integer"]["value"] for v in call["returned"][0]["sequence"]["values"]]
        assert values == [0, 0, expected] and not call.get("effects"), call
        print(case, image[8:40].hex(), values, flush=True)
