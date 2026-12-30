"""Regression cases for interval joins and conservative loop fallback."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("proof_joins.mncs")
records = json.loads(subprocess.check_output([sys.argv[1], "obligations", str(source)]))["obligations"]
result = subprocess.run([sys.argv[1], "verify", str(source)], stdout=subprocess.PIPE)
if result.returncode != 1:
    raise SystemExit("Expected unresolved obligations to retain verification failure")
verified = json.loads(result.stdout)
if any(o["status"] == "FAIL" for o in verified):
    raise SystemExit("Unexpected failed obligation")
if Counter((o["identity"], o["status"]) for o in records) != Counter(
        (o["obligation"], o["status"]) for o in verified):
    raise SystemExit("Generated and verified obligations disagree")

expected = Counter()
for name in ("choose", "looped"):
    expected[name, "PASS", "language-binary64-finite"] = 1
for name in ("split", "split_loop"):
    expected[name, "PASS", "language-binary64-finite"] = 2
for name in ("zero_arm", "bad_pair", "cancellation"):
    expected[name, "PASS", "language-binary64-finite"] = 2 if name == "cancellation" else 1
    expected[name, "UNKNOWN", "symbolic-float-finite"] = 1
for name in ("pole", "unstable", "risk"):
    expected[name, "UNKNOWN", "symbolic-float-finite"] = 1
expected["growing", "PASS", "language-binary64-finite"] = 2
for name in ("bounds", "outside"):
    expected[name, "PASS", "language-range-arithmetic-sound"] = 1
expected["bounds", "PASS", "language-exact-sequence-range"] = 1
expected["outside", "UNKNOWN", "runtime-checked-sequence-index"] = 1
actual = Counter()
for record in records:
    name = record["subject"].split("::")[1]
    if "float-finite:" in record["identity"] or (
        name in ("bounds", "outside") and record["method"] not in
        ("body-machine-intent", "language-explicit-Wrapping-semantics")
    ):
        actual[name, record["status"], record["method"]] += 1
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"Verified {sum(actual.values())} arithmetic and bounds records across selections and loops")

# The same Boolean only permits matching arms. Prove each arithmetic
# operation and propagate the joined result into a downstream index.

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "integer_pairs.mncs"
    args = Path(directory) / "args.json"
    lines = ["mncs 0.16;", "module proofs.integer_pairs;"]
    expected = {}
    runs = []
    for name, ty, symbol, left, right, answer in (
        ("plus", "u8", "+", (250, 5), (5, 250), 255),
        ("minus", "u8", "-", (7, 255), (6, 254), 1),
        ("product", "u8", "*", (85, 3), (3, 85), 255),
        ("signed", "i8", "+", (127, -128), (-1, 126), 126),
        ("slot", "u64", "+", (7, 0), (0, 7), 17),
    ):
        for mode, condition, first in (("paired", "p", right[0]),
                                       ("independent", "q", right[0]),
                                       ("unsafe", "p", right[1])):
            fn = f"{mode}_{name}"
            index = name == "slot"
            body = ("let xs: [u64; 8] = [10,11,12,13,14,15,16,17]; return xs[z];"
                    if index else "return z;")
            lines.append(f"""
fn {fn}(p: bool, q: bool) -> (result: {ty}) {{
    let x: {ty} = select(p, {left[0]}, {left[1]});
    let y: {ty} = select({condition}, {first}, {right[1]});
    let z: {ty} = x {symbol} y;
    {body}
}}
""")
            expected[fn, "integer-overflow"] = "PASS" if index or mode == "paired" else "UNKNOWN"
            if index:
                expected[fn, "sequence-index-bounds"] = "PASS" if mode == "paired" else "UNKNOWN"
            runs.append((fn, True, answer if mode == "paired" else None))
            runs.append((fn, False, -2 if name == "signed" else answer))
    path.write_text("\n".join(lines))
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", path], timeout=120))["obligations"]
    for row in rows:
        for kind in ("integer-overflow", "sequence-index-bounds"):
            if f":{kind}:" in row["identity"]:
                key = row["subject"].split("::")[1], kind
                assert row["status"] == expected.pop(key), row
                assert bool(row["fallback"]) == (row["status"] == "UNKNOWN"), row
    assert not expected, expected
    for fn, flag, answer in runs:
        args.write_text(json.dumps([{"boolean": {"value": v}} for v in (flag, False)]))
        proc = subprocess.run([sys.argv[1], "call", path, "--module", "proofs.integer_pairs",
                               "--function", fn, "--args", args], capture_output=True, timeout=120)
        call = json.loads(proc.stdout)["call"]
        if answer is None:
            assert proc.returncode == 1 and call["status"] == "runtime_failure", call
        else:
            assert proc.returncode == 0 and call["returned"][0]["integer"]["value"] == answer, call
print("Verified 18 paired integer obligations and 30 executions")
