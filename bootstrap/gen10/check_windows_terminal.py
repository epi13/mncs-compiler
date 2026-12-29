"""Run the real CLI in a disposable Windows console, separate from the CI shell."""
import ctypes as ct
from ctypes import wintypes as win
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

kernel = ct.WinDLL("kernel32", use_last_error=True)
base = Path(__file__).resolve().parent
cli, library = [Path(p).resolve(strict=True) for p in sys.argv[1:]]


class Key(ct.Structure):
    _fields_ = [("down", win.BOOL), ("repeat", win.WORD), ("vk", win.WORD),
                ("scan", win.WORD), ("character", win.WCHAR), ("state", win.DWORD)]


class Record(ct.Structure):
    # KEY_EVENT_RECORD fills the largest member of the INPUT_RECORD union.
    _fields_ = [("kind", win.WORD), ("key", Key)]


class Coord(ct.Structure):
    _fields_ = [("x", ct.c_short), ("y", ct.c_short)]


def check(ok):
    if not ok:
        raise ct.WinError(ct.get_last_error())


def mode(handle):
    result = win.DWORD()
    check(kernel.GetConsoleMode(handle, ct.byref(result)))
    return result.value


def exercise(app, root, trap):
    inp = os.open("CONIN$", os.O_RDWR | os.O_BINARY)
    out = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    try:
        i, o = [win.HANDLE(msvcrt.get_osfhandle(fd)) for fd in (inp, out)]
        before = mode(i), mode(o)
        # Use a fresh row so the second case cannot read stale output.
        start = Coord(0, int(trap))
        check(kernel.SetConsoleCursorPosition(o, start))
        check(kernel.FlushConsoleInputBuffer(i))
        args = [cli, "run-app", app, "--cache-dir", root, "--grant-terminal", "terminal"]
        if trap:
            args += ["--", "trap"]
        with subprocess.Popen(args, stdin=inp, stdout=out, stderr=subprocess.PIPE) as child:
            try:
                deadline = time.monotonic() + 120
                while mode(i) & 7:  # processed, line, echo
                    if child.poll() is not None:
                        raise RuntimeError((child.returncode, child.stderr.read()[-800:]))
                    if time.monotonic() >= deadline:
                        raise TimeoutError("console did not enter raw mode")
                    time.sleep(0.01)
                event = Record(1, Key(1, 1, 0, 0, "\u00e9", 0))
                n = win.DWORD()
                check(kernel.WriteConsoleInputW(i, ct.byref(event), 1, ct.byref(n)))
                if n.value != 1:
                    raise RuntimeError("console did not accept the key")
                _, err = child.communicate(timeout=30)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        if (mode(i), mode(o)) != before:
            raise RuntimeError("input or output mode changed after CLI exit")
        if child.returncode != (3 if trap else 0) or (trap and b"bound" not in err):
            raise RuntimeError((child.returncode, err[-800:]))
        expected = "\u00e9" if trap else "\u00e9OK"
        buf = ct.create_unicode_buffer(len(expected) + 1)
        check(kernel.ReadConsoleOutputCharacterW(o, buf, len(expected), start, ct.byref(n)))
        if n.value != len(expected) or buf.value != expected:
            raise RuntimeError((buf.value, expected))
    finally:
        os.close(out)
        os.close(inp)


if ct.sizeof(Record) != 20:
    raise RuntimeError("unexpected Win32 INPUT_RECORD layout")
with tempfile.TemporaryDirectory() as tmp:
    app = Path(tmp) / "probe.json"
    app.write_text(json.dumps(dict(
        schema_version="mncs.native-application/1", application_identity="proof.windows-terminal",
        source=str(base / "windows_terminal.mncs"), profile="0.19",
        module="proof.windows_terminal", entry_function="run", terminal="foreground",
        libraries=[str(base / "library"), str(library)], required_capabilities=["terminal"])))
    kernel.FreeConsole()
    check(kernel.AllocConsole())
    try:
        for trap in (False, True):
            exercise(app, tmp, trap)
    finally:
        kernel.FreeConsole()
