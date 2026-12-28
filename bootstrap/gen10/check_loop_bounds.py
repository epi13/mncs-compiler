"""Check exit proofs separately from the traversal's internal counters."""

from collections import Counter
import json
import itertools
import tempfile
from pathlib import Path
import subprocess
import sys

source = Path(__file__).with_name("loop_bounds.mncs")
records = json.loads(
    subprocess.check_output([sys.argv[1], "obligations", str(source)], timeout=60)
)["obligations"]
result = subprocess.run(
    [sys.argv[1], "verify", str(source)], capture_output=True, timeout=60
)
if result.returncode != 1:
    raise SystemExit("Unsafe loop exits must remain unresolved")
verified = json.loads(result.stdout)
if Counter((o["identity"], o["status"]) for o in records) != Counter(
    (o["obligation"], o["status"]) for o in verified
) or any(o["status"] == "FAIL" for o in verified):
    raise SystemExit("Unexpected loop verification results")

expected = Counter()
for name in ("bounded", "short", "carried", "bad_seed", "escaped", "expanding"):
    if name in ("bounded", "short", "carried", "expanding"):
        expected[name, "PASS", "language-range-arithmetic-sound"] = 1
    else:
        expected[name, "UNKNOWN", "symbolic-Checked"] = 1
    if name in ("bounded", "carried"):
        expected[name, "PASS", "language-exact-sequence-range"] = 1
    else:
        expected[name, "UNKNOWN", "runtime-checked-sequence-index"] = 1
actual = Counter()
for o in records:
    # The exit is b3 in these single-iteration-region functions.
    if "::b3::" in o["subject"] and o["method"] != "body-machine-intent":
        actual[o["subject"].split("::")[1], o["status"], o["method"]] += 1
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"Verified {sum(actual.values())} loop exit obligations")

# Zero retains the seed, and an all-ones input reaches the mask. The larger
# of those two values is therefore the exact maximum across all executions.
lines = ["mncs 0.13;", "module proofs.sweep;"]
cases = {}
for mask, seed, cap in itertools.product(
    [0, 1, 3, 7, 15], [0, 1, 5, 16], [1, 2, 5, 9, 16, 17, 18]
):
    name = f"probe{len(cases)}"
    lines.append(
        f"fn {name}(a: [u64; 3], b: [u64; {cap}]) -> (result: u64) {{ "
        f"iterate i over a carrying s: u64 = {seed} {{ "
        f"next s = select(a[i] == 0, s, a[i] & {mask}); }} return b[s + 1]; }}"
    )
    cases[name] = "PASS" if max(seed, mask) + 1 < cap else "UNKNOWN"

with tempfile.TemporaryDirectory() as directory:
    fixture = Path(directory) / "sweep.mncs"
    fixture.write_text("\n".join(lines) + "\n", encoding="ascii")
    sweep = json.loads(
        subprocess.check_output([sys.argv[1], "obligations", str(fixture)], timeout=120)
    )

observed = Counter(
    (o["subject"].split("::")[1], o["status"])
    for o in sweep["obligations"]
    if "::b3::" in o["subject"] and "sequence-index-bounds:" in o["identity"]
)
if observed != Counter(cases.items()):
    raise SystemExit(f"Loop range mismatch {observed - Counter(cases.items())}")
print(f"Verified {len(cases)} loop index maxima")
