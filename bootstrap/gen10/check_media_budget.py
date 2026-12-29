"""Check the decoded image byte budget in a pinned Media source tree."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote

cli, media, stdlib = map(Path, sys.argv[1:])
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    shutil.copytree(media / "src/media", root / "media")
    source = root / "media/limits.mncs"
    original = source.read_text()
    env = dict(os.environ, MNCS_LIBRARY_PATH=os.pathsep.join(map(str, [root, stdlib / "library"])))

    def check(old, new, states):
        if original.count(old) != 1:
            raise SystemExit(("unexpected Media source", old))
        source.write_text(original.replace(old, new))
        report = json.loads(subprocess.check_output([cli, "obligations", source], env=env, timeout=120))
        rows = [r for r in report["obligations"] if "::budget_guarded::" in r["subject"]]
        divisors = [r for r in rows if ":divisor-nonzero:" in r["identity"]]
        products = [r for r in rows if ":integer-overflow:" in r["identity"]]
        products.sort(key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
        if [r["status"] for r in products] != states:
            raise SystemExit((new, products))
        if old == new and (len(divisors) != 2 or any(r["status"] != "PASS" for r in divisors)):
            raise SystemExit(("missing divisor proofs", divisors))
        for r in products:
            if r["status"] == "PASS":
                if (r["method"] != "language-guarded-unsigned-product" or r.get("fallback")
                        or r["freshness"] != "current" or len(r["dependencies"]) < 3):
                    raise SystemExit(("missing product evidence", r))
            elif not r.get("fallback"):
                raise SystemExit(("missing runtime guard", r))

    guard = "d.w > b.max_bytes / lanes / height"
    check(guard, guard, ["PASS", "PASS"])
    check(guard, "d.w > b.max_bytes / height", ["PASS", "UNKNOWN"])
    check(guard, "d.h > b.max_bytes / lanes / height", ["UNKNOWN", "UNKNOWN"])
    check(guard, "d.w > b.max_bytes / lanes / lanes", ["UNKNOWN", "UNKNOWN"])
    check("d.w * height * lanes", "d.w * height * channels(f)", ["PASS", "UNKNOWN"])
    check("d.w * height * lanes", "d.w * height * height", ["PASS", "UNKNOWN"])
    check(guard, "d.w > b.max_bytes / height / lanes", ["PASS", "PASS"])
print("Verified Media budget divisors, both divisor orders and five missing-premise controls")

# Compare two instances of one record type and exercise a loop that changes
# the result of the same call instruction on successive visits.
fixture = Path(__file__).with_name("projected_budget.mncs")
rows = json.loads(subprocess.check_output([cli, "obligations", fixture], timeout=120))["obligations"]
for name, statuses in (("projected", ["PASS", "PASS"]), ("once", ["PASS"]),
                       ("revisited", ["UNKNOWN"]), ("other_shape", ["UNKNOWN"])):
    products = [r for r in rows if f"::{name}::" in r["subject"]
                and ":integer-overflow:" in r["identity"]
                and r["method"] not in ("language-bounded-iteration-counter-decrement",
                                        "language-explicit-Wrapping-semantics")]
    if [r["status"] for r in products] != statuses:
        raise SystemExit((name, products))
    for row in products:
        if row["status"] == "UNKNOWN" and not row.get("fallback"):
            raise SystemExit(row)
        if row["status"] == "PASS" and row["method"] != "language-guarded-unsigned-product":
            raise SystemExit(row)
with tempfile.TemporaryDirectory() as tmp:
    args = Path(tmp) / "args.json"
    args.write_text("[]")
    for name in ("stable", "overflow", "distinct"):
        result = subprocess.run([cli, "call", fixture, "--module", "proof.fields",
                                 "--function", name, "--args", args], capture_output=True, timeout=120)
        call = json.loads(result.stdout)["call"]
        if name == "stable":
            if result.returncode or call["returned"][0]["integer"]["value"] != 24:
                raise SystemExit(call)
        elif (result.returncode != 1 or call["status"] != "runtime_failure"
              or "integer mul overflow" not in call["failure_reason"]):
            raise SystemExit(call)
print("Verified projected factors, a loop-invariant call result and two retained overflow traps")
