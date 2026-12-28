"""Check truncation toward zero, signed overflow and both remainder endpoints."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

path = Path(__file__).with_name("signed_ranges.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", path]))["obligations"]
verified = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
if verified.returncode != 1 or Counter((r["identity"], r["status"]) for r in rows) != Counter(
    (r["obligation"], r["status"]) for r in json.loads(verified.stdout)
):
    raise SystemExit("Expected unresolved controls and matching verifier results")

expected = Counter()
for name in ("quotient negative remainder unsafe singular dynamic_negative crosses_zero "
             "bounded short lower too_low").split():
    expected[name, "divisor-nonzero", "UNKNOWN" if name == "crosses_zero" else "PASS"] += 1
    overflow = name in {"singular", "crosses_zero"}
    expected[name, "signed-division-overflow", "UNKNOWN" if overflow else "PASS"] += 1
    if name in {"bounded", "short", "lower", "too_low"}:
        expected[name, "sequence-index-bounds", "PASS" if name in {"bounded", "lower"} else "UNKNOWN"] += 1
    else:
        expected[name, "integer-overflow", "UNKNOWN" if overflow or name == "unsafe" else "PASS"] += 1
    # Negative literals in this profile are expressed as checked subtraction.
    expected[name, "integer-overflow", "PASS"] += {
        "negative": 1, "remainder": 1, "singular": 1,
        "dynamic_negative": 2, "lower": 1, "too_low": 1,
    }.get(name, 0)

actual = Counter(
    (r["subject"].split("::")[1], r["identity"].split(":")[-2], r["status"])
    for r in rows if ":machine-intent:" not in r["identity"]
)
if actual != expected:
    raise SystemExit(f"missing {expected - actual}, unexpected {actual - expected}")
print(f"{sum(actual.values())} signed proof outcomes verified")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    for name, operands, answer, trap in [
        ("quotient", [-7], -2, None),
        ("negative", [-(2**63)], 2**62 - 1, None),
        ("remainder", [-15], 0, None),
        ("dynamic_negative", [7, -3], -1, None),
        ("singular", [-(2**63)], None, "integer div"),
        ("crosses_zero", [1, 0], None, "integer div"),
        ("unsafe", [2**63 - 1], None, "integer add"),
        ("bounded", [7, 1], 42, None),
        ("lower", [-7, 1], 42, None),
        ("short", [7, 1], None, "index"),
        ("too_low", [-7, 1], None, "index"),
    ]:
        values = [{"integer": {"value": x}} for x in operands]
        if name in {"bounded", "lower", "short", "too_low"}:
            values.append({"sequence": {"values": [{"integer": {"value": 42}}]}})
        args.write_text(json.dumps(values), encoding="ascii")
        result = subprocess.run(
            [sys.argv[1], "call", path, "--module", "proofs.signed_ranges",
             "--function", name, "--args", args],
            capture_output=True, timeout=90,
        )
        call = json.loads(result.stdout)["call"]
        if trap:
            if (result.returncode != 1 or call["status"] != "runtime_failure"
                    or trap not in call["failure_reason"]):
                raise SystemExit(f"{name} lost its trap: {call}")
        elif result.returncode or call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"{name} wrong result: {call}")
print("Verified six signed results and five retained runtime traps")
