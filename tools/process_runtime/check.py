"""Fedora user-bus integration. Builds separate bindings with fixed targets."""
import argparse
from hashlib import sha256
import struct
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def process_rows(image, operation=32):
    assert image[:8] == b"MNCSVM01" and image[8:40] == sha256(image[40:]).digest()
    functions, blocks, count = struct.unpack_from("<HHH", image, 40)
    compact = bool(count & 0x8000)
    stride, op, intent = (18, 8, 5) if compact else (32, 14, 12)
    start = 52 + 14*functions + 24*blocks
    return [i + intent for i in range(start, start + stride*(count & 32767), stride)
            if image[i] == 31 and struct.unpack_from("<HH", image, i+op) == (8, operation)]


def capture_pin(image, legacy):
    # Compare every payload byte except the one newly defined ABI marker.
    # The runtime always receives the actual sealed digest.
    offsets = process_rows(image)
    assert len(offsets) == 1
    pos = offsets[0]
    assert image[pos] in (0, 8)
    assert sha256(image[40:pos] + bytes([0]) + image[pos+1:]).hexdigest() == legacy
    return image[pos] == 8


def seq(data):
    return {"sequence": {"values": [{"byte": {"value": x}} for x in data]}}


def build(path, source, *flags):
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", *flags,
                    HERE / source, "-o", path], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        build(root / "producer", "producer.c")
        build(root / "prompt", "prompt.c")
        block = bytes(range(256))
        cases = [("true", b"", 0, b"", b"")] * 5 + [
            ("prompt", b"", 0, b"?" + b"X"*4095, b"Y"*4096),
            ("false", b"", 1, b"", b""),
            ("cat", block * 16, 0, block * 16, b""),
            ("producer", b"a", 17, block[:128] * 16, block * 16),
            ("producer", b"b", 17, block[:128] * 32, block * 16),
            ("producer", b"x", 127, b"", b""),
            ("producer", b"s", 15, b"", b""),
            ("missing", b"", 0, b"", b"")]
        for i, (name, data, code, out, err) in enumerate(cases):
            target = (root if name in ("producer", "missing", "prompt") else Path("/usr/bin")) / name
            exe = root / ("bound-" + name)
            if not exe.exists():
                build(exe, "bind.c", "-DMNCS_LIVE", *(["-DMNCS_PROMPT"] if name == "prompt" else []), f'-DMNCS_PROGRAM="{target}"')
            cwd = root / str(i)
            cwd.mkdir(mode=0o700)
            inputs = root / "args"
            inputs.write_text(json.dumps([seq(bytes(exe)), seq(bytes(cwd)), seq(data)]))
            cmd = ["mncs-gen10", "call", args.vm / "tests/live/stream.mncs",
                   "--library", args.vm / "src", "--library", args.library,
                   "--module", "mncs.vm.live.stream", "--function", "exercise",
                   "--args", inputs, "--grant-process", f"process_capability={exe}",
                   "--grant-fs", f"fs_root={cwd}", "--step-budget", "10000000"]
            call = json.loads(subprocess.check_output(cmd, timeout=40))["call"]
            fields = dict(call["returned"][0]["record"]["fields"])
            trace = [e["provenance"] for e in call["effects"]]
            if not ("status=Running" in trace[1] and "path:go " in trace[2]
                    and any("status=Exited:cleanup=Some(true)" in e for e in trace)):
                raise ValueError(trace[:4]+trace[-3:])
            acks = [j for j, e in enumerate(trace) if "path:a" in e and "fs_create_file" in e]
            rounds = (len(out) + len(err)) // 1024 + 1
            if len(acks) != rounds or any(f"path:a{k} " not in trace[j] for k,j in enumerate(acks)):
                raise ValueError((i, rounds, acks))
            ack = acks[-1]
            reap = next(j for j, e in enumerate(trace) if "process_reap" in e)
            if ack >= reap or ((out or err) and not any("path:out " in e or "path:err " in e for e in trace[:ack])):
                raise ValueError("no live prefix before reap")
            if (fields["error"]["integer"]["value"] != (4 if name == "missing" else 0)
                    or fields["code"]["byte"]["value"] != code
                    or fields["signalled"]["boolean"]["value"] != (data == b"s")):
                raise ValueError((i, fields["error"], fields["code"], fields["signalled"]))
            for key, expected in (("stdout", out), ("stderr", err)):
                if (fields[key] != seq(expected)
                        or fields[key+"_truncated"]["boolean"]["value"] != (data == b"b")):
                    raise ValueError((i, key))
            print(i, name, code, len(out), len(err), rounds, ack, reap, trace[reap], flush=True)


if __name__ == "__main__":
    main()
