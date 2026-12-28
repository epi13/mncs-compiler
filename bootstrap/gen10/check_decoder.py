"""Store P1-021. Check exact byte ranges, adjacent failures and actual execution."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("decoder.mncs")


def run(command, *args, code=0):
    result = subprocess.run([sys.argv[1], command, source, *args],
                            capture_output=True, timeout=90)
    if result.returncode != code:
        raise SystemExit(f"{command}: {result.stdout!r} {result.stderr!r}")
    return json.loads(result.stdout)


rows = run("obligations")["obligations"]
verified = run("verify", code=1)
if Counter((r["identity"], r["status"]) for r in rows) != Counter(
    (r["obligation"], r["status"]) for r in verified
):
    raise SystemExit("Verifier disagrees with generated decoder obligations")
expected = Counter()
for name, count in [("object_namespace", 6), ("too_large", 6),
                    ("last_slot", 2), ("one_short", 2)]:
    expected[name, "integer-overflow", "PASS"] = count
expected["too_large", "integer-overflow", "UNKNOWN"] = 1
expected["last_slot", "sequence-index-bounds", "PASS"] = 1
expected["one_short", "sequence-index-bounds", "UNKNOWN"] = 1
actual = Counter((r["subject"].split("::")[1], r["identity"].split(":")[-2],
                  r["status"]) for r in rows)
if actual != expected:
    raise SystemExit(f"missing {expected - actual}, unexpected {actual - expected}")

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, value, size, trap in [
        ("object_namespace", 0, 0, None),
        ("object_namespace", 0x12345678, 0, None),
        ("object_namespace", 0xffffffff, 0, None),
        ("too_large", 0xffffffff, 0, "integer add overflow"),
        ("last_slot", 0xffffffff, 512, None),
        ("one_short", 0xffffffff, 511, "bounds"),
    ]:
        inputs = [value.to_bytes(4, "big") + bytes(8)]
        if size:
            inputs.append(range(size))
        path.write_text(json.dumps([
            {"sequence": {"values": [{"integer": {"value": x}} for x in seq]}}
            for seq in inputs
        ]), encoding="ascii")
        call = run("call", "--module", "proofs.decoder", "--function", name,
                   "--args", path, code=int(bool(trap)))["call"]
        if trap:
            if call["status"] != "runtime_failure" or trap not in call["failure_reason"]:
                raise SystemExit(f"{name}: {call}")
        elif call["returned"][0]["integer"]["value"] != (511 if size else value):
            raise SystemExit(f"{name}: {call}")
print("Verified 19 decoder obligations, four results and two retained traps")
