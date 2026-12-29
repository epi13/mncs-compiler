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
        fn = row["subject"].split("::")[1]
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
    assert actual == Counter(word=1, stem=1, stem_index=2, fixed=1, guarded=1, generic=1, narrow=2, unchecked=1, common=1, smaller=1, projected=1)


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
    for fn, expected in (("wrapped_word", 0), ("stem_run", 42), ("projected_run", 3), ("projected_short", 0), ("run", 2), ("empty_run", 0), ("narrow_run", 3),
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
print("Verified ten span proofs, two indices, an unguarded slice, 27 controls, seven returns and two traps")
