"""Opt-in check of the complete Platform filesystem and process closures."""
import argparse
import json
from pathlib import Path
import struct

from emit_full_image import emit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--platform", type=Path, required=True, help="directory with fs_durable.mncs and process_live.mncs")
    parser.add_argument("--process", type=Path, required=True, help="standard process.mncs")
    args = parser.parse_args()
    fs = [args.platform / "fs_durable.mncs"]
    process = [args.process, args.platform / "process_live.mncs"]
    checks = {}
    for name, tables, operations in [
        ("fs_durable_create", (3, 18, 36, 79, 1, 1), [24, 14, 15, 31, 24]),
        ("fs_read_regular_64", (5, 37, 51, 105, 1, 2), [0, 3, 31, 31, 23, 30]),
        ("run_one_arg", (3, 6, 19, 21, 1, 0), [32]),
        ("start_cancel_reap", (5, 13, 28, 43, 1, 0), [33, 35, 36]),
    ]:
        paths = fs if name.startswith("fs_") else process
        module = "fs_durable" if paths is fs else "process_live"
        target = f"mncs:0.2:function:mncs.platform.{module}.v1::{name}"
        data, closure = emit(args.compiler.resolve(), target, paths)
        assert struct.unpack_from("<6H", data, 40) == tables, name
        nf, nb, ni, na, nc, nt = tables
        start = 52 + nf * 14 + nb * 24
        assert start + ni * 32 + na * 2 + nc * 24 + nt * 8 == len(data)
        calls = []
        for i in range(ni):
            row = struct.unpack_from("<12HQ", data, start + 32 * i)
            if row[0] == 31:
                assert row[7] == (7 if paths is fs else 8)
                calls.append(row[8])
            if row[0] == 13:
                assert row[7] < nf
        assert sorted(calls) == sorted(operations), (name, calls)
        checks[name] = dict(payload=data[8:40].hex(), sources=closure, tables=tables, operations=calls)
    for name in ["fs_durable_replace", "fs_durable_append_journal", "fs_recover_journal"]:
        try:
            emit(args.compiler.resolve(), "mncs:0.2:function:mncs.platform.fs_durable.v1::" + name, fs)
        except ValueError as exc:
            if str(exc) != "closure outside the native image profile":
                raise
        else:
            raise AssertionError("oversized closure accepted")
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
