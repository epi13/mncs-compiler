"""Check each proof and remove one necessary premise at a time."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("guarded_sequences.mncs").read_text()
mutations = [
    ("generic", "i >= v.len", "i > v.len"),
    ("generic", "v.len", "other.len"),
    ("generic", "||", "&&"),
    ("generic", "v[i]", "other[i]"),
    ("exact", "a.len != 3", "a.len == 3"),
    ("exact", "a.len != 3", "b.len != 3"),
    ("exact", "a.len != 3", "a.len != 2"),
    ("exact", "a.len != 3 || flag", "a.len != 3 && flag"),
    ("exact", "a[2]", "a[3]"),
    ("exact", "a[2]", "b[2]"),
    ("exact", "if a.len != 3 || flag { return 0; }", "if a.len != 3 || flag {} else {}"),
    ("reversed", "four == a.len", "four != a.len"),
    ("reversed", "i & 3", "i & 7"),
    ("minimum", "a.len <= 2", "a.len < 2"),
    ("fixed", "cursor < 8", "cursor < 9"),
    ("fixed", "cursor < 8", "cursor <= 8"),
    ("fixed", "enabled &&", "enabled ||"),
    ("scan", "a.len == 0", "b.len == 0"),
    ("scan", "i < n &&", "i < n ||"),
    ("scan", "i < limit", "i <= limit"),
    ("scan", "i < limit", "i < n"),
    ("scan", "start +% i, 0", "start +% n, 0"),
    ("scan", "start +% i, 0", "start +% i, 1"),
    ("scan", "a[slot]", "b[slot]"),
    ("read", "i < size", "i <= size"),
    ("read", "n <= a.len", "n <= b.len"),
    ("read", "n, a.len", "n, b.len"),
    ("read", "return a[i]", "return b[i]"),
    ("read", "if i < size { return a[i]; }\n    return 0;",
     "if i < size {} else {}\n    return a[i];"),
    ("update", "b.length >= 8", "b.length > 8"),
    ("update", "!enabled ||", "!enabled &&"),
    ("update", "b.length, 42", "b.other, 42"),
    ("window", "count == 0 || count > 8", "count == 0"),
    ("window", "start >= size", "start > size"),
    ("window", "start +% count > size", "count > size"),
    ("window", "i < count", "i <= count"),
    ("window", "start +% i", "start +% count"),
    ("window", "start +% i, 0", "start +% i, 1"),
]


def check(path, unknown=None):
    raw = subprocess.check_output([sys.argv[1], "obligations", str(path)], timeout=90)
    seen = set()
    for row in json.loads(raw)["obligations"]:
        if not any(k in row["identity"] for k in ("sequence-index-bounds", "sequence-replace-bounds")):
            continue
        name = row["subject"].split("::")[1]
        assert name not in seen
        seen.add(name)
        if name == unknown:
            assert row["status"] == "UNKNOWN" and row["fallback"], row
        else:
            assert row["status"] == "PASS" and row["freshness"] == "current", row
            assert row["method"] == "language-guarded-sequence-range"
            assert any(":block:" in d for d in row["dependencies"])
    assert seen == {"read", "update", "window", "scan", "fixed", "exact", "reversed", "minimum", "generic"}


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "guards.mncs"
    path.write_text(source)
    check(path)
    for name, old, new in mutations:
        start = source.index("fn " + name + ("<" if name == "generic" else "("))
        assert old in source[start:]
        path.write_text(source[:start] + source[start:].replace(old, new, 1))
        check(path, name)
print("9 guarded accesses and 38 missing-premise controls passed")

# The third window iteration selects slot zero, so the sum is 20+30+10.
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "guards.mncs"
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name, expected in (("wrapped", 40), ("good", 60), ("empty", 0), ("edge", 0), ("edge", None),
                           ("third", 30), ("fewer", 0), ("fewer", None)):
        altered = source.replace("a.len != 3", "a.len != 2") if name == "fewer" else source.replace("i < size", "i <= size")
        path.write_text(source if expected is not None else altered)
        run = subprocess.run(
            [sys.argv[1], "call", str(path), "--module", "proof.guarded_sequences",
             "--function", name, "--args", str(args)],
            capture_output=True, timeout=120,
        )
        call = json.loads(run.stdout)["call"]
        if expected is None:
            assert run.returncode == 1 and call["status"] == "runtime_failure"
            assert "sequence index out of bounds" in call["failure_reason"]
        else:
            assert run.returncode == 0 and call["status"] == "returned"
            assert call["returned"][0]["integer"]["value"] == expected
print("Six exact returns and two out-of-bounds traps verified")
