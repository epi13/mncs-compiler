"""Run the pinned Media PNG integration without retries on Linux."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

cli, media, stdlib = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
retry = """    // Retry only ambiguous zero exits for these pure stdin-to-stdout tools.
    iterate i up_to 64 carrying attempts: u64 = 0 {
        let p: ProcessCapture = process_run(req);
        if p.duration_ms > 2000 || p.success || !p.has_exit_code || p.exit_code != 0 || p.timed_out || p.stdout_truncated || p.stderr_truncated { return p; }
        next attempts = attempts + 1;
    }
"""
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    work = root / "mncs-media"
    for directory in ("native", "src", "tests/fixtures"):
        shutil.copytree(media / directory, work / directory)
    shutil.copytree(stdlib / "library", root / "mncs-stdlib/library")
    source = work / "native/codec.mncs"
    text = source.read_text()
    if text.count(retry) != 2 or text.count("return process_run(req);") != 2:
        raise SystemExit("Review the Media capture wrappers before running the no-retry probe")
    source.write_text(text.replace(retry, ""))
    command = [cli, "run-app", "native/media.json", "--no-cache",
               "--grant-process", "image_tool=/usr/bin/magick",
               "--grant-process", "probe_tool=/usr/bin/ffprobe",
               "--grant-fs", "media=tests/fixtures", "--grant-structured", "output",
               "--step-budget", "100000000", "--", "/usr/bin/magick", "/usr/bin/ffprobe", "check"]
    result = json.loads(subprocess.check_output(command, cwd=work, timeout=600))
    for key in ("ok", "bytes_exact", "crop", "malformed", "metadata", "probes", "sampling", "versions"):
        if result.get(key) is not True:
            raise SystemExit((key, result))
    print(json.dumps(result, sort_keys=True))
