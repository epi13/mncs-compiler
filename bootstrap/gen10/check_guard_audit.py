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

source = source.with_name("arithmetic_paths.mncs")
rows = run("obligations")["obligations"]
if Counter((r["identity"], r["status"]) for r in rows) != Counter(
        (r["obligation"], r["status"]) for r in run("verify", code=1)):
    raise SystemExit("arithmetic path verification disagrees")
checks = Counter()
for row in rows:
    if "integer-overflow:" not in row["identity"]:
        continue
    name = row["subject"].split("::")[1]
    if row["status"] == "UNKNOWN":
        if not row.get("fallback"):
            raise SystemExit(row)
        checks[name, "checked"] += 1
    elif row["method"] in ("language-guarded-unsigned-product", "language-ordered-unsigned-subtraction",
                          "language-guarded-unsigned-addition"):
        if row["status"] != "PASS" or row["freshness"] != "current" or not row["dependencies"]:
            raise SystemExit(row)
        checks[name, "proved"] += 1
expected = Counter({("loop_product", "proved"): 1, ("reflected", "proved"): 4,
                    ("bad_reflected", "proved"): 2, ("wrong_arm", "proved"): 3,
                    ("loop_bad", "checked"): 1, ("stale", "checked"): 1,
                    ("wrong_arm", "checked"): 1, ("bad_reflected", "checked"): 2})
for name, proved, checked in [
    ("midpoint", 2, 0), ("midpoint_bad", 0, 2), ("advance", 3, 0),
    ("advance_bad", 2, 1), ("unit_divisor", 2, 1), ("wrong_base", 1, 1),
    ("third", 3, 0), ("reflected_loop", 4, 0), ("unsafe_loop", 2, 2),
    ("reduced_product", 1, 0), ("wrong_quotient", 0, 1),
]:
    expected[name, "proved"] = proved
    expected[name, "checked"] = checked
if checks != expected:
    raise SystemExit((checks, expected))
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name, answer in dict(unsafe_step="sub", reflect_three=10, reduce_three=26,
                             last=2**64-1, split=2**63-1, equal_trap="add", unit_trap="add",
                             base_trap="add", sum_trap="add", loop_ok=1024, loop_stop=0, reflected_ok=9,
                             stale_trap="mul", arm_trap="sub", bad_trap="sub").items():
        trap = isinstance(answer, str)
        call = run("call", "--module", "proof.paths", "--function", name,
                   "--args", args, code=int(trap))["call"]
        if trap:
            if call["status"] != "runtime_failure" or f"integer {answer} overflow" not in call["failure_reason"]:
                raise SystemExit((name, call))
        elif call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit((name, call))
print("Verified carried products and selected differences, thirteen retained checks and fifteen executions")

source = source.with_name("projected_bounds.mncs")
for action in ("obligations", "verify"):
    report = run(action, code=int(action == "verify"))
    rows = report["obligations"] if action == "obligations" else report
    observed = Counter()
    for row in rows:
        identity = row.get("obligation", row.get("identity", ""))
        if "integer-overflow:" in identity or "sequence-index-bounds:" in identity:
            observed[row["subject"].split("::")[1], row["status"]] += 1
    assert observed == Counter({
        ("middle", "PASS"): 2, ("foreign", "UNKNOWN"): 2, ("reversed", "UNKNOWN"): 2,
        ("clipped", "PASS"): 1, ("short", "UNKNOWN"): 1, ("eager", "UNKNOWN"): 1,
    }), observed
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name, reason in (("near_max", None), ("bad_pair", "integer sub overflow"),
                         ("empty", "sequence index out of bounds"), ("edge", "sequence index out of bounds")):
        call = run("call", "--module", "proof.projected_bounds", "--function", name,
                   "--args", args, code=int(reason is not None))["call"]
        if reason is None:
            assert call["returned"][0]["integer"]["value"] == 2**64-2
        else:
            assert call["status"] == "runtime_failure" and reason in call["failure_reason"]
print("Verified immutable field order and clipped lengths, six retained checks and three traps")

source = source.with_name("guarded_suffix.mncs")
rows = run("obligations")["obligations"]
assert Counter((r["identity"], r["status"]) for r in rows) == Counter(
    (r["obligation"], r["status"]) for r in run("verify", code=1))
expected = Counter()
for kind, safe, unsafe in (
    ("integer-overflow", "tail prefix shifted shifted shifted overrun overrun small wrapped survivor wrapping both both",
     "unchecked foreign survivor wrapping either"),
    ("view-range-valid", "tail prefix unchecked", ""),
    ("sequence-copy-bounds", "shifted", "overrun small wrapped"),
):
    for status, names in (("PASS", safe), ("UNKNOWN", unsafe)):
        for name in names.split():
            expected[name, kind, status] += 1
actual = Counter((r["subject"].split("::")[1], r["identity"].split(":")[-2], r["status"])
                 for r in rows if "call-authority-closure:" not in r["identity"])
assert actual == expected, (actual - expected, expected - actual)
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "empty.json"
    args.write_text("[]")
    for name, answer in (("full", 2), ("empty", 0), ("sub_fail", "integer sub overflow"),
                         ("src_fail", "span copy range"), ("dst_fail", "span copy range"),
                         ("wrap_fail", "span copy range"), ("wrap_add_fail", "integer add overflow"),
                         ("either_fail", "integer sub overflow")):
        trap = isinstance(answer, str)
        call = run("call", "--module", "audit.suffix", "--function", name,
                   "--args", args, code=int(trap))["call"]
        if trap:
            assert call["status"] == "runtime_failure" and answer in call["failure_reason"], call
        else:
            assert call["returned"][0]["integer"]["value"] == answer, call
print("Verified suffix arithmetic, source and destination bounds, two results and six traps")
