"""Compare actual Gen-10 grid calls with an independent all-pairs oracle."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent


def integer(value):
    return {"integer": {"value": value}}


def call(name, cells=None, key=None, trap=False):
    args = [] if cells is None else [{"sequence": {"values": list(map(integer, cells))}}]
    if key is not None:
        args.append(integer(key))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "args.json"
        path.write_text(json.dumps(args))
        result = subprocess.run(
            [sys.argv[1], "call", root / "grid_probe.mncs", "--module", "pressure.spatial",
             "--function", name, "--library", root / "library", "--args", path],
            capture_output=True, timeout=180,
        )
    reply = json.loads(result.stdout)["call"]
    if reply["backend"] != "mncs-research-bytecode":
        raise RuntimeError(reply["backend"])
    if trap:
        if (result.returncode != 1 or reply["status"] != "runtime_failure"
                or reply["returned"] or not any(s in reply["failure_reason"]
                                                for s in ("bounds", "overflow"))):
            raise RuntimeError(reply)
        return
    if result.returncode or reply["status"] != "returned":
        raise RuntimeError(reply)
    value, = reply["returned"]
    if "integer" in value:
        return value["integer"]["value"]
    return [item["integer"]["value"] for item in value["sequence"]["values"]]


def oracle(cells):
    points = [divmod(cell, 16) for cell in cells]
    return [sum(i != j and (x-a)**2 + (y-b)**2 < 2
                for j, (a, b) in enumerate(points)) for i, (x, y) in enumerate(points)]


if call("probe_counts") != 992:
    raise SystemExit("Engine four-lane fingerprint changed")
print("Engine fingerprint 992")
for cells in ([], [0], [15, 16, 31, 14, 0, 255, 240, 239, 255, 1, 17],
              [(i * 73 + 17) % 256 for i in range(1024)], [255] * 1024):
    expected = oracle(cells)
    if call("neighbors", cells) != expected:
        raise SystemExit(f"Neighborhood mismatch for {len(cells)} lanes")
    print(len(cells), "lanes,", sum(expected), "neighbors excluding self")
    for key in sorted({0, 255, *cells[:2]}):
        lanes = [i for i, cell in enumerate(cells) if cell == key]
        if call("query", cells, key) != lanes:
            raise SystemExit(f"Unstable or incorrect bucket {key}")
for invalid in (256, 2**64 - 1):
    call("query", [0, invalid], 0, trap=True)
    call("query", [0], invalid, trap=True)
print("Verified out-of-range build and query traps")
