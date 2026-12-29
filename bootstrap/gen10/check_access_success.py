"""Verify normal-path index evidence, identity restrictions and retained traps."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote

source = Path(__file__).with_name("access_success.mncs")


def run(action, *args, code=0):
    p = subprocess.run([sys.argv[1], action, source, *args], capture_output=True, timeout=120)
    if p.returncode != code:
        raise SystemExit((action, args, p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


rows = run("obligations")["obligations"]
if Counter((r["identity"], r["status"]) for r in rows) != Counter(
    (r["obligation"], r["status"]) for r in run("verify", code=1)
):
    raise SystemExit("verification disagrees with obligations")

groups = defaultdict(list)
for row in rows:
    if any(k in row["identity"] for k in ("sequence-index-bounds:", "sequence-replace-bounds:")):
        groups[row["subject"].split("::")[1]].append(row)

# Each number is the earlier access on which this proof depends.
expected = dict(repeat=[None, 0], larger=[None, 0], smaller=[None, None],
                unrelated=[None, None], other_slot=[None, None], arms=[None, None],
                update=[None, 0], copy=[None, 0, 0])
if groups.keys() != expected.keys():
    raise SystemExit(groups.keys())
for name, premises in expected.items():
    checks = sorted(groups[name], key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
    for row, prior in zip(checks, premises, strict=True):
        if prior is None:
            if row["status"] != "UNKNOWN" or not row.get("fallback"):
                raise SystemExit(("missing runtime check", row))
        elif (row["status"] != "PASS" or row.get("fallback") or row["freshness"] != "current"
              or row["method"] != "language-guarded-sequence-range"
              or checks[prior]["subject"] not in row["dependencies"]):
            raise SystemExit(("missing earlier access", row))

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    args.write_text("[]")
    for name, answer in dict(twice_ok=22, exact_ok=44, updated=42, copied=4, empty=None,
                             short_exact=None, short_view=None, different=None, update_edge=None,
                             copy_edge=None, left=None, right=None).items():
        call = run("call", "--module", "proofs.access_success", "--function", name,
                   "--args", args, code=int(answer is None))["call"]
        if answer is None:
            if call["status"] != "runtime_failure" or "bound" not in call["failure_reason"]:
                raise SystemExit((name, call))
        elif call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit((name, call))
print("Verified 17 ordered bounds obligations, four results and eight retained traps")
