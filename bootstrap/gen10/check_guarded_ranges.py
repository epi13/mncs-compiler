"""Compare range evidence and verifier decisions, including eager select arms."""

from collections import Counter
import json
import itertools
import operator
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

# The largest threshold is 15 and every capacity is <= 9. All larger x
# have identical comparison and bounds outcomes for each expression.
ops = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}
lines = ["mncs 0.13;", "module proofs.guardsweep;"]
cases = {}
for op, reverse, arm, limit, length in itertools.product(
    ops, [True, False], [True, False], [0, 1, 7, 8, 15], [7, 8, 9]
):
    name = f"g{len(cases)}"
    cond = f"limit {op} x" if reverse else f"x {op} limit"
    values = "x, 0" if arm else "0, x"
    lines.append(
        f"fn {name}(x: u64, a: [u64; {length}]) -> (result: u64) {{ "
        f"let limit: u64 = {limit}; return a[select({cond}, {values})]; }}"
    )
    safe = True
    for x in [*range(17), 2**64 - 1]:
        flag = ops[op](limit, x) if reverse else ops[op](x, limit)
        if flag == arm and x >= length:
            safe = False
    cases[name] = "PASS" if safe else "UNKNOWN"

with tempfile.TemporaryDirectory() as directory:
    fixture = Path(directory) / "comparisons.mncs"
    fixture.write_text("\n".join(lines) + "\n", encoding="ascii")
    sweep = json.loads(
        subprocess.check_output([sys.argv[1], "obligations", str(fixture)], timeout=120)
    )
observed = Counter(
    (o["subject"].split("::")[1], o["status"])
    for o in sweep["obligations"]
    if "sequence-index-bounds:" in o["identity"]
)
if observed != Counter(cases.items()):
    raise SystemExit(f"Comparison mismatch {observed - Counter(cases.items())}")
print(f"Verified {len(cases)} comparison and index combinations")

# A successful call fixes one record. Checking a second call, an unrelated
# field or too small a lower bound must not discharge the access.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "returned.mncs"
    path.write_text("""mncs 0.19;
module proof.returned;
record R { items: [byte; up_to 32], other: [byte; up_to 32] }
fn make(r: R) -> (result: R) { return r; }
""" + "".join(f"""
fn {name}(r: R, peer: R) -> (result: byte) {{
    let b: R = make(r);
    let a: [byte; up_to 32] = b.items;
    if {guard} {{ return 0; }}
    return a[1];
}}
""" for name, guard in [
        ("exact", "a.len != 2"), ("lower", "b.items.len < 2"),
        ("short", "a.len < 1"), ("field", "b.other.len != 2"),
        ("separate", "make(peer).items.len != 2"),
    ]))
    result = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
    assert result.returncode == 1, result.stderr
    got = Counter((r["subject"].split("::")[1], r["status"])
                  for r in json.loads(result.stdout) if "sequence-index-bounds:" in r["obligation"])
    assert got == Counter((name, "PASS" if name in ("exact", "lower") else "UNKNOWN")
                          for name in ("exact", "lower", "short", "field", "separate")), got
print("Verified returned record lengths and three independent negative controls")

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "nested.mncs"
    path.write_text("""mncs 0.19;
module proof.nested;
record Row { ids: [byte; up_to 8] }
record Report { rows: [Row; up_to 32] }
fn produce(r: Report) -> (result: Report) { return r; }
""" + "".join(f"""
fn {name}(r: Report) -> (result: byte) {{
    let b: Report = produce(r);
    let rows: [Row; up_to 32] = b.rows;
    if rows.len != 2 {{ return 0; }}
    let row: Row = rows[0];
    let other: Row = rows[1];
    let ids: [byte; up_to 8] = row.ids;
    if {guard} {{ return 0; }}
    return ids[1];
}}
""" for name, guard in [
        ("first", "ids.len != 2"), ("short", "ids.len != 1"),
        ("another", "other.ids.len != 2"),
    ]))
    result = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
    assert result.returncode == 1, result.stderr
    got = Counter((r["subject"].split("::")[1], r["status"])
                  for r in json.loads(result.stdout) if "sequence-index-bounds:" in r["obligation"])
    assert got == Counter({("first", "PASS"): 3, ("short", "PASS"): 2, ("short", "UNKNOWN"): 1,
                           ("another", "PASS"): 2, ("another", "UNKNOWN"): 1}), got
print("Verified nested row lengths, undersized guards and distinct row identities")

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "fields.mncs"
    path.write_text("""mncs 0.19;
module proof.fields;
record State { value: u64, divisor: u64 }
fn safe(s: State) -> (result: u64) {
    if s.divisor == 0 { return 0; }
    return s.value / s.divisor;
}
fn bad(s: State) -> (result: u64) {
    if s.value == 0 { return 0; }
    return s.value / s.divisor;
}
fn wrong_input(s: State, other: State) -> (result: u64) {
    if other.divisor == 0 { return 0; }
    return s.value / s.divisor;
}
fn read<N: Nat>(xs: [byte; N], i: u64) -> (result: byte) {
    if i >= xs.len { return 0; }
    return xs[i];
}
fn unsafe_read<N: Nat>(xs: [byte; N], i: u64) -> (result: byte) {
    if i > xs.len { return 0; }
    return xs[i];
}
""")
    reply = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
    assert reply.returncode == 1, reply.stderr
    got = Counter((r["subject"].split("::")[1], r["status"]) for r in json.loads(reply.stdout))
    assert got == Counter((name, "PASS" if name in ("safe", "read") else "UNKNOWN")
                          for name in ("safe", "bad", "wrong_input", "read", "unsafe_read")), got
print("Verified immutable divisor projections and strict generic array bounds")

source = Path(__file__).with_name("guarded_results.mncs")
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "calls.mncs"
    for changed in (False, True):
        text = source.read_text()
        if changed:
            text = text.replace("c.count == c.argv.len", "c.count >= c.argv.len")
        path.write_text(text)
        reply = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
        assert reply.returncode == 1, reply.stderr
        rows = [r for r in json.loads(reply.stdout) if "sequence-index-bounds:" in r["obligation"]]
        active = {"after_call", "tiny", "direct"}
        if not changed:
            active.add("checked")
        names = ["after_call", "short", "tiny", "tiny", "direct", "checked",
                 "forged", "wrong_record", "reversed", "different"]
        got = Counter((r["subject"].split("::")[1].split("__spec_")[0], r["status"]) for r in rows)
        assert got == Counter((n, "PASS" if n in active else "UNKNOWN") for n in names), got
        if not changed:
            row = next(r for r in rows if "::checked::" in r["subject"])
            assert any(d.endswith("::consistent") for d in row["dependencies"]), row
print("Verified exact guards, returned views and invalidation after weakening helper equality")

slices = Path(__file__).with_name("guarded_slices.mncs").read_text()
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "slices.mncs"
    for before, after, lost in (
        ("", "", ""),
        (" && ", " || ", "checked"),
        ("c.n == c.argv.len", "c.n >= c.argv.len", "checked"),
        ("if first > tail", "if i > tail", "across"),
        ("if tail > hay.len", "if first > hay.len", "across"),
        ("if end > hay.len", "if i > hay.len", ""),  # i < len already implies i + 1 <= len
    ):
        path.write_text(slices.replace(before, after))
        reply = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
        assert reply.returncode == 1, reply.stderr
        rows = json.loads(reply.stdout)
        got = Counter((r["subject"].split("::")[1], r["status"]) for r in rows
                      if r["obligation"].split(":")[-2] in ("sequence-index-bounds", "view-range-valid"))
        active = {"checked", "prefix", "across"} - {lost}
        assert got == Counter((name, "PASS" if name in active else "UNKNOWN")
                              for name in ("checked", "wrong_count", "prefix", "across", "unchecked")), (before, got)
        sums = [r["status"] for r in rows if "integer-overflow:" in r["obligation"]]
        assert sums == ["PASS"] * 4, sums
print("Verified computed endpoints, conjunctive counts and weakened guards")

for fixture, unknown in (
    ("guarded_signed", [("shifted", "signed-division-overflow"),
                        ("product", "signed-division-overflow")]),
    ("linked_spans", [("unsafe_prefix", "view-range-valid"),
                      ("unrelated", "sequence-index-bounds")]),
):
    path = Path(__file__).with_name(fixture + ".mncs")
    reply = subprocess.run([sys.argv[1], "verify", path], capture_output=True, timeout=90)
    assert reply.returncode == 1, reply.stderr
    rows = json.loads(reply.stdout)
    facts = Counter((r["subject"].split("::")[1], r["obligation"].split(":")[-2], r["status"])
                    for r in rows)
    assert Counter((fn, kind) for (fn, kind, status), count in facts.items()
                   for _ in range(count) if status != "PASS") == Counter(unknown), facts
    if fixture == "guarded_signed":
        for fn in ("square", "product"):
            assert facts[fn, "integer-overflow", "PASS"] == facts[fn, "divisor-nonzero", "PASS"] == 1
        for fn in ("checked", "square"):
            assert facts[fn, "signed-division-overflow", "PASS"] == 1
    else:
        for fn in ("prefix", "interior", "scanned"):
            assert facts[fn, "view-range-valid", "PASS"] == 1
        assert facts["nested", "sequence-index-bounds", "PASS"] >= 4
print("Verified signed product guards, strict prefixes and repeated row paths")

args = Path(__file__).with_name("guarded_arguments.mncs")
reply = subprocess.run([sys.argv[1], "verify", args], capture_output=True, timeout=90)
assert reply.returncode == 1, reply.stderr
reads = Counter((r["subject"].split("::")[1], r["status"]) for r in json.loads(reply.stdout)
                if "sequence-index-bounds:" in r["obligation"])
assert reads == Counter([(name, "PASS") for name in ("combined", "reversed", "separate", "nested")] +
                        [(name, "UNKNOWN") for name in ("either", "wrong_field", "wrong_base", "too_short",
                                                         "other_helper", "other_count")]), reads
divisors = Counter((r["subject"].split("::")[1], r["status"]) for r in json.loads(reply.stdout)
                   if "divisor-nonzero:" in r["obligation"])
assert divisors == Counter([("quotient", "PASS"), ("other_divisor", "UNKNOWN")]), divisors
with tempfile.TemporaryDirectory() as folder:
    empty = Path(folder) / "args.json"
    empty.write_text("[]")
    for function in ("trap_helper", "trap_count", "trap_div"):
        reply = subprocess.run([sys.argv[1], "call", args, "--module", "audit.arguments",
                                "--function", function, "--args", empty], capture_output=True, timeout=90)
        reason = json.loads(reply.stdout)["call"]["failure_reason"]
        expected = "integer div overflow" if function == "trap_div" else "sequence index out of bounds"
        assert expected in reason, reply.stdout
print("Verified nested argument lengths and product guards with distinct sibling paths")

arity = Path(__file__).with_name("guarded_arity.mncs")
reply = subprocess.run([sys.argv[1], "verify", arity], capture_output=True, timeout=90)
assert reply.returncode == 1, reply.stderr
expected = Counter()
for kind, safe, unsafe in (
    ("sequence-index-bounds", "narrow explicit_min allowed last alias_choice alias_slot helper_choice helper_slot scan guarded_scan negated range_choice inverted_choice alias_range",
     "count_only short_arm foreign_arm short_choice loose other_count skip_check stale negated_limit upper_only weak_choice"),
    ("integer-overflow", "last helper_last scan scan skip_check skip_check stale stale guarded_scan guarded_scan negated_difference", "foreign_last too_far wrong_difference"),
    ("view-range-valid", "suffix alias_suffix", "suffix_short missing"),
    ("call-authority-closure", "helper_choice helper_last helper_slot trap_limit trap_upper trap_short trap_difference", ""),
):
    for status, names in (("PASS", safe), ("UNKNOWN", unsafe)):
        for name in names.split():
            expected[name, kind, status] += 1
got = Counter((r["subject"].split("::")[1], r["obligation"].split(":")[-2], r["status"])
              for r in json.loads(reply.stdout) if ":iteration-" not in r["obligation"])
assert got == expected, (got - expected, expected - got)
print("Verified alternative arities, suffixes and checked length subtraction")

fields = Path(__file__).with_name("guarded_fields.mncs")
reply = subprocess.run([sys.argv[1], "verify", fields], capture_output=True, timeout=90)
assert reply.returncode == 1, reply.stderr
got = Counter((r["subject"].split("::")[1], r["obligation"].split(":")[-2], r["status"])
              for r in json.loads(reply.stdout))
expected = Counter([("read", "sequence-index-bounds", "PASS"),
                    ("trap", "call-authority-closure", "PASS"),
                    ("nested_trap", "call-authority-closure", "PASS")])
for status, names in (("PASS", "scaled scaled previous square deep distance"),
                      ("UNKNOWN", "sibling other bypass large neighbor foreign")):
    for name in names.split():
        expected[name, "integer-overflow", status] += 1
assert got == expected, (got - expected, expected - got)
with tempfile.TemporaryDirectory() as folder:
    empty = Path(folder) / "args.json"
    empty.write_text("[]")
    for function, operation in (("trap", "add"), ("nested_trap", "mul")):
        reply = subprocess.run([sys.argv[1], "call", fields, "--module", "audit.fields",
                                "--function", function, "--args", empty], capture_output=True, timeout=90)
        reason = json.loads(reply.stdout)["call"]["failure_reason"]
        assert f"integer {operation} overflow" in reason, reply.stdout
print("Verified nested parameter fields and reproduced both sibling field overflows")

with tempfile.TemporaryDirectory() as folder:
    empty = Path(folder) / "args.json"
    empty.write_text("[]")
    for name in ("trap_limit", "trap_upper", "trap_short", "trap_difference"):
        reply = subprocess.run([sys.argv[1], "call", arity, "--module", "audit.arity",
                                "--function", name, "--args", empty], capture_output=True, timeout=90)
        reason = json.loads(reply.stdout)["call"]["failure_reason"]
        failure = "integer sub overflow" if name == "trap_difference" else "sequence index out of bounds"
        assert reply.returncode == 1 and failure in reason, (name, reply.stdout)
print("Verified negated guards and four retained sequence and subtraction traps")
