"""Fedora live guest qualification, with independent workspace and target grants."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
from check import build, seq

PIN = "4608d06057e86f5bdc881ce0d5115c762d4f383827a297e6e38894e55a0e1026"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "vm", "library"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        image = root / "progress"
        subprocess.run([args.compiler.resolve(), "mncs:0.2:function:mncs.vm.live.window::progress",
                        image, args.library / "std/process.mncs", args.vm / "tests/live/window.mncs"],
                       check=True, stdout=subprocess.PIPE)
        raw = image.read_bytes()
        if raw[8:40].hex() != PIN:
            raise ValueError("unexpected progress image")

        def run(tag):
            private = root / str(tag)
            private.mkdir(mode=0o700)
            work = private / "work"
            work.mkdir(mode=0o700)
            target, exe = private / "writer", private / "adapter"
            build(target, "tagged.c", f"-DTAG={tag}")
            build(exe, "bind.c", "-DMNCS_LIVE", f'-DMNCS_PROGRAM="{target}"')
            inputs = private / "args"
            inputs.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(exe)),
                                          seq(bytes(work)), {"boolean": {"value": True}}]))
            cmd = ["mncs-gen10", "call", args.vm / "tests/live/bound.mncs", "--library",
                   args.vm / "src", "--library", args.library, "--module", "mncs.vm.live.bound",
                   "--function", "lifecycle", "--args", inputs, "--step-budget", "100000000",
                   "--grant-process", f"process_capability={exe}", "--grant-fs", f"fs_root={work}"]
            call = json.loads(subprocess.check_output(cmd, timeout=180))["call"]
            values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
            trace = [e["provenance"] for e in call["effects"]]
            events = [e for e in trace if "process:" in e or "fs_create_file" in e]
            polls = [i for i,e in enumerate(events) if "process_observe:" in e]
            acks = [i for i,e in enumerate(events) if "path:a" in e]
            if (values[:4] != [0,5,0,0] or values[4] != 1024 or len(acks) != 9
                    or not (polls[0] < acks[0] < polls[2] and acks[1] < polls[3])
                    or "status=Exited:cleanup=Some(true)" not in events[-1]):
                raise ValueError((values, events))
            for name in ("out","err"):
                if (work / name).read_bytes() != bytes([tag]) * 4096:
                    raise ValueError("workspace cross-talk")
            return dict(tag=tag, result=values, events=events,
                        start=(work/"go").stat().st_mtime_ns, end=(work/"a8").stat().st_mtime_ns)

        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = list(pool.map(run, [65, 90]))
        overlap = min(r["end"] for r in runs) - max(r["start"] for r in runs)
        if overlap <= 0:
            raise ValueError("runs did not overlap")
        print(json.dumps(dict(pin=PIN, overlap_ns=overlap, runs=runs)))


if __name__ == "__main__":
    main()
