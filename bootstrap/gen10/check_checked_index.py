"""Check the first trap and subsequent array access independently."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

path = Path(__file__).with_name("checked_index.mncs")
proved = {"product", "reverse", "sum", "difference", "chain"}
controls = {"small_factor", "zero_possible", "other", "wrong_side", "earlier"}
cases = sorted(proved | controls)
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp, "args.json")
    rows = json.loads(subprocess.check_output(
        [sys.argv[1], "obligations", path], timeout=60))["obligations"]
    expected = {name: "PASS" if name in proved else "UNKNOWN" for name in cases}
    required_checks = proved.copy()
    for row in rows:
        name = row["subject"].split("::")[1]
        if ":sequence-index-bounds:" in row["identity"]:
            assert row["status"] == expected.pop(name), row
            assert bool(row["fallback"]) == (name not in proved), row
        if ":integer-overflow:" in row["identity"] and name in proved and row["method"] != "language-explicit-Wrapping-semantics":
            assert row["status"] == "UNKNOWN" and row["fallback"], row
            required_checks.remove(name)
    assert not expected, expected
    assert not required_checks, required_checks
    for name in cases:
        for x in (7, 8):
            args.write_text(json.dumps([{"integer": {"value": v}} for v in (x, 0)]))
            proc = subprocess.run([sys.argv[1], "call", path, "--module", "proofs.checked_index",
                                   "--function", name, "--args", args], capture_output=True, timeout=60)
            call = json.loads(proc.stdout)["call"]
            if x == 8:
                assert proc.returncode == 1 and call["status"] == "runtime_failure", call
            else:
                assert proc.returncode == 0 and call["returned"][0]["integer"]["value"] == 17, call
print("Verified ten checked index bounds and 20 executions")
