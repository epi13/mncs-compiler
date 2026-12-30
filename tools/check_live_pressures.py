"""Read local Environment reports and replay Commons links through pressure-sync."""
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

PROVIDER = "mncs_env/pressures.py"
ENV = "mncs-environment"
OWNER = re.compile(r"(?<![\w-])mncs-(compiler|language)(?![\w-])", re.I)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def revision(repo, ref="HEAD"):
    return git(repo, "rev-parse", "--verify", ref + "^{commit}").decode().strip()


def records(repo, rev, directory):
    data = git(repo, "archive", rev, "pressures/" + directory)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for member in tar:
            if member.isfile() and member.name.endswith(".json"):
                row = json.load(tar.extractfile(member))
                if row["id"] != Path(member.name).stem:
                    raise ValueError(member.name)
                yield row


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def select(rows):
    selected = {}
    seen = set()
    for row in rows:
        key = row["identity"]
        if row["schema_version"] != "mncs.environment.pressure/1":
            raise ValueError("unknown live pressure schema")
        if not re.fullmatch("prs_[0-9a-f]{16}", key) or key in seen or not row["owner"].strip():
            raise ValueError("invalid live pressure identity or owner")
        seen.add(key)
        if OWNER.search(row["owner"]):
            selected[key] = digest(row)
    if not selected:
        raise ValueError("no live compiler or language reports")
    return selected


def inputs(commons, revision, rows, provider, installed):
    def read(path):
        return json.loads(git(commons, "show", f"{revision}:{path}"))

    live = select(rows)
    original = read("evidence/environment-live-pressure-reconciliation-75.json")
    reviewed = original["reports"]
    ref = original["environmentRevision"]
    if not re.fullmatch("[a-f0-9]{40}", ref):
        raise ValueError("invalid provider revision")
    for key, row in read("evidence/environment-shared-owner-reconciliation-79.json").items():
        if row["source"]["path"] == PROVIDER:
            if key in reviewed or row["source"]["revision"] != ref:
                raise ValueError("conflicting live baseline")
            reviewed[key] = row
    # Compare content at the reviewed revision only for identical provider bytes.
    provider_bytes = (provider / PROVIDER).read_bytes()
    if provider_bytes != git(provider, "show", f"{installed}:{PROVIDER}"):
        raise ValueError("modified installed pressure provider")
    same = provider_bytes == git(provider, "show", f"{ref}:{PROVIDER}")
    sources = [dict(repository=ENV, identity=k, path=PROVIDER,
                    revision=ref if same else installed, sha256=live[k]) for k in sorted(live)]
    visible = read("pressures/views/by-repository.json")["repositories"][ENV]
    heads = []
    evidence = set()
    for obs in records(commons, revision, "observations"):
        if obs["repository"] != ENV or obs.get("sourceRef") != dict(
                repository=ENV, path=PROVIDER, revision=ref):
            continue
        for item in obs["evidence"]:
            if item.get("kind") == "historical-report":
                evidence.add((obs["pressureId"], item["id"], item["ref"]))
    for record in records(commons, revision, "records"):
        for alias in record["legacyIds"]:
            repo, _, key = alias.partition(":")
            if repo != ENV or key not in reviewed:
                continue
            row = reviewed[key]
            prefix = ("evidence/environment-shared-owner-reconciliation-79.json#/"
                      if "pressureId" in row else
                      "evidence/environment-live-pressure-reconciliation-75.json#/reports/")
            accepted = ((record["id"], key, prefix + key) in evidence
                        and record["sourceRef"].get("revision") == ref
                        and record["sourceRef"]["path"] == PROVIDER
                        and record["sourceRef"]["repository"] == ENV
                        and row.get("pressureId", record["id"]) == record["id"])
            source = dict(repository=ENV, identity=key, path=PROVIDER, revision=ref,
                          sha256=row["sourceSha256"])
            heads.append(dict(source=source, pressure=record["id"], accepted=accepted))
    return (dict(schema_version="mncs.pressures/1", sources=sources),
            dict(schema_version="mncs.commons/1", revision=revision, observations=heads, visible=visible),
            dict(installed=installed, reviewed=ref, identical_provider=same,
                 removed_or_reassigned=sorted(reviewed.keys() - live.keys())))


def run(cli, app, inventory, authority):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name, value in [("inventory", inventory), ("commons", authority)]:
            (root / (name + ".json")).write_text(json.dumps(value))
        result = subprocess.run([cli, "run-app", app, "--no-cache", "--grant-structured", "snapshot",
                                 "--step-budget", "20000000", "--", "inventory.json",
                                 "commons.json", "plan.json"], cwd=root, stdout=subprocess.PIPE,
                                timeout=180)
        if result.returncode not in (0, 5):
            raise ValueError(f"native pressure-sync failed ({result.returncode})")
        plan = json.loads((root / "plan.json").read_bytes())
        return verify(plan, inventory, authority, result.returncode)


def verify(plan, inventory, authority, status):
    sources = inventory["sources"]
    decisions = plan["decisions"]
    codes = decisions[:len(sources)]
    if (plan["schema_version"] != "mncs.plan/1" or plan["sources"] != sources
            or plan["commons_revision"] != authority["revision"]
            or len(decisions) != 128 or len(codes) != len(sources)
            or any(type(d) is not int or d not in range(6) for d in codes)
            or decisions[len(sources):] != [6] * (128 - len(sources))
            or plan["current"] != codes.count(0) or status != (5 if any(codes) else 0)):
        raise ValueError("invalid native pressure plan")
    return codes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("environment", type=Path)
    parser.add_argument("commons", type=Path)
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--commons-ref", default="HEAD")
    args = parser.parse_args()
    executable = Path(shutil.which("mncs-env")).resolve()
    provider = executable.parents[1]
    installed = git(provider, "rev-parse", "HEAD").decode().strip()
    rev = revision(args.commons, args.commons_ref)
    rows = json.loads(subprocess.check_output([executable, "pressures"], timeout=60))
    inv, auth, report = inputs(args.commons, rev, rows, provider, installed)
    app = args.environment.resolve() / "native-applications/pressure-sync.json"
    cli = args.cli.resolve()
    codes = run(cli, app, inv, auth)
    report.update(commons=rev, planner_sha256=hashlib.sha256(
        (app.parent.parent / "src/environment/pressure_sync.mncs").read_bytes()).hexdigest(),
        cli_sha256=hashlib.sha256(cli.read_bytes()).hexdigest(),
        mappings={s["identity"]: [o["pressure"] for o in auth["observations"]
                                 if o["source"]["identity"] == s["identity"]] for s in inv["sources"]},
        decisions={s["identity"]: d for s, d in zip(inv["sources"], codes)})
    if args.controls and not any(codes):
        altered = copy.deepcopy(auth)
        keys = [s["identity"] for s in inv["sources"]]
        heads = {o["source"]["identity"]: o for o in altered["observations"]}
        if len(keys) < 5:
            raise ValueError("need five distinct reports for drift controls")
        altered["observations"].remove(heads[keys[0]])
        heads[keys[1]]["source"]["sha256"] = "0" * 64
        heads[keys[2]]["accepted"] = False
        heads[keys[3]]["pressure"] = "not-in-view"
        altered["observations"].append(heads[keys[4]])
        controls = run(cli, app, inv, altered)
        if controls != [1, 2, 3, 4, 5] + [0] * (len(keys) - 5):
            raise ValueError("native drift controls failed")
        report["controls"] = controls
    print(json.dumps(report, indent=2))
    return 5 if any(codes) or report["removed_or_reassigned"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
