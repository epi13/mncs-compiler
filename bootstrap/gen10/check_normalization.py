"""Check two-logit Numerics P-017 consumers against an independent decimal oracle."""
from collections import Counter
import json
import subprocess
from urllib.parse import unquote
from decimal import Decimal, localcontext
from pathlib import Path
import sys
import tempfile

from binary64_cases import case, real, run


def expected(x, y, precision):
    # Round at each binary64 operation. Beyond 750 the smaller weight
    # rounds to zero, even if the exact gap exceeds binary64's range.
    with localcontext() as ctx:
        ctx.prec = precision
        gap = abs(Decimal(x) - Decimal(y))
        weight = 0.0 if gap > 750 else float(Decimal(-float(gap)).exp())
        denominator = 1.0 + weight
        first = (1.0 if x >= y else weight) / denominator
        total = max(x, y) + float(Decimal(denominator).ln())
        return first, total


limit = sys.float_info.max
tiny = float.fromhex("0x1p-1074")
pairs = [(0., -0.), (1., 1.), (-1., -1.), (limit, limit), (-limit, -limit),
         (limit, -limit), (limit, 0.), (tiny, -tiny), (750., -tiny),
         (751., -tiny), (1000., 999.), (-999., -1000.), (1., -1.)]
pairs.extend((0., -gap) for gap in (0.125, 0.5, 1., 36., 37., 700., 709., 744., 745., 746.))
tests = []
for index, (x, y) in enumerate(pairs + [(y, x) for x, y in pairs]):
    answers = expected(x, y, 100)
    if answers != expected(x, y, 800):
        raise SystemExit(("unstable reference", x, y))
    for fn, result in zip(("softmax_first", "log_sum_exp"), answers, strict=True):
        tests.append(case(f"{fn}_{index}", fn, [real(x), real(y)], real(result),
                          module="proofs.normalization"))
# A checked difference can overflow independently of its sign. Each
# negative control reaches a real runtime trap with finite inputs.
for fn, x, y, answer in (
    ("ordered", limit, -limit, None), ("ordered", 1., 1., 1.),
    ("ordered", -limit, limit, 0.), ("ordered", 1000., 0., 0.),
    ("reversed", 1000., 0., None), ("bypass", 0., 1000., None),
    ("joined", 0., 1000., None), ("rebound", 0., 0., None),
):
    tests.append(case(f"{fn}_{len(tests)}", fn, [real(x), real(y)],
                      None if answer is None else real(answer), module="proofs.normalization"))

source = Path(__file__).with_name("normalization.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                          timeout=60))["obligations"]
unary = Counter()
for row in rows:
    name = row["subject"].split("::")[1]
    if "$fi$" in unquote(row["subject"]):
        unary[name, row["status"]] += 1
    elif name == "ordered" and row["status"] != "UNKNOWN":
        raise SystemExit(("lost input or subtraction check", row))
    if row["status"] not in ("PASS", "UNKNOWN") or bool(row.get("fallback")) != (row["status"] == "UNKNOWN"):
        raise SystemExit(row)
expected_unary = {(name, "UNKNOWN"): 1 for name in ("reversed", "bypass", "joined", "rebound")}
expected_unary.update({("ordered", "PASS"): 1, ("softmax_first", "PASS"): 2,
                       ("log_sum_exp", "PASS"): 4})
if unary != expected_unary or Counter(r["status"] for r in rows) != {"PASS": 33, "UNKNOWN": 21}:
    raise SystemExit(("unexpected normalization proofs", unary))
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verification disagrees with normalization obligations")
with tempfile.TemporaryDirectory() as root:
    run(source, tests, Path(root))
