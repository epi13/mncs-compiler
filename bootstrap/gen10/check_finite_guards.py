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
    **{f"prior_{name}": ["UNKNOWN", "PASS"]
       for name in ("scale", "reverse", "divide", "square", "sum", "choice", "divisor",
                    "divisor_equal", "divisor_choice")},
    **{f"prior_{name}": ["UNKNOWN", "UNKNOWN"]
       for name in ("larger", "zero", "other", "mixed", "divisor_larger", "divisor_zero",
                    "divisor_mixed", "divisor_other", "divisor_bypass")},
    "cosine_identity": ["UNKNOWN", "PASS", "PASS"],
    "sine_identity": ["UNKNOWN", "PASS", "PASS", "PASS", "PASS", "PASS"],
    "sine_trap": ["UNKNOWN", "PASS", "UNKNOWN"],
    "mixed_cosine": ["UNKNOWN", "PASS", "UNKNOWN"],
    "field_square": ["UNKNOWN", "PASS", "PASS"],
    "field_sibling": ["UNKNOWN", "PASS", "UNKNOWN"],
    "field_bypass": ["UNKNOWN", "UNKNOWN"],
    "field_ratio": ["UNKNOWN", "PASS"],
    "field_tiny": ["UNKNOWN", "UNKNOWN"],
    "field_ratio_other": ["UNKNOWN", "UNKNOWN"],
    "second_value": [], "composed_ratio": ["PASS"],
    "composed_zero": ["UNKNOWN"], "composed_unknown": ["UNKNOWN"],
    "relay": [], "relay_again": [], "nested_ratio": ["PASS"],
    "relay_zero": [], "nested_zero": ["UNKNOWN"],
    "partial_relay": [], "nested_partial": ["UNKNOWN"],
    "nested_pair": [], "nested_field": ["PASS"], "nested_other": ["UNKNOWN"],
    "half_return": ["PASS"], "double_return": ["UNKNOWN"],
    "bounded_return": [], "split_ratio": ["PASS"],
    "zero_return": [], "zero_ratio": ["UNKNOWN"],
    "argument_ratio": ["PASS"], "argument_zero": ["UNKNOWN"],
    "independent_pair": ["UNKNOWN"], "unrelated_field": ["UNKNOWN"],
    "scaled_slot": ["PASS"],
    "reread": ["UNKNOWN", "PASS"],
    "sibling": ["UNKNOWN", "UNKNOWN"],
    "other": ["UNKNOWN", "UNKNOWN"],
    "slot": ["UNKNOWN", "PASS"],
    "neighbor": ["UNKNOWN", "UNKNOWN"],
    "dynamic_slot": ["UNKNOWN", "PASS"],
    "dynamic_peer": ["UNKNOWN", "UNKNOWN"],
    "scaled_field": ["UNKNOWN", "PASS", "PASS"],
    "overflow_field": ["UNKNOWN", "UNKNOWN", "UNKNOWN"],
    "values": ["UNKNOWN"], "elements": ["PASS"], "unsafe_values": [],
    "bad_elements": ["UNKNOWN"], "pair": ["UNKNOWN"], "field": ["PASS"],
    "checked_sibling": ["PASS"], "literal": ["PASS"], "safe_sibling": ["PASS"],
    "unknown_slot": ["UNKNOWN"], "maybe_pair": [], "different_returns": ["UNKNOWN"],
    "input": ["UNKNOWN"], "checked": ["UNKNOWN", "PASS"],
    "constants": ["PASS"], "fixed": ["UNKNOWN"], "caller": ["PASS"],
    "passthrough": [], "bad": ["UNKNOWN"], "mixed_input": ["UNKNOWN"],
    "partial_result": ["UNKNOWN"], "partial_caller": ["UNKNOWN"],
    "all_checked": ["UNKNOWN"], "all_caller": ["PASS"], "unchecked_peer": ["UNKNOWN"],
    "positive_product": ["UNKNOWN", "UNKNOWN", "PASS"],
    "negative_quotient": ["UNKNOWN", "UNKNOWN", "PASS"],
    "product_tiny": ["UNKNOWN", "UNKNOWN", "UNKNOWN"],
    "product_zero": ["UNKNOWN", "UNKNOWN", "UNKNOWN"],
    "checked_ratio": ["UNKNOWN", "PASS"],
    "checked_difference": ["UNKNOWN", "PASS", "PASS"],
    "checked_square": ["UNKNOWN", "PASS", "PASS"],
    "checked_square_zero": ["UNKNOWN", "UNKNOWN"],
    "checked_scale": ["UNKNOWN", "PASS"],
    "checked_scale_overflow": ["UNKNOWN", "UNKNOWN"],
    "after_intrinsic": ["UNKNOWN", "PASS", "PASS", "PASS"],
    "intrinsic_zero": ["UNKNOWN", "UNKNOWN"],
    "compared": ["UNKNOWN", "PASS", "PASS"],
    "both_compared": ["UNKNOWN", "PASS", "PASS"],
    "compared_zero": ["UNKNOWN", "UNKNOWN"],
    "compared_overflow": ["UNKNOWN", "UNKNOWN"],
    "survived": ["UNKNOWN", "PASS", "PASS", "PASS"],
    "still_overflows": ["UNKNOWN", "UNKNOWN"],
    "still_rounds": ["UNKNOWN", "UNKNOWN"],
    "reflexive": ["UNKNOWN", "PASS"],
    "irreflexive": ["UNKNOWN", "PASS"],
    "separated": ["UNKNOWN", "PASS", "PASS"],
    "touching": ["UNKNOWN", "PASS", "UNKNOWN"],
    "discarded": ["UNKNOWN", "UNKNOWN", "PASS"],
    "branch_ratio": ["UNKNOWN", "PASS"],
    "excludes_one": ["UNKNOWN", "UNKNOWN"],
    "nonzero_ratio": ["UNKNOWN", "PASS"],
    "reversed_zero": ["UNKNOWN", "PASS"],
    "reciprocal": ["UNKNOWN", "UNKNOWN"],
    "rounded_zero": ["UNKNOWN", "PASS", "UNKNOWN"],
    "square": ["UNKNOWN", "PASS", "PASS", "PASS", "PASS"],
    "square_zero": ["UNKNOWN", "PASS", "PASS", "UNKNOWN"],
    "square_overflow": ["UNKNOWN", "UNKNOWN"],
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
obligations = sum(map(len, expected.values()))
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
        if {"float_compare", "float", "float_intrinsic"}.intersection(o["kind"])
    ]
    if observed != expected.pop(name):
        raise SystemExit(f"Unexpected proof order for {name} {observed}")
if expected or facts:
    raise SystemExit("Missing functions or extra float obligations")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    results = traps = 0
    for name, value, answer in [
        # These neighboring values must stay distinct through the typed
        # JSON argument path. Doubling only the second one overflows.
        ("passthrough", sys.float_info.max / 2, sys.float_info.max / 2),
        ("passthrough", 2.0 ** 1023, 2.0 ** 1023),
        ("passthrough", -sys.float_info.max / 2, -sys.float_info.max / 2),
        # 4 / min_normal overflows. Its immediate successor survives.
        ("prior_divisor", sys.float_info.min, None),
        ("prior_divisor", -sys.float_info.min, None),
        ("prior_divisor", 0.0, None),
        ("prior_divisor", -0.0, None),
        ("prior_divisor", sys.float_info.min + 5e-324, 2.0 / (sys.float_info.min + 5e-324)),
        ("prior_divisor", -sys.float_info.min - 5e-324, -2.0 / (sys.float_info.min + 5e-324)),
        ("prior_divisor_equal", -1.5, -2.0),
        ("prior_divisor_larger", sys.float_info.min + 5e-324, None),
        ("prior_divisor_zero", 5e-324, None),
        ("prior_scale", sys.float_info.max / 4, sys.float_info.max / 2),
        ("prior_scale", -0.0, -0.0),
        ("prior_scale", 2.0 ** 1022, None),
        ("prior_reverse", -5e-324, -1.5e-323),
        ("prior_reverse", sys.float_info.max, None),
        ("prior_divide", -sys.float_info.max / 4, -sys.float_info.max),
        ("prior_divide", -(2.0 ** 1022), None),
        ("prior_square", -5e-324, -1e-323),
        ("prior_square", 2.0 ** 512, None),
        ("prior_sum", sys.float_info.max / 2, sys.float_info.max),
        ("prior_sum", 2.0 ** 1023, None),
        ("prior_larger", sys.float_info.max / 2, None),
        ("prior_zero", sys.float_info.max, None),
        ("positive_product", 2.0, 0.25),
        ("cosine_identity", -0.0, 1.0),
        ("sine_identity", 1.0e308, 1.0),
        ("sine_trap", 1.0, None),
        ("mixed_cosine", -1.0, 1.0),
        ("positive_product", 1.0e308, None),
        ("negative_quotient", -2.0, -0.25),
        ("negative_quotient", -1.0e308, None),
        ("product_tiny", 5e-324, None),
        ("product_zero", -0.0, None),
        ("checked_ratio", -5e-324, 1.0),
        ("checked_ratio", -0.0, None),
        ("checked_ratio", 0.0, None),
        ("checked_difference", -sys.float_info.max, 1.0),
        ("checked_square", 2.0, 0.2),
        ("half_return", sys.float_info.max, sys.float_info.max * 0.5),
        ("double_return", sys.float_info.max, None),
        ("checked_square", -5e-324, 1.0),
        ("checked_square", sys.float_info.max, None),
        ("checked_square_zero", 5e-324, None),
        ("checked_square_zero", -0.0, None),
        ("checked_scale", sys.float_info.max, sys.float_info.max),
        ("checked_scale", -5e-324, -0.0),
        ("checked_scale_overflow", sys.float_info.max, None),
        ("after_intrinsic", 1.0e308, 0.0),
        ("intrinsic_zero", -0.0, None),
        ("compared", -1.0e308, -5.0e307),
        ("compared", 1.0e308, 0.0),
        ("compared_zero", -0.0, None),
        ("compared_overflow", 1.0e308, None),
        ("survived", -0.0, None),
        ("survived", 5e-324, None),
        ("survived", -1.0e308, 1.0),
        ("still_overflows", 1.0e-200, None),
        ("still_rounds", 5e-324, None),
        ("reflexive", -0.0, 0.5),
        ("irreflexive", 5e-324, 0.25),
        ("separated", -1.0e308, 0.5),
        ("touching", 1.0, None),
        ("touching", 1.0000000000000002, 0.5),
        ("discarded", -0.0, None),
        ("discarded", 1.0, 0.5),
        ("branch_ratio", -0.0, 0.0),
        ("branch_ratio", -5e-324, 1.0),
        ("excludes_one", -0.0, None),
        ("nonzero_ratio", -0.0, 1.0),
        ("nonzero_ratio", -5e-324, 1.0),
        ("reversed_zero", 5e-324, 1.0),
        ("reversed_zero", 0.0, 1.0),
        ("reciprocal", -5e-324, None),
        ("rounded_zero", 5e-324, None),
        ("rounded_zero", -5e-324, None),
        ("square", -1.0e308, 0.2),
        ("square", -0.0, 1.0),
        ("square", 1.0, 0.5),
        ("square_zero", -0.0, None),
        ("square_zero", 5e-324, None),
        ("square_overflow", 1.0e308, None),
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
            traps += 1
            operation = "float div"
            if name == "prior_sum":
                operation = "float add"
            elif name in ("prior_scale", "prior_reverse", "prior_square", "prior_larger",
                          "prior_zero", "double_return", "positive_product", "square_overflow",
                          "still_overflows", "compared_overflow", "checked_square", "checked_scale_overflow"):
                operation = "float mul"
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or operation not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing {name} trap {call}")
        elif result.returncode or call["returned"][0]["float"][
            "bits"
        ] != int.from_bytes(struct.pack(">d", answer), "big"):
            raise SystemExit(f"Wrong {name} result {call}")
        else:
            results += 1
print(f"Verified {obligations} ordered float obligations, {results} binary64 results and {traps} traps")

# Keep the consumer and divisor unchanged. A weaker checked numerator
# admits smaller divisors, so the second quotient must regain its trap.
with tempfile.TemporaryDirectory() as directory:
    changed = Path(directory) / "weaker.mncs"
    original = source.read_text()
    weakened = original.replace("let checked: f64 = 4.0 / x;", "let checked: f64 = 1.0 / x;", 1)
    assert weakened != original
    changed.write_text(weakened)
    rows = json.loads(subprocess.check_output([cli, "obligations", changed], timeout=120))["obligations"]
    quotients = [r for r in rows if "::prior_divisor::" in r["subject"] and "float-finite:" in r["identity"]]
    assert len(quotients) == 2 and all(r["status"] == "UNKNOWN" and r["fallback"] for r in quotients)
print("Verified weakened numerator restores the downstream division check")

# Keep the caller expression identical while removing the checked producer.
caller = next(r for r in records if "::caller::" in r["subject"] and "float-finite:" in r["identity"])
assert any(d.endswith("::fixed") and ":function:" in d for d in caller["dependencies"]), caller
assert any("::fixed::" in d and ":operation:" in d for d in caller["dependencies"]), caller
with tempfile.TemporaryDirectory() as tmp:
    changed = Path(tmp) / "changed.mncs"
    original = "fn fixed(x: f64) -> (result: f64) { return x + 0.0; }"
    assert source.read_text().count(original) == 1
    changed.write_text(source.read_text().replace(original, original.replace("x + 0.0", "x")))
    rows = json.loads(subprocess.check_output([cli, "obligations", changed], timeout=120))["obligations"]
    replay = next(r for r in rows if r["subject"] == caller["subject"])
    assert replay["status"] == "UNKNOWN" and replay["fallback"], replay
print("Verified comparison fallback after changing only the callee")

# The same finite input permits two half-scalings but not a doubling.
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "pair.json"
    for value in (sys.float_info.max, -sys.float_info.max):
        args.write_text(json.dumps([{"record": {"type": "Pair", "fields": {
            "a": {"float": {"value": value}}, "b": {"float": {"value": 0.0}}
        }}}]))
        for name in ("scaled_field", "overflow_field"):
            result = subprocess.run([cli, "call", str(source), "--module", "proofs.finiteguards",
                                     "--function", name, "--args", str(args)],
                                    capture_output=True, timeout=120)
            call = json.loads(result.stdout)["call"]
            if name == "scaled_field":
                assert result.returncode == 0 and call["returned"][0]["float"]["bits"] == struct.unpack(
                    ">Q", struct.pack(">d", value))[0], call
            else:
                assert "float mul" in call["failure_reason"], call
print("Verified both binary64 extrema and retained field multiplication traps")

# Retain the caller and one valid return while adding a reachable zero.
composed = next(r for r in records if "::composed_ratio::" in r["subject"] and "float-finite:" in r["identity"])
for helper in ("second_value", "relay", "bounded_return"):
    assert any(d.endswith("::" + helper) and ":function:" in d for d in composed["dependencies"]), composed
nested = next(r for r in records if "::nested_ratio::" in r["subject"] and "float-finite:" in r["identity"])
for helper in ("relay_again", "relay", "bounded_return"):
    assert any(d.endswith("::" + helper) and ":function:" in d for d in nested["dependencies"]), nested
ratio = next(r for r in records if "::split_ratio::" in r["subject"] and "float-finite:" in r["identity"])
assert any(d.endswith("::bounded_return") and ":function:" in d for d in ratio["dependencies"])
with tempfile.TemporaryDirectory() as tmp:
    changed = Path(tmp) / "changed.mncs"
    original = "if c { return -2.0; }"
    assert source.read_text().count(original) == 1
    changed.write_text(source.read_text().replace(original, "if c { return 0.0; }"))
    rows = json.loads(subprocess.check_output([cli, "obligations", changed], timeout=120))["obligations"]
    indirect = next(r for r in rows if r["subject"] == composed["subject"])
    assert indirect["status"] == "UNKNOWN" and indirect["fallback"], indirect
    downstream = next(r for r in rows if r["subject"] == nested["subject"])
    assert downstream["status"] == "UNKNOWN" and downstream["fallback"], downstream
    replay = next(r for r in rows if r["subject"] == ratio["subject"])
    assert replay["status"] == "UNKNOWN" and replay["fallback"], replay
print("Verified caller division fallback after introducing a zero return")

# Truncating the call tree must leave a runtime check. Test the last
# admitted depth, the next depth and a wide caller with a shared budget.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "depth.mncs"
    lines = ["mncs 0.19;", "module proofs.depth;",
             "fn leaf() -> (result: f64) { return 2.0; }"]
    previous = "leaf"
    for level in range(1, 7):
        lines.append(f"fn hop{level}() -> (result: f64) {{ return {previous}(); }}")
        previous = f"hop{level}"
    for level in (5, 6):
        lines.append(f"fn ratio{level}() -> (result: f64) {{ return 1.0 / hop{level}(); }}")
    for width in (16, 17):
        lines.append(f"fn wide{width}() -> (result: f64) {{")
        lines.extend(f"let v{i}: f64 = leaf();" for i in range(width))
        lines.append(f"return v{width - 1}; }}")
        lines.append(f"fn read{width}() -> (result: f64) {{ return 1.0 / wide{width}(); }}")
    path.write_text("\n".join(lines))
    rows = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))["obligations"]
    got = {r["subject"].split("::")[1]: r["status"] for r in rows if "float-finite:" in r["identity"]}
    assert got == {"ratio5": "PASS", "ratio6": "UNKNOWN", "read16": "PASS", "read17": "UNKNOWN"}, got
print("Verified nested float replay depth and shared expansion limits")

# The two calls differ only in argument order. The first argument may
# itself be zero without making the selected second argument unsafe.
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "choose.json"
    for name, choose, answer in (
        ("composed_ratio", True, -0.5),
        ("composed_ratio", False, 0.25),
        ("composed_zero", True, None),
        ("composed_zero", False, 0.25),
    ):
        args.write_text(json.dumps([{"boolean": {"value": choose}}]))
        result = subprocess.run([cli, "call", str(source), "--module", "proofs.finiteguards",
                                 "--function", name, "--args", str(args)], capture_output=True, timeout=120)
        call = json.loads(result.stdout)["call"]
        if answer is None:
            assert "float div" in call["failure_reason"], call
        else:
            assert result.returncode == 0 and call["returned"][0]["float"]["bits"] == int.from_bytes(
                struct.pack(">d", answer), "big"), call
print("Verified argument order with three exact quotients and a zero-divisor trap")

# The first comparison still checks finiteness. A nonzero subnormal
# can overflow a reciprocal, even though division by zero is excluded.
def window(a, b=0.0):
    def pair(x):
        return {"record": {"type": "Pair", "fields": {
            "a": {"float": {"value": x}}, "b": {"float": {"value": 0.0}}
        }}}
    return {"record": {"type": "Window", "fields": {"left": pair(a), "right": pair(b)}}}


with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "window.json"
    for name, values, answer in [
        ("field_square", [window(-2.0)], 4.0),
        ("field_square", [window(2.0)], 4.0),
        ("field_square", [window(sys.float_info.max)], 0.0),
        ("field_ratio", [window(2.0)], 0.5),
        ("field_tiny", [window(-0.0)], 0.0),
        ("field_tiny", [window(5e-324)], "float div"),
        ("field_sibling", [window(1.0, sys.float_info.max)], "float mul"),
        ("field_ratio_other", [window(2.0), window(0.0)], "float div"),
        ("field_bypass", [window(sys.float_info.max), {"boolean": {"value": True}}], "float mul"),
    ]:
        args.write_text(json.dumps(values))
        reply = subprocess.run([cli, "call", str(source), "--module", "proofs.finiteguards",
                                "--function", name, "--args", str(args)], capture_output=True, timeout=120)
        call = json.loads(reply.stdout)["call"]
        if isinstance(answer, str):
            assert reply.returncode == 1 and answer in call["failure_reason"], call
        else:
            bits = struct.unpack(">Q", struct.pack(">d", answer))[0]
            assert reply.returncode == 0 and call["returned"][0]["float"]["bits"] == bits, call
print("Verified nested field bounds, five exact binary64 results and four retained traps")

# Inspect branch arithmetic separately from eager operand evaluation.
compound = source.with_name("compound_numeric.mncs")
reply = subprocess.run([cli, "verify", compound], capture_output=True, timeout=120)
assert reply.returncode == 1, reply.stderr
observed = Counter()
for row in json.loads(reply.stdout):
    _, name, block, _ = row["subject"].split("::")
    observed[name, block == "entry", row["status"]] += 1
expected = Counter()
for name in ("inside", "outside", "inverted", "ambiguous", "incomplete", "reciprocal",
             "eager_check", "predecessor", "bad_predecessor"):
    if not name.endswith("predecessor"):
        expected[name, True, "UNKNOWN"] = 2 if name == "eager_check" else 1
        expected[name, True, "PASS"] = 1
    unsafe = name in ("ambiguous", "incomplete", "bad_predecessor")
    expected[name, False, "UNKNOWN" if unsafe else "PASS"] = 1
assert observed == expected, (observed - expected, expected - observed)

with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "number.json"
    for name, value, answer in [
        ("inside", -2.0, 4.0),
        ("outside", 2.0, 4.0),
        ("inverted", sys.float_info.max, 0.0),
        ("reciprocal", 2.0, 0.5),
        ("eager_check", -0.0, "float div"),
        ("ambiguous", sys.float_info.max, "float mul"),
        ("incomplete", -sys.float_info.max, "float mul"),
        ("predecessor", 16, 15),
        ("bad_predecessor", 0, "integer sub"),
    ]:
        integer = isinstance(value, int)
        arg = ({"integer": {"type": {"bits": 64, "signed": False}, "value": value}}
               if integer else {"float": {"value": value}})
        args.write_text(json.dumps([arg]))
        reply = subprocess.run([cli, "call", compound, "--module", "proofs.compound",
                                "--function", name, "--args", args], capture_output=True, timeout=120)
        call = json.loads(reply.stdout)["call"]
        if isinstance(answer, str):
            assert reply.returncode == 1 and answer in call["failure_reason"], call
        else:
            assert reply.returncode == 0, call
            result = call["returned"][0]
            if integer:
                assert result["integer"]["value"] == answer, result
            else:
                assert result["float"]["bits"] == struct.unpack(">Q", struct.pack(">d", answer))[0], result
print("Verified compound numeric guards, five exact results and four retained traps")

# A weaker initial scale can leave inputs that overflow the second.
# Check both sides of each power-of-two threshold, including division.
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "scale_limits.mncs"
    functions, expected = [], {}
    for exponent in (1, 2, 8, 32):
        for operator in ("mul", "div"):
            for shift in (-1, 0, 1):
                name = f"{operator}_{exponent}_{shift + 1}"
                first = (f"x * {2.0 ** exponent}" if operator == "mul"
                         else f"x / {2.0 ** -exponent:.32f}")
                second = 2.0 ** (exponent + shift)
                functions.append(f"""
fn {name}(x: f64) -> (result: f64) {{
    let checked: f64 = {first};
    return x * {second};
}}
""")
                expected[name] = Counter(["UNKNOWN", "PASS" if shift <= 0 else "UNKNOWN"])
    path.write_text("mncs 0.19;\nmodule proofs.scale_limits;\n" + "".join(functions))
    rows = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))["obligations"]
    for row in rows:
        if "float-finite:" in row["identity"]:
            name = row["subject"].split("::")[1]
            assert bool(row.get("fallback")) == (row["status"] == "UNKNOWN"), row
            expected[name][row["status"]] -= 1
    assert all(not any(counts.values()) for counts in expected.values()), expected
print("Verified 24 neighboring multiplication and division scale cases")

# A shared Boolean excludes cross-arm combinations. Independent conditions
# can realize them, and even one unsafe matching pair must retain its trap.
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "paired.mncs"
    args = Path(directory) / "args.json"
    lines = ["mncs 0.13;", "module proofs.paired;"]
    statuses = {}
    runs = []
    for op, symbol, left, right, answer in (
        ("mul", "*", ("1.0e308", "1.0"), ("1.0", "1.0e308"), 1.0e308),
        ("add", "+", ("1.0e308", "-1.0e308"), ("-1.0e308", "1.0e308"), 0.0),
        ("sub", "-", ("1.0e308", "-1.0e308"), ("1.0e308", "-1.0e308"), 0.0),
        ("div", "/", ("1.0e308", "1.0e-100"), ("1.0e308", "1.0e-100"), 1.0),
    ):
        for mode, condition, yes in (("paired", "p", right[0]),
                                     ("independent", "q", right[0]),
                                     ("unsafe", "p", right[1])):
            name = f"{mode}_{op}"
            lines.append(f"""
fn {name}(p: bool, q: bool) -> (result: f64) {{
    let x: f64 = select(p, {left[0]}, {left[1]});
    let y: f64 = select({condition}, {yes}, {right[1]});
    return x {symbol} y;
}}
""")
            statuses[name] = "PASS" if mode == "paired" else "UNKNOWN"
            runs.append((name, False, False, answer))
            runs.append((name, True, False, answer if mode == "paired" else op))
    path.write_text("\n".join(lines))
    rows = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))["obligations"]
    for row in rows:
        if "float-finite:" in row["identity"]:
            assert row["status"] == statuses.pop(row["subject"].split("::")[1]), row
            assert bool(row["fallback"]) == (row["status"] == "UNKNOWN"), row
    assert not statuses, statuses
    for name, p, q, expected in runs:
        args.write_text(json.dumps([{"boolean": {"value": x}} for x in (p, q)]))
        result = subprocess.run([cli, "call", path, "--module", "proofs.paired",
                                 "--function", name, "--args", args], capture_output=True, timeout=120)
        call = json.loads(result.stdout)["call"]
        if isinstance(expected, str):
            assert result.returncode == 1 and f"float {expected}" in call["failure_reason"], call
        else:
            bits = int.from_bytes(struct.pack(">d", expected), "big")
            assert result.returncode == 0 and call["returned"][0]["float"]["bits"] == bits, call
print("Verified four paired selections, eight unsafe alternatives and 24 executions")

# The first selection is evicted when the 65th one is recorded.
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "selection_budget.mncs"
    lines = ["mncs 0.13;", "module proofs.selection_budget;"]
    for size in (64, 65):
        lines.append(f"fn size{size}(p: bool) -> (result: f64) {{")
        for i in range(size - 1):
            lines.append(f"    let x{i}: f64 = select(p, 1.0e308, 1.0);")
        lines.append("    let y: f64 = select(p, 1.0, 1.0e308);")
        lines.append("    return x0 * y;\n}")
    path.write_text("\n".join(lines))
    rows = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))["obligations"]
    observed = [(r["subject"].split("::")[1], r["status"]) for r in rows if "float-finite:" in r["identity"]]
    assert sorted(observed) == [("size64", "PASS"), ("size65", "UNKNOWN")], observed
print("Verified bounded selection tracking at 64 and 65 entries")
