"""Roll an operator-approved set of Gen-10 binaries, one Fabric worker at a time."""

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from mncs_fabric.api import FabricClient
from mncs_fabric.artifacts import build_manifest
from mncs_fabric.bundles import build_bundle_archive
from mncs_fabric.models import validate_job_plan
from mncs_fabric.receipts import verify_execution_receipt

HERE = Path(__file__).resolve().parent

PROOF_GATE_LAUNCHER = """\
import os, pathlib, shutil, subprocess, sys
cli = shutil.which(sys.argv[1])
if not cli:
    raise SystemExit("Gen-10 missing from PATH")
proofs = pathlib.Path("proofs")
proofs.mkdir(exist_ok=True)
report = subprocess.check_output([cli, "obligations", "static_proofs.mncs"], timeout=60)
(proofs / "report").write_bytes(report)
lib = os.environ.get("MNCS_LIBRARY_PATH")
if not lib:
    raise SystemExit("MNCS_LIBRARY_PATH missing")
proc = subprocess.run(
    [
        cli, "run-app", "proof_gate.json", "--no-cache",
        "--library", lib, "--step-budget", "128000000",
        "--grant-fs", "fs_root=proofs",
        "--grant-sha256", f"binary={cli}",
    ],
    stdin=subprocess.DEVNULL,
    timeout=90,
)
raise SystemExit(proc.returncode)
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(plan):
    require(isinstance(plan, list) and 0 < len(plan) <= 64, "invalid rollout size")
    seen = set()
    for item in plan:
        require(set(item) == {"worker", "sha256"}, "unexpected release fields")
        name = item["worker"]
        require(
            re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", name)
            and name not in seen,
            "invalid or duplicate target",
        )
        require(re.fullmatch("[0-9a-f]{64}", item["sha256"]), "invalid release digest")
        seen.add(name)
    return seen


def probe(client, worker, evidence):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "bundle"
        root.mkdir()
        for name in ("static_proofs.mncs", "proof_gate.mncs", "proof_gate.json"):
            shutil.copyfile(HERE / name, root / name)
        (root / "run_proof_gate.py").write_text(PROOF_GATE_LAUNCHER, encoding="utf-8")
        archive = Path(tmp) / "checks.zip"
        manifest = build_manifest(root)
        build_bundle_archive(root, archive)
        identity = manifest["manifest_identity"]
        plan = validate_job_plan(
            {
                "schema_version": "mncs-fabric.job-plan.v0.1",
                "job_id": f"gen10-proofs-{time.time_ns()}",
                "candidate_identity": identity,
                "evaluator_identity": None,
                "artifact_manifest_identity": identity,
                "argv": ["@python", "run_proof_gate.py", "mncs-gen10"],
                "working_directory": ".",
                "timeout_seconds": 120,
                "output_limit_bytes": 16384,
                "environment": {},
                "required_capabilities": ["python", "tool:mncs-gen10"],
                "result_paths": [],
                "network_policy": "DECLARED_OFFLINE",
            }
        )
        (result,) = client.execute(
            plan, manifest, worker_id=worker, execution_bundle_archive=archive
        )
    with (evidence / (plan["job_id"] + ".json")).open("x") as out:
        json.dump(result, out)
    require(
        result["worker_identity"] == worker
        and result["job_identity"] == plan["job_identity"]
        and result["disposition"] == "EXECUTED",
        "wrong execution binding",
    )
    receipt = result["receipt"]
    require(
        verify_execution_receipt(receipt)["outcome"] == "PASS"
        and receipt["extensions"]["mncs-fabric:node-label"] == worker,
        "invalid worker receipt",
    )
    record = result["record"]
    require(
        record["outcome"] == "PASS"
        and receipt["extensions"]["mncs-fabric:execution-outcome"] == "PASS"
        and not record["stdout"]["truncated"],
        f"{worker}: regression failed",
    )
    report = json.loads(record["stdout"]["captured_utf8"].splitlines()[-1])
    require(report["checks"] == len(report["results"]) == 15, "incomplete proof set")
    return report


def roll(plan, verify, change=None):
    validate(plan)
    reference = None
    for item in plan:
        worker, digest = item["worker"], item["sha256"]
        # Hooks must be idempotent and retain the previous release. A transport
        # failure during activation is indeterminate and stops further changes.
        changed = change("activate", worker, digest) if change else False
        try:
            report = verify(worker)
            require(report["sha256"] == digest, f"{worker}: wrong executable")
            if reference is None:
                reference = report["results"]
            require(report["results"] == reference, f"{worker}: inconsistent proofs")
        except Exception:
            if changed:
                change("rollback", worker, digest)
            raise
        print(worker, digest, "15 verified", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--state", type=Path, default=Path.home() / ".local/state/mncs-fabric"
    )
    parser.add_argument(
        "--hooks", type=Path, help="trusted local hook directory, omitted for audit"
    )
    args = parser.parse_args()
    evidence = args.state / "gen10-rollouts"
    evidence.mkdir(mode=0o700, exist_ok=True)
    with (evidence / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = json.loads(args.manifest.read_text())
        targets = validate(plan)
        client = FabricClient.connect(args.state / "controller.sock", timeout=90)
        try:
            ready = {
                row["worker_id"]
                for row in client.fleet()
                if row["available"]
                and "tool:mncs-gen10" in row["capabilities"]
                and "python" in row["capabilities"]
            }
            require(targets <= ready, f"unavailable targets: {sorted(targets - ready)}")
            if args.hooks:
                for name in targets:
                    require(
                        (args.hooks / name).is_file()
                        and os.access(args.hooks / name, os.X_OK),
                        f"missing trusted hook for {name}",
                    )

            def change(action, worker, digest):
                run = subprocess.run(
                    [str(args.hooks.resolve() / worker), action, digest],
                    check=True,
                    timeout=300,
                    stdout=subprocess.PIPE,
                    text=True,
                )
                if action == "activate":
                    require(
                        run.stdout.strip() in {"activated", "unchanged"},
                        "unknown activation state",
                    )
                    return run.stdout.strip() == "activated"

            roll(
                plan,
                lambda name: probe(client, name, evidence),
                change if args.hooks else None,
            )
        finally:
            client.close()


if __name__ == "__main__":
    main()
