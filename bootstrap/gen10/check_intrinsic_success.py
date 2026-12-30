"""Check binary64 continuation proofs and the traps that justify them."""
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote

from binary64_cases import case, real, run

source = Path(__file__).with_name("intrinsic_success.mncs")
rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                          timeout=60))["obligations"]
# Check individual SSA operations. Counts alone would miss moving a proof
# from a consumer to the guarding operation itself.
expected = {
    "nested_root": ("fi0", "fi1+"),
    "root_scale": ("fi0", "fl2+"),
    "log_scale": ("fi0", "fl2+"),
    "exp_root": ("fi0", "fi1+"),
    "log_then_root": ("fi0", "fi1+", "fl2+"),
    "root_then_log": ("fi0", "fi1", "fl2+"),
    "exp_then_log": ("fi0", "fi1"),
    "root_then_div": ("fi1", "fl2"),
    "large_scale": ("fi0", "fl2"),
    "unrelated": ("fi0", "fi1", "fl2+"),
}
actual = Counter()
for row in rows:
    _, name, block, op = unquote(row["subject"]).split("::")
    passed = row["status"] == "PASS"
    method = "language-binary64-finite" if passed else "symbolic-float-finite"
    if (block != "entry" or row["status"] not in ("UNKNOWN", "PASS")
            or row["method"] != method or passed == bool(row.get("fallback"))
            or passed != (row["freshness"] == "current")):
        raise SystemExit(row)
    actual[name, op.removeprefix("$mncs$").replace("$", "") + ("+" if passed else "")] += 1
wanted = Counter((name, op) for name, ops in expected.items() for op in ops)
if actual != wanted:
    raise SystemExit((wanted - actual, actual - wanted))
verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
        verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Verification disagrees with intrinsic continuation proofs")
print(len(rows), "operation proofs verified")

tests = []
for name, fn in {
    "nested_root": lambda x: math.sqrt(math.sqrt(x)),
    "root_scale": lambda x: math.sqrt(x) * 2,
    "log_scale": lambda x: math.log(x) * 2,
    "exp_root": lambda x: math.sqrt(math.exp(x)),
    "log_then_root": lambda x: math.log(x) + math.sqrt(x),
    "root_then_log": lambda x: math.sqrt(x) + math.log(x),
    "exp_then_log": lambda x: math.log(math.exp(x)),
    "root_then_div": lambda x: 1 / math.sqrt(x),
    "large_scale": lambda x: math.sqrt(x) * 1e200,
    "unrelated": lambda x, y: math.log(x) + math.sqrt(y),
}.items():
    for x in (-1000., -1., -0., 0., 5e-324, 1., 4., 710., sys.float_info.max,
              -math.inf, math.inf, math.nan):
        args = [1., x] if name == "unrelated" else [x]
        try:
            result = fn(*args) if math.isfinite(x) else math.nan
        except (ValueError, OverflowError, ZeroDivisionError):
            result = math.nan
        tests.append(case(f"{name}_{len(tests)}", name, list(map(real, args)),
                          real(result) if math.isfinite(result) else None,
                          module="proofs.intrinsic_success"))

with tempfile.TemporaryDirectory() as tmp:
    run(source, tests, Path(tmp))
