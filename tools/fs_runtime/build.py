"""Construct a trusted one-operation directory grant for the Fedora adapter."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def root(label, path):
    path = path.resolve(strict=True)
    if not path.is_dir():
        raise ValueError("expected a directory")
    st = path.stat()
    return (f"#define {label} {json.dumps(str(path), ensure_ascii=False)}\n"
            f"#define {label}_DEV {st.st_dev}ULL\n#define {label}_INO {st.st_ino}ULL\n")


def build(dest, output, source=None, *, recovery=False, test_sync_failure=False):
    if recovery and (source is not None or dest.is_symlink()):
        raise ValueError("expected one real recovery directory")
    header = root("DEST", dest)
    if source is not None:
        if source.name in ("", ".", "..") or source.is_symlink() or not source.is_file():
            raise ValueError("expected a staged regular file")
        header += root("SOURCE", source.parent)
        st = source.stat()
        header += f"#define FILE_DEV {st.st_dev}ULL\n#define FILE_INO {st.st_ino}ULL\n"
        header += f"#define SOURCE_NAME {json.dumps(source.name, ensure_ascii=False)}\n"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "roots.h").write_text(header)
        flags = ["clang", "-std=c11", "-Wall", "-Wextra", "-Werror"]
        provider = [HERE / "publish.c"]
        if recovery:
            provider = [HERE / "recovery.c", "-lcrypto"]
            if test_sync_failure:
                provider.append("-DMNCS_TEST_SYNC_FAILURE")
        subprocess.run([*flags, "-I", tmp, *provider, "-o", work / "publish"], check=True)
        # Both files must stay together at their final absolute paths.
        output = output.absolute()
        target = output.with_name(output.name + ".target")
        if '"' in str(target) or "\\" in str(target) or "\n" in str(target):
            raise ValueError("unsupported target path")
        subprocess.run([*flags, "-DMNCS_LIVE", f'-DMNCS_PROGRAM="{target}"',
                        HERE.parent / "process_runtime/bind.c", "-o", work / "binding"], check=True)
        for path, src in ((target, "publish"), (output, "binding")):
            with path.open("xb") as f:
                f.write((work / src).read_bytes())
            path.chmod(0o500)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--recovery", action="store_true")
    mode.add_argument("--source", type=Path)
    args = parser.parse_args()
    build(args.dest, args.output, args.source, recovery=args.recovery)
