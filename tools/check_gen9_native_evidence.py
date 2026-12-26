"""Compare frozen operational outcomes without combining different inventory denominators."""
from pathlib import Path
import hashlib
import json
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
DATA = EVIDENCE / "gen9-native-20261225"


def read(name):
    return json.loads((DATA / (name + ".json")).read_text())


def check(condition, label):
    if not condition:
        raise ValueError(label)


def outcomes(report):
    keys = ("repository", "module", "function", "verdict", "cases_passed", "cases_total")
    return Counter(tuple(row.get(k) for k in keys) for row in report["results"])


def main():
    fixed = read("receipt")
    check(fixed["passed"] and all(fixed["checks"].values()), "native fixed point")
    digest = fixed["builds"][0]["output"]["sealed_sha256"]
    parent = fixed["parent"]
    for i, build in enumerate(fixed["builds"], start=1):
        prov = read(f"stage{i}.artifact.provenance")
        check(prov["receipt_sha256"] == hashlib.sha256((DATA / "receipt.json").read_bytes()).hexdigest(), "receipt digest")
        check(prov["artifact_sha256"] == digest == build["output"]["sealed_sha256"], "artifact")
        check(prov["producer_sha256"] == parent == build["input"], "producer")
        check(prov["compiler_source_manifest_sha256"] == fixed["manifest"], "manifest")
        parent = digest
    historical = json.loads((EVIDENCE / "phase3-gen8-ecosystem-expansion-20261224.json").read_text())
    replay = read("ecosystem")
    check(replay["compiler_artifact_sha256"] == digest, "ecosystem compiler")
    check(len(replay["results"]) == 387 and outcomes(replay) == outcomes(historical), "cohort drift")
    for suite in ("core", "rest", "baseline", "diagnostics"):
        check(read(suite)["compiler_under_test"]["artifact_sha256"] == digest, suite)
    for name, total in (("core", 4), ("rest", 11)):
        summary = read(name)["summary"]
        check(summary["total_cases"] == total and not summary["discrepancies"], name)
    check(not set(read("core")["cases"]) & set(read("rest")["cases"]), "duplicate core cases")
    baseline = read("baseline")
    check([r["id"] for r in baseline["results"] if r["status"] != "behaviorally_verified"] == ["stdlib-core-numeric"]
          and len(baseline["results"]) == 92, "baseline drift")
    check(read("diagnostics")["summary"]["verified_controls_count"] == 17, "diagnostics")
    rollback = read("rollback")
    check(rollback["all_checks_passed"] and rollback["new_generation_artifact_sha256"] == digest
          and rollback["rollback_generation_artifact_sha256"] == fixed["parent"], "rollback")
    print("Experimental native receipts agree", digest)


if __name__ == "__main__":
    main()

