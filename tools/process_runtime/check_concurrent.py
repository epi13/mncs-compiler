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
    parser.add_argument("--prompt", action="store_true")
    args = parser.parse_args()
    fixture = "prompt" if args.prompt else "window"
    pin = "6ebefb44dcf6b3fb1b85ce03c6109d6bb4f87d931e5e253e9b9dc4acdc9a4a8b" if args.prompt else PIN
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        image = root / "progress"
        subprocess.run([args.compiler.resolve(), f"mncs:0.2:function:mncs.vm.live.{fixture}::progress",
                        image, args.library / "std/process.mncs", args.vm / f"tests/live/{fixture}.mncs"],
                       check=True, stdout=subprocess.PIPE)
        raw = image.read_bytes()
        if raw[8:40].hex() != pin:
            raise ValueError("unexpected progress image")

        def run(tag):
            private = root / str(tag)
            private.mkdir(mode=0o700)
            work = private / "work"
            work.mkdir(mode=0o700)
            target, exe = private / "writer", private / "adapter"
            if args.prompt:
                build(target, "prompt.c")
            else:
                build(target, "tagged.c", f"-DTAG={tag}")
            build(exe, "bind.c", "-DMNCS_LIVE", *(["-DMNCS_PROMPT"] if args.prompt else []), f'-DMNCS_PROGRAM="{target}"')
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
            if (values[:4] != [0,5,0,0] or values[4] != (1 if args.prompt else 1024) or len(acks) != 9
                    or not (polls[0] < acks[0] < polls[2] and acks[1] < polls[3])
                    or "status=Exited:cleanup=Some(true)" not in events[-1]):
                raise ValueError((values, events))
            for name in ("out","err"):
                expected = bytes([tag]) * 4096
                if args.prompt:
                    expected = b"?" + b"X"*4095 if name == "out" else b"Y"*4096
                if (work / name).read_bytes() != expected:
                    raise ValueError("workspace cross-talk")
            return dict(tag=tag, result=values, events=events,
                        start=(work/"go").stat().st_mtime_ns, end=(work/"a8").stat().st_mtime_ns)

        with ThreadPoolExecutor(max_workers=2) as pool:
            runs = list(pool.map(run, [65, 90]))
        overlap = min(r["end"] for r in runs) - max(r["start"] for r in runs)
        if overlap <= 0:
            raise ValueError("runs did not overlap")
        print(json.dumps(dict(pin=pin, overlap_ns=overlap, runs=runs)))


if __name__ == "__main__":
    main()
