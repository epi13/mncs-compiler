"""Compare range evidence and verifier decisions, including eager select arms."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("guarded_ranges.mncs")
records = json.loads(
    subprocess.check_output([sys.argv[1], "obligations", str(source)], timeout=60)
)["obligations"]
verified = subprocess.run(
    [sys.argv[1], "verify", str(source)], capture_output=True, timeout=60
)
if verified.returncode != 1:
    raise SystemExit("Unsafe controls must remain unresolved")
if Counter((o["identity"], o["status"]) for o in records) != Counter(
    (o["obligation"], o["status"]) for o in json.loads(verified.stdout)
):
    raise SystemExit("Verifier and obligation statuses disagree")

expected = Counter()


def expect(status, method, names):
    for name in names.split():
        expected[name, status, method] += 1


expect(
    "PASS",
    "language-range-divisor-nonzero",
    "safe_div safe_mod signed_div negative dynamic",
)
expect("PASS", "language-literal-divisor-nonzero", "modulo too_small quotient")
expect("UNKNOWN", "runtime-checked-division", "maybe_zero unsafe_div")
expect("PASS", "language-range-division-bounds", "signed_div")
expect("UNKNOWN", "runtime-checked-signed-division", "negative")
expect(
    "PASS", "language-range-arithmetic-sound", "dynamic nested short bounded negative"
)
expect("UNKNOWN", "symbolic-Checked", "eager")
expect(
    "PASS",
    "language-exact-sequence-range",
    "bounded reverse variable modulo dynamic quotient",
)
expect(
    "UNKNOWN", "runtime-checked-sequence-index", "short foreign too_small maybe_zero"
)
actual = Counter()
for record in records:
    if record["method"] in (
        "body-machine-intent",
        "language-explicit-Wrapping-semantics",
    ):
        continue
    actual[record["subject"].split("::")[1], record["status"], record["method"]] += 1
    if (record["status"] == "PASS") == bool(record.get("fallback")):
        raise SystemExit(f"Incorrect runtime fallback {record}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"Verified {sum(actual.values())} guarded range obligations")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "arguments.json"
    for name, values, answer in [
        ("safe_div", [42, 0], 42),
        ("signed_div", [-(2**63), -1], -(2**63)),
        ("unsafe_div", [42, 0], None),
        ("negative", [-(2**63), -1], None),
        ("eager", [2**64 - 1], None),
    ]:
        args.write_text(
            json.dumps([{"integer": {"value": x}} for x in values]), encoding="ascii"
        )
        result = subprocess.run(
            [
                sys.argv[1],
                "call",
                str(source),
                "--module",
                "proofs.guards",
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
            op = "add" if name == "eager" else "div"
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or not call["failure_reason"].startswith(f"integer {op} ")
            ):
                raise SystemExit(f"Missing {name} trap {call}")
        elif result.returncode or call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"Wrong {name} result {call}")
print("Verified two returned results and three runtime traps")
