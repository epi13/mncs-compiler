"""Two streaming targets through one bytecode guest and process grant."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from check import build, seq

compiler, vm, library = [Path(x).resolve() for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    image = root / "image"
    subprocess.run([compiler, "mncs:0.2:function:mncs.vm.live.lanes::pair", image,
                    library / "std/process.mncs", vm / "tests/live/lanes.mncs"], check=True)
    raw = image.read_bytes()
    assert raw[8:40].hex() == "6ec7de13099ccb087466a56c5bd2b0a59f178f03420be01910daea447e50cb4e"
    target, adapter = root / "target", root / "adapter"
    build(target, "duplex.c", "-DREQUIRE_ARGS")
    build(adapter, "bind.c", "-DMNCS_LIVE", "-DMNCS_PAIR", "-DMNCS_PAIR_ARGS", "-DMNCS_PROMPT",
          f'-DMNCS_PROGRAM="{target}"')
    restricted = root / "restricted"
    build(restricted, "bind.c", "-DMNCS_LIVE", "-DMNCS_PAIR", "-DMNCS_PROMPT",
          f'-DMNCS_PROGRAM="{target}"')
    denial = root / "denial"
    denial.mkdir(mode=0o700)
    (denial / "go").write_bytes(bytes([1]))
    for name in ("0o", "0e", "0m", "0a"):
        (denial / name).touch(mode=0o600)
    for binary, arg in ((restricted, "extra"), (adapter, "%"), (adapter, "%x"),
                        (adapter, "$HOME")):
        reply = subprocess.run([binary, "0", arg], cwd=denial, timeout=8,
                               stdin=subprocess.DEVNULL, capture_output=True)
        assert reply.returncode == 111 and not reply.stdout
        assert not (denial / "0m").read_bytes()
    for allow in (True, False):
        work = root / str(allow)
        work.mkdir(mode=0o700)
        args = root / "args"
        args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(adapter)),
                                    seq(bytes(work)), {"boolean": {"value": allow}}]))
        cmd = ["mncs-gen10", "call", vm / "tests/live/bound.mncs", "--library",
               vm / "src", "--library", library, "--module", "mncs.vm.live.bound",
               "--function", "lanes", "--args", args, "--step-budget", "100000000",
               "--grant-process", f"process_capability={adapter}", "--grant-fs", f"fs_root={work}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=180)
        if reply.returncode:
            raise ValueError((reply.stdout[:1200],reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = [e["provenance"] for e in call["effects"] if "process:" in e["provenance"]]
        print(allow,values,events[:3],events[-2:],[(p.name,p.stat().st_size) for p in work.iterdir()],flush=True)
        assert sum("process:start:" in e for e in events) == 2
        assert sum("process_reap:" in e for e in events) == 2
        assert all("cleanup=Some(true)" in e for e in events if "process_reap:" in e)
        if allow:
            assert values == [1,5,17,1,64,64,1,1,65,97]
            for lane, tag in (("0",b"A"),("1",b"B")):
                assert (work/(lane+"o")).read_bytes() == tag*4096
                assert (work/(lane+"e")).read_bytes() == tag.lower()*4096
        else:
            assert values == [3,7]
