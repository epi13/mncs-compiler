"""Exact sequence updates using independent countdown facts and retained checks."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]


def run(*args, code=0):
    p = subprocess.run([cli, *args], capture_output=True, timeout=90)
    if p.returncode != code:
        raise SystemExit((args, p.stdout[:300], p.stderr[:300]))
    return json.loads(p.stdout)


with tempfile.TemporaryDirectory() as directory:
    program = Path(directory) / "program.json"
    request = Path(directory) / "request.json"
    raw = run("canonicalize", Path(__file__).with_name("aggregate_indices.mncs"))["json"]
    program.write_text(raw)
    rows = run("obligations", program)["obligations"]
    verdicts = run("verify", program, code=1)
    assert Counter((r["identity"], r["status"]) for r in rows) == Counter(
        (r["obligation"], r["status"]) for r in verdicts)
    seen = Counter()
    for row in rows:
        if "sequence-replace-bounds" not in row["identity"]:
            continue
        name = row["subject"].split("::")[1]
        seen[name] += 1
        if name == "interleave":
            assert row["status"] == "PASS" and row["method"] == "language-exact-sequence-range"
            assert row["freshness"] == "current" and not row.get("fallback")
        else:
            assert row["status"] == "UNKNOWN" and row["fallback"]
    assert seen == Counter(interleave=2, short=1, wrap=1)
    for name, data, expected in [
        ("interleave", list(range(32)), [i // 2 for i in range(64)]),
        ("short", [1, 2, 3], None), ("wrap", [1, 2, 3], None),
    ]:
        arg = {"sequence": {"values": [{"byte": {"value": v}} for v in data]}}
        req = dict(schema_version="0.1", arguments=[arg], step_budget=5000,
                   target=dict(module="proofs.aggregate_indices", function=name))
        request.write_text(json.dumps(req))
        result = run("execute", program, request, code=int(expected is None))
        if expected is None:
            assert result["status"] == "runtime_failure", result
            assert "outside the exact bound" in result["failure"]["reason"], result["failure"]
        else:
            values = result["returned"][0]["sequence"]["values"]
            assert [v["byte"]["value"] for v in values] == expected
    # A checked step of two still decreases the positive remaining count
    # on every successful backedge. A wrapping step can instead underflow.
    for field, wrapping, expected_status in [
        ("header", False, "UNKNOWN"),
        ("backedge", False, "PASS"),
        ("backedge", True, "UNKNOWN"),
    ]:
        changed = json.loads(raw)
        body = next(f["body"] for f in changed["functions"] if f["name"] == "interleave")
        target = body["bounded_iterations"][0][field]
        block = next(b for b in body["blocks"] if b["id"] == target)
        block["operations"][-2]["kind"]["constant"]["value"] += 1
        if wrapping:
            step = block["operations"][-1]["kind"]["integer"]
            assert step["operator"] == "sub" and step["intent"] == "checked"
            step["intent"] = "wrapping"
        program.write_text(json.dumps(changed))
        updates = [r for r in run("obligations", program)["obligations"]
                   if "sequence-replace-bounds" in r["identity"] and "::interleave::" in r["subject"]]
        assert len(updates) == 2 and all(r["status"] == expected_status for r in updates), updates
print("Verified exact updates, wrapping and short-buffer failures, and altered countdowns")

# Exactly three increments reach u64::MAX. An extra increment, a higher
# initial value, or reading another field must retain the checked trap.
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "counts.mncs"
    request = Path(directory) / "request.json"
    request.write_text(json.dumps(dict(schema_version="0.1", arguments=[], step_budget=5000,
                                       target=dict(module="proofs.aggregate_indices", function="count"))))
    source = Path(__file__).with_name("aggregate_indices.mncs").read_text()
    for old, new in [
        ("state.current + 1", "state.current + 1"),
        ("state.current + 1", "1 + state.current"),
        ("18446744073709551612", "18446744073709551613"),
        ("state.current + 1", "state.other + 1"),
        ("state.current + 1", "state.current + 2"),
        ("up_to 3 carrying state", "up_to 4 carrying state"),
    ]:
        assert old in source
        path.write_text(source.replace(old, new))
        safe = new in ("state.current + 1", "1 + state.current")
        selected = [r for r in run("obligations", path)["obligations"]
                    if "::count::" in r["subject"] and "integer-overflow" in r["identity"]
                    and r["method"] in ("language-range-arithmetic-sound", "symbolic-Checked")]
        assert len(selected) == 1 and selected[0]["status"] == ("PASS" if safe else "UNKNOWN"), selected
        result = run("execute", path, request, code=int(not safe))
        if safe:
            assert result["returned"][0]["integer"]["value"] == 2**64 - 1
        else:
            assert result["status"] == "runtime_failure" and "overflow" in result["failure"]["reason"]
print("Verified both addition orders and four record overflow traps")
