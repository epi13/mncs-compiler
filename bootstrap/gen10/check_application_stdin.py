"""Exercise the typed run-app input limit and binary paged output."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    cli, library = (Path(p).resolve(strict=True) for p in sys.argv[1:])
    with tempfile.TemporaryDirectory() as name:
        root = Path(name)
        descriptor = root / "copy.json"
        (root / "copy.mncs").write_text("""mncs 0.19;
module mncs.compiler.bootstrap.copy;
use mncs.std.application.v1 as app;
record ApplicationContext {
    application_identity: [byte;32],
    argv: [[byte; up_to 1024]; up_to 256],
    argv_count: u64,
    environment: [app.EnvironmentEntry; up_to 256],
    environment_count: u64,
    current_dir: [byte; up_to 1024],
    stdin: [byte; up_to 4096]
}
record PagedApplicationExit {
    exit_code: i64, stderr: [byte; up_to 1024], stdout: [[byte; up_to 4096]; up_to 1]
}
fn main(ctx: ApplicationContext) -> (result: PagedApplicationExit) {
    return PagedApplicationExit { exit_code: 0, stderr: [], stdout: [ctx.stdin] };
}
""", encoding="utf-8")
        config = dict(schema_version="mncs.native-application/1", application_identity="mncs.test.input",
                      source="copy.mncs", module="mncs.compiler.bootstrap.copy",
                      entry_function="main", profile="0.19")
        env = dict(os.environ, MNCS_NATIVE_APPLICATION_CACHE_DIR=str(root / "cache"))
        data = bytes(range(256))*17
        for limit, size in [(None, 1024), (None, 1025), (4096, 1025), (4096, 4096),
                            (4096, 4097), (0, 0), (0, 1), (4097, 1), (-1, 1)]:
            options = {} if limit is None else {"stdin_limit": limit}
            descriptor.write_text(json.dumps(dict(config, **options)), encoding="utf-8")
            r = subprocess.run([cli, "run-app", descriptor, "--library", library],
                               input=data[:size], capture_output=True, env=env, timeout=300)
            bound = 1024 if limit is None else limit
            if not 0 <= bound <= 4096:
                if r.returncode != 2 or r.stdout or b"descriptor" not in r.stderr and b"stdin_limit" not in r.stderr:
                    raise ValueError((limit, size, r))
            elif size > bound:
                if r.returncode != 2 or r.stdout or f"stdin exceeds the {bound}-byte bound".encode() not in r.stderr:
                    raise ValueError((limit, size, r))
            elif r.returncode or r.stdout != data[:size] or r.stderr:
                raise ValueError((limit, size, r.returncode, r.stderr[:600], len(r.stdout)))
            print(limit, size, r.returncode, len(r.stdout), flush=True)


if __name__ == "__main__":
    main()
