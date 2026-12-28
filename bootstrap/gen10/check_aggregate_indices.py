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
    for field in ["header", "backedge"]:
        changed = json.loads(raw)
        body = next(f["body"] for f in changed["functions"] if f["name"] == "interleave")
        target = body["bounded_iterations"][0][field]
        block = next(b for b in body["blocks"] if b["id"] == target)
        block["operations"][-2]["kind"]["constant"]["value"] += 1
        program.write_text(json.dumps(changed))
        updates = [r for r in run("obligations", program)["obligations"]
                   if "sequence-replace-bounds" in r["identity"] and "::interleave::" in r["subject"]]
        assert len(updates) == 2 and all(r["status"] == "UNKNOWN" for r in updates), updates
print("Verified exact updates, wrapping and short-buffer failures, and altered countdowns")
