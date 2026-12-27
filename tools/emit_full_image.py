"""Pass a source snapshot to the native serializer and retain its sealed bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def emit(compiler, target, files):
    import gen9
    source = [(f"{i:02d}_{p.name}", p.read_bytes()) for i, p in enumerate(files)]
    request, closure = gen9.project_snapshot(source, target)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "snapshot", Path(tmp) / "image"
        src.write_bytes(request)
        subprocess.run([compiler, src, dst], check=True, timeout=180)
        return decode_image(dst.read_bytes()), closure


def decode_image(raw):
    if raw.startswith(b"MNCSVM01"):
        data = raw
    else:
        result = json.loads(raw) if raw else {}
        if not isinstance(result, dict) or result.get("status") != "ok" or not result.get("value"):
            raise ValueError("closure outside the native image profile")
        data = bytes(result["value"])
    if (not 52 <= len(data) <= 4096 or data[:8] != b"MNCSVM01"
            or hashlib.sha256(data[40:]).digest() != data[8:40]):
        raise ValueError("invalid native image")
    return data


def main():
    import gen9
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    data, closure = emit(args.compiler.resolve(), args.target, args.sources)
    with args.output.open("xb") as stream:
        stream.write(data)
    print(json.dumps(dict(target=args.target, closure=closure, image_sha256=gen9.digest(data),
                          payload_sha256=data[8:40].hex(), compiler_sha256=gen9.digest(args.compiler.read_bytes()))))


if __name__ == "__main__":
    main()
