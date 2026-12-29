"""Verify converted-project guards, near misses, and retained runtime failures."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote

source = Path(__file__).with_name("guard_audit.mncs")


def run(action, *args, code=0):
    result = subprocess.run([sys.argv[1], action, source, *args], capture_output=True, timeout=120)
    if result.returncode != code:
        raise SystemExit((action, args, result.returncode, result.stderr[:500]))
    return json.loads(result.stdout)


rows = run("obligations")["obligations"]
if Counter((r["identity"], r["status"]) for r in rows) != Counter(
        (r["obligation"], r["status"]) for r in run("verify", code=1)):
    raise SystemExit("verifier and obligation records disagree")

unknown = Counter({
    "too_far": 1, "unsafe_sub": 1, "unsafe_view": 1, "unsafe_size": 1,
    "wrong_page": 1, "short_copy": 1, "shifted_copy": 1, "wrong_add": 1,
    "zero_only": 1, "wrong_pair": 1, "loose_product": 1, "repeated_factor": 1,
})
required = Counter({
    ("page", "guarded-sequence-range"): 2, ("safe_view", "proven-view-span"): 1,
    ("bounded_copy", "guarded-span-copy"): 1, ("bounded_add", "guarded-unsigned-addition"): 1,
    ("checked_size", "guarded-unsigned-product"): 2, ("unsafe_size", "guarded-unsigned-product"): 1,
    ("repeated_factor", "guarded-unsigned-product"): 1,
})
for name in ("compound", "split", "product_guard", "zero_only", "wrong_pair"):
    required[name, "guarded-divisor-nonzero"] = 1
for name in ("compound", "split"):
    required[name, "guarded-division-bounds"] = 1
for row in rows:
    name = row["subject"].split("::")[1]
    if row["status"] == "UNKNOWN":
        if not row.get("fallback"):
            raise SystemExit(("missing fallback", row))
        unknown[name] -= 1
        if name in ("zero_only", "wrong_pair") and "signed-division-overflow:" not in row["identity"]:
            raise SystemExit(row)
    elif row["status"] == "PASS":
        key = (name, row["method"].removeprefix("language-"))
        if key in required:
            if row["freshness"] != "current" or row.get("fallback") or len(row["dependencies"]) < 3:
                raise SystemExit(("missing guard evidence", row))
            required[key] -= 1
    else:
        raise SystemExit(row)
if any(unknown.values()) or any(required.values()):
    raise SystemExit((unknown, required))

for name in ("unsafe_size", "repeated_factor"):
    products = [r for r in rows if r["subject"].split("::")[1] == name
                and "integer-overflow:" in r["identity"]]
    products.sort(key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
    if [r["status"] for r in products] != ["PASS", "UNKNOWN"]:
        raise SystemExit(("only the intermediate product is safe", products))

answers = dict(page_ok=42, view_ok=8, copy_ok=42, zero_width=0, wrapped_product=0,
               signed_ok=4, signed_min=0, sum_ok=2**64-1, size_ok=60, size_over=0,
               size_trap="integer mul overflow", add_trap="integer add overflow",
               div_trap="integer div overflow", zero_trap="integer div overflow",
               copy_trap="span copy range", view_trap="view range end",
               index_trap="index out of bounds", sub_trap="integer sub overflow")
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name, expected in answers.items():
        trap = isinstance(expected, str)
        call = run("call", "--module", "proof.audit", "--function", name,
                   "--args", args, code=int(trap))["call"]
        if trap:
            if call["status"] != "runtime_failure" or expected not in call["failure_reason"]:
                raise SystemExit((name, call))
        elif call["returned"][0]["integer"]["value"] != expected:
            raise SystemExit((name, call))
print("Verified guarded arithmetic and spans, 12 retained checks, ten results and eight traps")
