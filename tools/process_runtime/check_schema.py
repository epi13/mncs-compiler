"""One pinned VM guest calls both standard process_run result schemas."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from check import build, seq, process_rows

compiler, vm, library = [Path(x).resolve() for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    target = root / "producer"
    build(target, "producer.c")
    # A small capture wrapper selects 32-byte rows. The mixed guest
    # below selects compact 18-byte rows.
    source = (vm / "tests/live/pages.mncs").read_text().split("    let data:")[0]
    wide = root / "pages.mncs"
    wide.write_text(source.replace("result: u64", "result: proc.ProcessCapture")
                    + "    return proc.capture(req);\n}\n")
    output = root / "wide.bin"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.pages::collect", output,
                    library / "std/process.mncs", wide], check=True)
    small = output.read_bytes()
    assert small[8:40].hex() == "dcb060accffc4673fe3abab6613aaa8a9f3dbf99a211b8a06da8922b62f3bd61"
    assert not small[45] & 128 and [small[i] for i in process_rows(small)] == [8]
    image = root / "mixed.bin"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.mixed::collect", image,
                    library / "std/process.mncs", vm / "tests/live/mixed.mncs"], check=True)
    raw = image.read_bytes()
    assert raw[8:40].hex() == "111ee0193365853ca4df0550d1904edcc067b85f74b8517b09d46ce2d084f3d4"
    rows = process_rows(raw)
    print("process rows", [(i, raw[i]) for i in rows], flush=True)
    assert sorted(raw[i] for i in rows) == [0, 8]
    for case, expected in (("mixed", [0, 2, 32767]), ("denied", [3, 1]), ("unknown", [7, 1])):
        data = bytearray(raw)
        if case == "unknown":
            for i in rows:
                data[i] = 99
            data[8:40] = sha256(data[40:]).digest()
        work = root / case
        work.mkdir(mode=0o700)
        args = root / "args"
        args.write_text(json.dumps([seq(data), seq(data[8:40]), seq(bytes(target)),
                                    seq(bytes(work)), {"boolean": {"value": case != "denied"}}]))
        cmd = ["mncs-gen10", "call", vm / "tests/live/bound.mncs", "--library",
               vm / "src", "--library", library, "--module", "mncs.vm.live.bound",
               "--function", "automatic", "--args", args, "--step-budget", "100000000",
               "--grant-process", f"process_capability={target}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=180)
        if reply.returncode:
            raise ValueError((reply.stdout[:2400],reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = call.get("effects", [])
        print(case, values, len(events), flush=True)
        assert values == expected and not list(work.iterdir())
        assert len(events) == (2 if case == "mixed" else 0)
        assert all(e["target"] == str(target) for e in events)
