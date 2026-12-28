"""Validate early returns separately from counted loop exhaustion."""

from collections import Counter
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("region_ranges.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


program = json.loads(read("canonicalize", source)["json"])
loops = {f["name"]: f["body"]["bounded_iterations"][0] for f in program["functions"]}
records = read("obligations", source)["obligations"]
verify = subprocess.run([cli, "verify", str(source)], capture_output=True, timeout=120)
if verify.returncode != 1 or Counter(
    (o["identity"], o["status"]) for o in records
) != Counter((v["obligation"], v["status"]) for v in json.loads(verify.stdout)):
    raise SystemExit("Mismatch between generated and verified obligations")

expected = Counter()
for name in ["find", "last", "short", "nested", "overflow"]:
    expected[name, "step", "UNKNOWN" if name == "overflow" else "PASS"] = (
        2 if name == "nested" else 1
    )
    if name != "overflow":
        expected[name, "early", "UNKNOWN" if name == "short" else "PASS"] = (
            2 if name == "nested" else 1
        )
        expected[name, "exit", "UNKNOWN" if name in ("short", "last") else "PASS"] = 1

actual = Counter()
for r in records:
    if ":operation:" not in r["subject"]:
        continue
    _, name, block, _ = r["subject"].split("::")
    if "sequence-index-bounds:" in r["identity"]:
        phase = "exit" if block == loops[name]["exit"] else "early"
    elif r["method"] in ("language-range-arithmetic-sound", "symbolic-Checked"):
        phase = "step"
    else:
        continue
    actual[name, phase, r["status"]] += 1
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, pos, size, flag, answer in [
        ("find", 0, 33, None, 100),
        ("find", 32, 33, None, 132),
        ("last", 31, 32, None, 131),
        ("last", 32, 32, None, None),
        ("short", 31, 31, None, None),
        ("nested", 31, 65, True, 102),
        ("nested", 31, 65, False, 101),
        ("nested", 32, 65, False, 100),
    ]:
        args = [
            {
                "sequence": {
                    "values": [{"boolean": {"value": i == pos}} for i in range(32)]
                }
            },
            {
                "sequence": {
                    "values": [{"integer": {"value": 100 + i}} for i in range(size)]
                }
            },
        ]
        if flag is not None:
            args.append({"boolean": {"value": flag}})
        path.write_text(json.dumps(args), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.regions",
                "--function",
                name,
                "--args",
                str(path),
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if answer is None:
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or "out of bounds" not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing index trap {call}")
        elif result.returncode or call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"Wrong branch result {call}")
print("Verified 15 loop proofs, six returned values and two bounds traps")

# Metadata alone cannot authorize an active-state or exhaustion proof.
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "altered.json"
    for mutation in ("missing", "extra", "bypass"):
        changed = copy.deepcopy(program)
        body = next(f for f in changed["functions"] if f["name"] == "find")["body"]
        loop = body["bounded_iterations"][0]
        early = next(
            b
            for b in body["blocks"]
            if b["id"] in loop["body_blocks"] and "return" in b["terminator"]
        )
        if mutation == "missing":
            loop["body_blocks"].remove(early["id"])
        elif mutation == "extra":
            loop["body_blocks"].append(loop["exit"])
        else:
            early["terminator"] = {
                "branch": {"target": loop["exit"], "arguments": [loop["header_state"]]}
            }
        path.write_text(json.dumps(changed), encoding="utf-8")
        statuses = [
            r["status"]
            for r in read("obligations", path)["obligations"]
            if "::find::" in r["subject"] and "sequence-index-bounds:" in r["identity"]
        ]
        if statuses != ["UNKNOWN", "UNKNOWN"]:
            raise SystemExit(f"Unjustified {mutation} proof {statuses}")
print("Verified three altered region controls")
