"""Shared exact Nat lengths, unrelated views, and the empty specialization."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, real, run

source = Path(__file__).with_name("paired_lengths.mncs")
cli = sys.argv[1]
report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
verified = subprocess.run([cli, "verify", source], capture_output=True, timeout=120)
if verified.returncode not in (0, 1):
    raise SystemExit(verified.stderr[:500])
decisions = {r["obligation"]: r["status"] for r in json.loads(verified.stdout)}
expected = {
    "float-finite": {"ratio": "PASS", "unsafe_ratio": "UNKNOWN", "views": "UNKNOWN",
                     "distinct": "UNKNOWN"},
    "integer-overflow": {"delta": "PASS", "last": "PASS", "view_last": "PASS",
                         "view_delta": "UNKNOWN"},
    "sequence-index-bounds": {"last": "PASS", "view_last": "UNKNOWN"},
}
for row in report["obligations"]:
    name = row["subject"].split("::")[1]
    kind = row["identity"].split(":")[4]
    if kind not in expected:
        continue
    wanted = "UNKNOWN" if name.startswith("unsafe_ratio__spec_") else expected[kind].pop(name)
    if row["status"] != wanted or decisions.get(row["identity"]) != wanted:
        raise SystemExit((name, kind, row))
    if wanted == "PASS" and (row["freshness"] != "current" or row.get("fallback")):
        raise SystemExit(row)
if any(expected.values()):
    raise SystemExit(("missing proofs", expected))

tests = []


def number(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def add(name, widths, lengths, expected):
    args = [{"sequence": {"values": [real(i + 1) for i in range(n)]}} for n in lengths]
    item = case(f"{name}_{len(tests)}", name, args, expected, module="proofs.paired")
    if widths:
        item["request"]["type_arguments"] = [{"kind": "nat", "value": w} for w in widths]
    tests.append(item)


add("empty", [], [], None)
for n in (0, 1, 2, 3, 8):
    add("ratio", [n], [n, n], real(1.0 / n if n else 0.0))
    add("last", [n], [n, n], real(n))
    add("delta", [n], [n, n], number(0))
    for m in (0, 1, 2, 3, 8):
        ratio = real(0.0) if not n else real(1.0 / m) if m else None
        add("views", [8], [n, m], ratio)
        add("distinct", [n, m], [n, m], ratio)
        add("view_last", [8], [n, m], real(n) if n <= m else None)
        add("view_delta", [8], [n, m], number(n-m) if n >= m else None)

with tempfile.TemporaryDirectory() as tmp:
    run(source, tests, Path(tmp))

    # Reject a host that supplies incompatible live lengths for one exact N.
    tests.clear()
    add("ratio", [1], [1, 0], None)
    tests[0]["expected_status"] = "invalid_request"
    corpus = Path(tmp) / "mismatch.json"
    corpus.write_text(json.dumps(dict(schema_version="0.2", name="mismatch", cases=tests)))
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        result = subprocess.run([cli, "experiment", "run", source, "--backend", backend,
                                 "--corpus", corpus, "--output-dir", Path(tmp) / backend / "invalid"],
                                capture_output=True, timeout=120)
        report = json.loads(result.stdout)
        row, = report["cases"]
        if (result.returncode != 1 or report["backend"]["name"] != backend
                or row["status"] != "invalid_request" or row["steps"] != 0 or row["returned"]
                or "sequence length mismatch" not in row["failure_reason"]):
            raise SystemExit((backend, row))
    print("All five backends rejected mismatched exact lengths before execution")
