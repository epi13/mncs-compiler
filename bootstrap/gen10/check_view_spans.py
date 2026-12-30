"""Prove ordered spans, distinguish narrowing, and retain runtime failures."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
fixture = Path(__file__).with_name("view_spans.mncs").read_text()
cases = [
    ("clipped", "a.len < 3", "peer.len < 3"),
    ("clipped", "a.len < 3", "a.len > 3"),
    ("clipped", "a.len < 3, a.len, 3", "a.len < 3, peer.len, 3"),
    ("clipped", "a.len < 3, a.len, 3", "a.len < 3, a.len, 4"),
    ("clipped", "a.len < 3, a.len, 3", "a.len < 4, a.len, 4"),
    ("reversed", "a.len >= limit", "a.len <= limit"),
    ("word", "start > end || ", ""),
    ("word", " || end > text.len", ""),
    ("word", "end > text.len", "end > peer.len"),
    ("word", "end > text.len", "size > text.len"),
    ("word", "text[start..end]", "text[start..size]"),
    ("stem", "text.len == 0", "peer.len == 0"),
    ("stem", "text.len == 0", "text.len == 1"),
    ("stem", "text.len == 0", "text.len > 0"),
    ("stem", "text.len -% 1", "text.len -% 2"),
    ("projected", "b.values[0..b.count]", "peer.values[0..b.count]"),
    ("projected", "b.values[0..b.count]", "b.other[0..b.count]"),
    ("projected", "b.count > b.values.len", "b.count > peer.values.len"),
    ("projected", "b.count > b.values.len", "b.count > b.other.len"),
    ("projected", "b.count > b.values.len", "b.alternate > b.values.len"),
    ("projected", "b.count > b.values.len", "b.count > 8"),
    ("fixed", "a[2..8]", "a[2..9]"),
    ("fixed", "a[2..8]", "a[2..1]"),
    ("guarded", "first > last ||", "first > last &&"),
    ("guarded", "first > last || ", ""),
    ("guarded", " || last > a.len", ""),
    ("generic", "start > a.len", "start == a.len"),
    ("smaller", "i > a.len", "i > b.len"),
    ("smaller", "i > a.len", "i > 8"),
    ("smaller", "if i > a.len { return 0; }", "if i > a.len { let ignored: u64 = 0; }"),
    ("common", "a.len < b.len", "a.len > b.len"),
    ("common", "a.len, b.len);", "b.len, a.len);"),
    ("narrow", "a[2..5]", "a[2..6]"),
]


def check(path, changed=None):
    rows = json.loads(subprocess.check_output([cli, "obligations", str(path)], timeout=90))
    actual = Counter()
    index_states = Counter()
    for row in rows["obligations"]:
        if "sequence-index-bounds" in row["identity"] and "::stem::" in row["subject"]:
            actual["stem_index"] += 1
            index_states[row["status"]] += 1
            if row["status"] == "UNKNOWN":
                assert row["fallback"], row
            else:
                assert row["dependencies"] and row["freshness"] == "current", row
            continue
        if "view-range-valid" not in row["identity"]:
            continue
        fn = row["subject"].split("::")[1].split("__spec_")[0]
        actual[fn] += 1
        unknown = fn == "unchecked" or (fn == changed and
                  (fn != "narrow" or "narrow%24" in row["subject"]))
        if unknown:
            assert row["status"] == "UNKNOWN" and row["fallback"], row
        else:
            assert row["status"] == "PASS" and row["freshness"] == "current", row
            assert row["method"] == "language-proven-view-span" and row["dependencies"]
    # Even without a nonempty guard, reaching text[0] means text[end] succeeded.
    failures = int(changed == "stem")
    if failures and "text.len -% 2" not in path.read_text():
        indices = [r for r in rows["obligations"] if "sequence-index-bounds" in r["identity"]
                   and "::stem::" in r["subject"]]
        earlier = next(r for r in indices if r["status"] == "UNKNOWN")
        later = next(r for r in indices if r["status"] == "PASS")
        assert earlier["subject"] in later["dependencies"] and not later.get("fallback")
    assert index_states == Counter(PASS=2-failures, UNKNOWN=failures), index_states
    assert actual == Counter(clipped=2, reversed=2, word=1, stem=1, stem_index=2, fixed=1, guarded=1, generic=1, narrow=2, unchecked=1, common=1, smaller=1, projected=1)


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "spans.mncs"
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    path.write_text(fixture)
    check(path)
    for fn, old, new in cases:
        assert fixture.count(old) == 1, old
        path.write_text(fixture.replace(old, new))
        check(path, fn)
    for fn, expected in (("clip_empty", 0), ("clip_long", 3), ("clip_limit", 2), ("wrapped_word", 0), ("stem_run", 42), ("projected_run", 3), ("projected_short", 0), ("run", 2), ("empty_run", 0), ("narrow_run", 3),
                         ("invalid_run", "view range end"), ("narrow_run", "narrowed capacity")):
        path.write_text(fixture.replace("a[2..5]", "a[2..6]") if expected == "narrowed capacity" else fixture)
        run = subprocess.run([cli, "call", str(path), "--module", "proof.spans", "--function",
                              fn, "--args", str(args)], capture_output=True, timeout=120)
        call = json.loads(run.stdout)["call"]
        if isinstance(expected, str):
            assert run.returncode == 1 and call["status"] == "runtime_failure", call
            assert expected in call["failure_reason"]
        else:
            assert run.returncode == 0 and call["returned"][0]["integer"]["value"] == expected
print("Verified fourteen span proofs, two indices, an unguarded slice, 33 controls, ten returns and two traps")

# The array constructor can exceed the CFG analysis budget. Its coercion
# still uses adjacent literal endpoints, independent of element count.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "large.mncs"
    source = """mncs 0.19;
module proof.large;
fn count<N: Nat>(xs: [u64; up_to N]) -> (result: u64) { return xs.len; }
"""
    expected = {}
    for n in (257, 512, 628, 1024):
        for kind, data in (("exact", ",".join(map(str, range(n)))), ("repeat", f"0; {n}")):
            name = f"{kind}{n}"
            source += f"fn {name}() -> (result: u64) {{ let xs: [u64; {n}] = [{data}]; return count<{n}>(xs); }}\n"
            expected[name] = "PASS"
    source += """fn dynamic(n: u64) -> (result: u64) {
    let xs: [u64; 628] = [0; 628];
    let v: [u64; up_to 628] = xs[0..n];
    return v.len;
}
fn too_long() -> (result: u64) { return dynamic(629); }
"""
    expected["dynamic"] = "UNKNOWN"
    path.write_text(source)
    for action in ("obligations", "verify"):
        result = subprocess.run([cli, action, str(path)], capture_output=True, timeout=120)
        assert result.returncode == int(action == "verify"), result.stderr
        rows = json.loads(result.stdout)
        if action == "obligations":
            rows = rows["obligations"]
        actual = [(r["subject"].split("::")[1], r["status"]) for r in rows
                  if "view-range-valid:" in r.get("obligation", r.get("identity", ""))]
        assert sorted(actual) == sorted(expected.items()), actual
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name in ("exact628", "repeat1024", "too_long"):
        # Keep each execution independent of unrelated large constructors.
        header = source[:source.index("fn exact257")]
        if name == "too_long":
            body = source[source.index("fn dynamic("):]
        else:
            body = next(line for line in source.splitlines() if line.startswith(f"fn {name}("))
        path.write_text(header + body + "\n")
        result = subprocess.run([cli, "call", str(path), "--module", "proof.large",
                                 "--function", name, "--args", str(args)], capture_output=True, timeout=120)
        call = json.loads(result.stdout)["call"]
        if name == "too_long":
            assert result.returncode == 1 and "view range end" in call["failure_reason"], call
        else:
            assert result.returncode == 0 and call["returned"][0]["integer"]["value"] == {"exact628": 628, "repeat1024": 1024}[name]
print("Verified eight exact coercions, dynamic fallback, two lengths and an overlong trap")

# A concrete destination carries the span check directly. A full slice
# of an arbitrary N cannot be assumed to fit in 1024.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "window.mncs"
    path.write_text("""mncs 0.19;
module audit.window;
fn count<N: Nat>(xs: [byte; up_to N]) -> (result: u64) { return xs.len; }
fn same<N: Nat>(xs: [byte; N]) -> (result: u64) {
    return count<N>(xs[0..xs.len]);
}
fn narrower<N: Nat>(xs: [byte; N]) -> (result: u64) {
    return count<1024>(xs[0..xs.len]);
}
fn bad<N: Nat>(xs: [byte; N], n: u64) -> (result: u64) {
    return count<N>(xs[0..n]);
}
""")
    result = subprocess.run([cli, "verify", str(path)], capture_output=True, timeout=120)
    assert result.returncode == 1, result.stderr
    spans = Counter((r["subject"].split("::")[1],
                     "narrow" if "%24narrow%24" in r["subject"] else "view", r["status"])
                    for r in json.loads(result.stdout) if "view-range-valid:" in r["obligation"])
    assert spans == Counter([("same", "view", "PASS"), ("narrower", "view", "UNKNOWN"),
                             ("bad", "view", "UNKNOWN")]), spans
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    base = path.read_text()
    for n in (1024, 1025):
        path.write_text(base + f"""
fn run() -> (result: u64) {{
    let xs: [byte; {n}] = [0; {n}];
    return narrower<{n}>(xs);
}}
""")
        result = subprocess.run([cli, "call", str(path), "--module", "audit.window",
                                 "--function", "run", "--args", str(args)],
                                capture_output=True, timeout=120)
        call = json.loads(result.stdout)["call"]
        if n == 1024:
            assert result.returncode == 0 and call["returned"][0]["integer"]["value"] == n
        else:
            assert result.returncode == 1 and call["status"] == "runtime_failure", call
            assert "exceeds the declared view capacity" in call["failure_reason"], call
print("Verified generic full slices at and above the concrete destination capacity")
