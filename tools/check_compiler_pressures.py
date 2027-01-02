"""Compare committed compiler reports with Commons using Environment's native planner."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re

from check_live_pressures import git, records, revision, run

REPO = "mncs-compiler"
# These links are independent of the numbered compiler report aliases.
LINKS = (
    ("P-016", "bootstrap/gen10/check_generic_index.py", "MNCS-LANG-6CE2CD2EB82B"),
    ("P-018", "bootstrap/gen10/check_view_inference.py", "MNCS-LANG-C20E8604EB31"),
    ("WEB-P-002", "bootstrap/gen10/check_family_views.py", "MNCS-LANG-E0ECD53CAE1F"),
    ("P1-012", "bootstrap/gen10/check_family_views.py", "MNCS-LANG-8D86843C5F1C"),
    ("P1-013", "bootstrap/gen10/check_family_views.py", "MNCS-LANG-5B2AD8F659B6"),
    ("P2-002", "bootstrap/gen10/check_family_views.py", "MNCS-LANG-3214070482A7"),
    ("P2-003", "bootstrap/gen10/check_family_views.py", "MNCS-LANG-ECDA8EDB6183"),
    ("CP-0024", "pressure/0024-single-session-jit-finalize-overflow.md", "MNCS-LANG-C21FD7E5DE8A"),
    ("LF-3", "bootstrap/gen10/check_rights_constants.py", "MNCS-LANG-CB28F5A4290B"),
    ("SVC-P-007", "bootstrap/gen10/finite_default.mncs", "MNCS-LANG-7EE649AA6711"),
    ("engine.neighborhood-query-grid", "bootstrap/gen10/library/spatial/grid.mncs", "MNCS-LANG-3B4301B2EFAF"),
    ("finite-match-default", "bootstrap/gen10/finite-default.patch", "MNCS-LANG-7EE649AA6711"),
    ("math.float-transcendentals", "tools/verification/math/verify.mncs", "MNCS-LANG-35EF41F1B6E5"),
    ("module-level-const-declarations", "bootstrap/gen10/apply-unix.sh", "MNCS-LANG-CB28F5A4290B"),
    ("module-level-const-declarations", "bootstrap/gen10/module-constants.patch", "MNCS-LANG-CB28F5A4290B"),
    ("P-010", "bootstrap/gen10/check_float_vectors.py", "MNCS-LANG-5A9472D38CCB"),
    ("P-017", "bootstrap/gen10/check_binary64_math.py", "MNCS-LANG-BA0CEB347965"),
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def head(rows):
    if not rows:
        return None
    dated = [(datetime.fromisoformat(r["observedAt"].replace("Z", "+00:00")), r) for r in rows]
    latest = max(t for t, _ in dated)
    winners = [r for t, r in dated if t == latest]
    if len(winners) != 1:
        raise ValueError("ambiguous observation heads: " + str([r["id"] for r in winners]))
    return winners[0]


def batches(rows):
    # One source can legitimately supply evidence for multiple pressure IDs.
    # Never present those as competing observations of the same planner key.
    groups = []
    for row in rows:
        key = row["source"]["identity"], row["source"]["path"]
        for group in groups:
            if key not in group and len(group) < 128:
                break
        else:
            group = {}
            groups.append(group)
        group[key] = row
    return [list(group.values()) for group in groups]


def collect(compiler, commit, commons, rev):
    registry = {r["id"]: r for r in records(commons, rev, "records")}
    aliases = defaultdict(list)
    for pid, record in registry.items():
        for alias in record["legacyIds"]:
            aliases[alias].append(pid)
    links = set(LINKS)
    numbered = {}
    files = git(compiler, "ls-tree", "-r", "--name-only", commit, "pressure").decode().splitlines()
    for path in files:
        match = re.fullmatch(r"pressure/(\d{4})-.+\.md", path)
        if not match or match[1] == "0000":
            continue
        identity = "CP-" + match[1]
        ids = aliases[REPO + ":" + identity]
        if not ids:
            raise ValueError("missing Commons alias " + identity)
        if len(ids) > 1:
            raise ValueError("ambiguous alias " + identity)
        if identity in numbered:
            raise ValueError("duplicate compiler report " + identity)
        numbered[identity] = (identity, path, ids[0])
        links.add(numbered[identity])
    histories = defaultdict(list)
    skipped = 0
    for obs in records(commons, rev, "observations"):
        if obs["repository"] != REPO:
            continue
        src = obs.get("sourceRef") or {}
        if src.get("repository") != REPO or not all(src.get(k) for k in ("identity", "revision", "path", "sha256")):
            skipped += 1
            continue
        if not re.fullmatch("[0-9a-f]{40}", src["revision"]):
            raise ValueError(obs["id"])
        data = git(compiler, "cat-file", "blob", src["revision"] + ":" + src["path"])
        if digest(data) != src["sha256"]:
            raise ValueError("historical digest mismatch " + obs["id"])
        key = src["identity"], src["path"], obs["pressureId"]
        histories[key].append(obs)
        links.add(key)
    # The Environment coverage job uses explicit heads. A newer observation
    # alone cannot repair an outdated pointer or replace a numbered alias.
    heads = json.loads(git(commons, "show", rev + ":evidence/compiler-pressure-heads.json"))
    if heads.keys() != numbered.keys():
        raise ValueError("compiler report and Commons head inventories differ")
    for identity, key in numbered.items():
        latest = head(histories[key])
        if (not latest or heads[identity] != latest["id"]
                or latest.get("metadata", {}).get("compilerPressureId") != identity
                or latest["metadata"].get("sourceSha256") != latest["sourceRef"]["sha256"]):
            raise ValueError("invalid Commons compiler head " + identity)
    result = []
    for identity, path, pid in sorted(links):
        obs = head(histories[identity, path, pid])
        prior = obs["sourceRef"] if obs else None
        sha = digest(git(compiler, "cat-file", "blob", commit + ":" + path))
        # Preserve a verified source revision only while its bytes still match.
        if prior and sha == prior["sha256"]:
            ref = prior["revision"]
        else:
            ref = git(compiler, "log", "-1", "--format=%H", commit, "--", path).decode().strip()
            if not ref or digest(git(compiler, "cat-file", "blob", ref + ":" + path)) != sha:
                raise ValueError("cannot bind source " + path)
        source = dict(repository=REPO, path=path, identity=identity, revision=ref, sha256=sha)
        result.append(dict(source=source, pressure=pid, observation=obs["id"] if obs else None,
                           prior=prior, admitted=bool(obs and pid in registry)))
    return result, sum(map(len, histories.values())), skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", type=Path)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("environment", type=Path)
    parser.add_argument("commons", type=Path)
    parser.add_argument("--compiler-ref", default="HEAD")
    parser.add_argument("--commons-ref", default="HEAD")
    args = parser.parse_args()
    compiler = revision(args.compiler, args.compiler_ref)
    rev = revision(args.commons, args.commons_ref)
    rows, verified, skipped = collect(args.compiler, compiler, args.commons, rev)
    visible = json.loads(git(args.commons, "show", rev + ":pressures/views/by-repository.json"))["repositories"][REPO]
    environment = args.environment.resolve()
    env_rev = revision(environment)
    stdlib = environment.parent / "mncs-stdlib"
    std_rev = revision(stdlib)
    if git(stdlib, "status", "--porcelain", "--", "library"):
        raise ValueError("use an unmodified Stdlib library")
    app = environment / "native-applications/pressure-sync.json"
    planner = app.parent.parent / "src/environment/pressure_sync.mncs"
    for path in (app, planner):
        if path.read_bytes() != git(environment, "show", env_rev + ":" + str(path.relative_to(environment))):
            raise ValueError("uncommitted planner input " + str(path))
    for group in batches(rows):
        inventory = dict(schema_version="mncs.pressures/1", sources=[r["source"] for r in group])
        authorities = [dict(source=r["prior"], pressure=r["pressure"], accepted=r["admitted"])
                       for r in group if r["prior"]]
        snapshot = dict(schema_version="mncs.commons/1", revision=rev, observations=authorities,
                        visible=visible)
        for row, decision in zip(group, run(args.cli.resolve(), app, inventory, snapshot), strict=True):
            row["decision"] = decision
    counts = Counter(r["decision"] for r in rows)
    report = dict(compiler=compiler, commons=rev, environment=env_rev, stdlib=std_rev,
                  planner_sha256=digest(planner.read_bytes()), cli_sha256=digest(args.cli.read_bytes()),
                  verified_history=verified, outside_source_schema=skipped,
                  counts=dict(sorted(counts.items())), links=rows)
    print(json.dumps(report, indent=2))
    return 5 if counts[0] != len(rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
