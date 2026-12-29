"""Verify normal-path index evidence, identity restrictions and retained traps."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote


def run(source, action, *args, code=0):
    p = subprocess.run([sys.argv[1], action, source, *args], capture_output=True, timeout=120)
    if p.returncode != code:
        raise SystemExit((action, args, p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


def check(module, expected, answers):
    source = Path(__file__).with_name(module + ".mncs")
    rows = run(source, "obligations")["obligations"]
    if Counter((r["identity"], r["status"]) for r in rows) != Counter(
        (r["obligation"], r["status"]) for r in run(source, "verify", code=1)
    ):
        raise SystemExit("verification disagrees with obligations")

    groups = defaultdict(list)
    for row in rows:
        if any(k in row["identity"] for k in ("sequence-index-bounds:", "sequence-replace-bounds:")):
            groups[row["subject"].split("::")[1]].append(row)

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
                  or {c["subject"] for c in checks}.intersection(row["dependencies"])
                  != {row["subject"], *(checks[i]["subject"] for i in prior)}):
                raise SystemExit(("missing earlier access", row))

    with tempfile.TemporaryDirectory() as directory:
        args = Path(directory) / "args.json"
        args.write_text("[]")
        for name, answer in answers.items():
            call = run(source, "call", "--module", f"proofs.{module}", "--function", name,
                       "--args", args, code=int(not isinstance(answer, int)))["call"]
            if not isinstance(answer, int):
                if call["status"] != "runtime_failure" or (answer or "bound") not in call["failure_reason"]:
                    raise SystemExit((name, call))
            elif call["returned"][0]["integer"]["value"] != answer:
                raise SystemExit((name, call))


# Numbers identify the earlier accesses on which a proof depends.
check("access_success",
      dict(repeat=[None, [0]], larger=[None, [0]], smaller=[None, None],
           unrelated=[None, None], other_slot=[None, None], arms=[None, None],
           update=[None, [0]], copy=[None, [0], [0]]),
      dict(twice_ok=22, exact_ok=44, updated=42, copied=4, empty=None,
           short_exact=None, short_view=None, different=None, update_edge=None,
           copy_edge=None, left=None, right=None))
check("access_paths",
      dict(repeated=[None, [0]], different=[None, None], diamond=[None, None, [0, 1]],
           bypass=[None, None], exact=[None, [0]], foreign=[None, None],
           skipped=[None, None], fixed=[None, [0]]),
      dict(field_ok=7, left_ok=11, right_ok=13, exact_ok=3, three_trips=20,
           field_edge=None, left_edge=None, right_edge=None, open_path=None,
           foreign_edge=None, zero_trips=None, first_edge=None))
check("access_order",
      dict(stride=[None, [0]], retreat=[None, [0]], first=[None, [0]],
           bounded=[None, [0]], past=[None, None], wrap_add=[None, None],
           wrap_sub=[None, None]),
      dict(stride_ok=8, retreat_ok=8, first_ok=3, mask_ok=3, empty=None,
           too_far=None, add_edge=None, sub_edge=None,
           overflow="integer add overflow", underflow="integer sub overflow"))
print("Verified 48 bounds obligations, 13 results and 21 retained traps")
