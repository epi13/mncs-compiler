"""Exercise the foreground application grant on a real Linux PTY."""
import fcntl
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time

cli, stdlib = [Path(s).resolve() for s in sys.argv[1:]]
base = Path(__file__).resolve().parent


def attach():
    os.setsid()
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def resize(fd, rows, cols):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def exercise(command, fail):
    master, slave = os.openpty()
    resize(slave, 24, 80)
    before = termios.tcgetattr(slave)
    data = bytearray()
    p = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, preexec_fn=attach)
    try:
        def until(marker):
            deadline = time.monotonic() + 120
            while marker not in data:
                if select.select([master], [], [], .1)[0]:
                    data.extend(os.read(master, 4096))
                elif p.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError((marker, p.poll(), data[-900:]))
        until(b"READY")
        if termios.tcgetattr(slave)[3] & (termios.ICANON | termios.ECHO):
            raise RuntimeError("not in raw mode")
        resize(slave, 27, 91)
        until(b"SEND")
        packet = b"\x1b[A\xc3\xa9\x03"
        os.write(master, packet)
        until(packet)
        code = p.wait(timeout=30)
        while select.select([master], [], [], 0)[0]:
            data.extend(os.read(master, 4096))
        if termios.tcgetattr(slave) != before:
            raise RuntimeError("terminal state was not restored")
        if fail:
            if code != 3 or b"bound" not in data:
                raise RuntimeError((code, data[-500:]))
        elif code or not data.endswith(b"OK"):
            raise RuntimeError((code, data[-500:]))
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp) / "probe.json"
    app.write_text(json.dumps(dict(schema_version="mncs.native-application/1",
        application_identity="proof.terminal", module="proof.terminal", entry_function="run",
        source=str(base / "terminal_probe.mncs"), profile="0.19", terminal="foreground",
        libraries=[str(base / "library"), str(stdlib / "library")],
        required_capabilities=["terminal"])))
    command = [cli, "run-app", app, "--cache-dir", tmp]
    grant = ["--grant-terminal", "terminal"]
    for options in ([], ["--grant-structured", "terminal"], grant, grant + grant):
        r = subprocess.run(command + options, input=b"", capture_output=True, timeout=30)
        if r.returncode != 2:
            raise RuntimeError((options, r.returncode, r.stderr[-500:]))
    exercise(command + grant, False)
    exercise(command + grant + ["--", "trap"], True)
print("Verified terminal grants, raw mode, timeout, resize, input, flush and restoration")
