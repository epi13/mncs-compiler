"""Check float guard facts, retaining the first comparison and eager traps."""

from collections import Counter
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from urllib.parse import unquote

cli = sys.argv[1]
source = Path(__file__).with_name("finite_guards.mncs")


def read(command):
    return json.loads(subprocess.check_output([cli, command, str(source)], timeout=120))


program = json.loads(read("canonicalize")["json"])
records = read("obligations")["obligations"]
verification = subprocess.run(
    [cli, "verify", str(source)], capture_output=True, timeout=120
)
if verification.returncode != 1 or Counter(
    (r["obligation"], r["status"]) for r in json.loads(verification.stdout)
) != Counter((o["identity"], o["status"]) for o in records):
    raise SystemExit("Expected unresolved guards and matching evidence")

expected = {
    "lower": ["UNKNOWN", "PASS"],
    "reversed": ["UNKNOWN", "PASS"],
    "zero": ["UNKNOWN", "UNKNOWN"],
    "subnormal": ["UNKNOWN", "UNKNOWN"],
    "foreign": ["UNKNOWN", "UNKNOWN"],
    "eager": ["UNKNOWN", "UNKNOWN"],
    "clamp": ["UNKNOWN", "PASS", "PASS"],
    "local": ["PASS", "PASS"],
    "self_ratio": ["UNKNOWN", "PASS"],
    "self_zero": ["UNKNOWN", "UNKNOWN"],
    "cancel": ["UNKNOWN", "PASS", "PASS"],
    "independent": ["UNKNOWN", "UNKNOWN", "UNKNOWN"],
    "unconstrained": ["UNKNOWN"],
}
facts = {}
for r in records:
    if "float-finite:" in r["identity"]:
        _, fn, block, op = r["subject"].split("::")
        facts[fn, block, unquote(op)] = r["status"]
        if bool(r.get("fallback")) != (r["status"] == "UNKNOWN"):
            raise SystemExit(f"Incorrect float trap evidence {r}")
for fn in program["functions"]:
    name = fn["name"]
    observed = [
        facts.pop((name, b["id"], o["id"]))
        for b in fn["body"]["blocks"]
        for o in b["operations"]
        if {"float_compare", "float"}.intersection(o["kind"])
    ]
    if observed != expected.pop(name):
        raise SystemExit(f"Unexpected proof order for {name} {observed}")
if expected or facts:
    raise SystemExit("Missing functions or extra float obligations")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    for name, value, answer in [
        ("self_ratio", 1.0e-300, 1.0),
        ("self_ratio", 1.0e308, 1.0),
        ("self_zero", -0.0, None),
        ("cancel", -1.0e308, 1.0),
        ("lower", 0.0, 1.0),
        ("reversed", 2.0, 0.5),
        ("clamp", 1.0e308, 2.0),
        ("zero", -0.0, None),
        ("subnormal", 1.0e-320, None),
        ("eager", 0.0, None),
    ]:
        args.write_text(json.dumps([{"float": {"value": value}}]), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.finiteguards",
                "--function",
                name,
                "--args",
                str(args),
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if answer is None:
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or "float div" not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing {name} trap {call}")
        elif result.returncode or call["returned"][0]["float"][
            "bits"
        ] != int.from_bytes(struct.pack(">d", answer), "big"):
            raise SystemExit(f"Wrong {name} result {call}")
print("Verified 28 ordered float obligations, six binary64 results and four traps")
