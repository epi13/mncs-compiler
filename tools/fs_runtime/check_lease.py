"""Linux application and worker descriptor lifetime checks."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import select
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def build(output, source, **paths):
    defines = [f'-D{name}="{path}"' for name, path in paths.items()]
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-pthread",
                    *defines, source, "-o", output], check=True)


@contextmanager
def running(argv, **kwargs):
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, **kwargs) as p:
        try:
            if not select.select([p.stdout], [], [], 5)[0] or p.stdout.readline() != b"ready\n":
                raise RuntimeError("runner never reached the application barrier")
            yield p
        finally:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=5)


def check_lock(view, mode, available):
    fd = os.open(view, os.O_DIRECTORY)
    try:
        try:
            fcntl.flock(fd, mode | fcntl.LOCK_NB)
        except BlockingIOError:
            if available:
                raise AssertionError("lease outlived its owner")
        else:
            if not available:
                raise AssertionError("application lease missing")
    finally:
        os.close(fd)


def check(root):
    view = root / "view"
    view.mkdir(mode=0o700)
    (view / ".tree-view").mkdir()
    corpus = root / "input"
    corpus.mkdir()
    (corpus / "doc").write_bytes(b"before")
    runner = root / "runner"
    runner.write_text("""#!/usr/bin/python3
import os, sys
if "--grant-fs" in sys.argv:
    grant = sys.argv[sys.argv.index("--grant-fs") + 1]
    assert grant == "fs_root=/proc/self/fd/9"
    assert os.path.samefile(grant.split("=")[1], os.environ["EXPECTED_VIEW"])
print("ready", flush=True)
sys.stdout.buffer.write(sys.stdin.buffer.readline())
""")
    runner.chmod(0o700)
    app = root / "app"
    build(app, HERE / "tree.c", MNCS_RUNNER=runner, MNCS_APP=root, MNCS_LIB=root,
          MNCS_STD=root, MNCS_READ_COMMANDS="query", MNCS_REFRESH_COMMANDS="build")
    args = [app, view, corpus, "2"]
    for command in ("build", "query", "unknown"):
        with running([*args, command], env=dict(os.environ, EXPECTED_VIEW=str(view))) as p:
            check_lock(view, fcntl.LOCK_EX, False)
            check_lock(view, fcntl.LOCK_SH, command == "query")
            (corpus / "doc").write_bytes(b"after")
            busy = subprocess.run([*args, "build"], stdin=subprocess.DEVNULL, timeout=5)
            assert busy.returncode == 75 and (view / "+doc").read_bytes() == b"before"
            if command == "query":
                p.kill()
            else:
                assert p.communicate(b"finish\n", timeout=5)[0] == b"finish\n"
                assert p.returncode == 0
        check_lock(view, fcntl.LOCK_EX, True)

    # Reproduce a worker spawn with a copy of the application's open file
    # description. Closing the last parent copy must release the lease even
    # while the worker is still waiting for its input.
    worker = root / "worker"
    build(worker, HERE.parent / "process_runtime/worker.c", MNCS_PROGRAM=runner,
          MNCS_WORKER_APP=root, MNCS_WORKER_LIB=root, MNCS_WORKER_STD=root)
    fd = os.open(view, os.O_DIRECTORY)
    alias = None
    try:
        alias = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 64)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with running([worker], pass_fds=(fd, alias)) as p:
            check_lock(view, fcntl.LOCK_EX, False)
            os.close(fd)
            fd = None
            check_lock(view, fcntl.LOCK_EX, False)
            os.close(alias)
            alias = None
            check_lock(view, fcntl.LOCK_EX, True)
            assert p.communicate(b"worker\n", timeout=5)[0] == b"worker\n"
            assert p.returncode == 0
    finally:
        if alias is not None:
            os.close(alias)
        if fd is not None:
            os.close(fd)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
    print("application lease lifetime, contention and worker isolation passed")
