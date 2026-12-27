"""Small source-location helpers for Compiler self-consumption probes."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def extract_mncs_function(source: bytes, name: str) -> tuple[bytes, int, int]:
    """Read the original byte span selected by the native fragment scanner."""
    import gen9_discovery as frontend

    try:
        wanted = name.encode("ascii")
    except UnicodeEncodeError as error:
        raise ValueError("MNCS function names must be ASCII identifiers") from error
    if len(wanted) > 1024:
        raise ValueError("function name exceeds 1024 bytes")
    siblings = frontend.ROOT.parent
    vm = Path(os.environ.get("MNCS_VM", siblings / "mncs-vm/target/release/mncs-vm"))
    std = Path(os.environ.get("MNCS_STDLIB_ROOT", siblings / "mncs-stdlib")) / "library/std"
    exe = frontend.materialize_scanner(vm, std, frontend.PROOF.with_name("function_span.json"),
                                       "function_span", "mncs:0.2:function:mncs.compiler.function_span.v1::extract")
    span = frontend.scan_pages(source, exe, frontend.gen9.sequence(wanted))
    if span["error"]:
        raise ValueError({
            1: "unterminated block comment in MNCS source",
            2: "unterminated quoted literal in MNCS source",
            3: f"expected one fn {name} definition, found {span['count']}",
            4: f"malformed signature for fn {name}",
            5: f"fn {name} has no body",
            6: f"fn {name} has an unterminated body",
        }[span["error"]])
    start, end = span["start"], span["end"]
    if not 0 <= start < end <= len(source):
        raise ValueError("invalid native function span")
    return source[start:end], start, end


def write_json_exclusive(path: Path, value: object) -> None:
    """Publish complete JSON atomically without replacing existing evidence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            json.dump(value, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        try:
            # A hard link publishes the already complete inode and fails if
            # another writer created the destination in the meantime.
            os.link(temporary, path, follow_symlinks=False)
        except FileExistsError as error:
            raise FileExistsError(f"refusing to overwrite immutable evidence: {path}") from error
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)
