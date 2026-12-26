#!/usr/bin/env python3
"""Authoritative whole-ecosystem MNCS source discovery and production inventory.

Reconciles:
1. MNCS Environment workspace discovery (`mncs_env.workspace.discover_workspace`)
2. MNCS-Commons family registry (`MNCS-Commons/repositories.json`)
3. Per-repository `.mncs/project.json` / `.mncs/project-environment.json` manifests
4. Ground-truth Git-tracked `*.mncs` sources (`git ls-files '*.mncs'`)

Classifies every tracked `.mncs` source into explicit ownership categories,
handles duplicate module identities explicitly (designating canonical owner while
recording every duplicate), surfaces missing/unregistered/inaccessible repos and
unresolved classifications, and preserves the historical 120-module cohort
alongside the corrected whole-ecosystem inventory for direct Generation 4 -> 5
comparisons.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INVENTORY_SCHEMA = "mncs.compiler.ecosystem-production-inventory/1"

# Historical 8-repo cohort preserved strictly for direct Generation 4 comparisons.
HISTORICAL_120_REPO_GLOBS: dict[str, list[str]] = {
    "mncs-vm": ["native/mncs/vm/*.mncs"],
    "mncs-cli": ["src/cli/*.mncs"],
    "mncs-environment": ["native/mncs/environment/*.mncs"],
    "mncs-test": ["native/mncs/test/*.mncs"],
    "mncs-debug": ["native/mncs/debug/*.mncs"],
    "mncs-doctor": ["native/**/*.mncs", "src/**/*.mncs"],
    "mncs-language-service": ["mncs/*.mncs"],
    "mncs-stdlib": ["library/core/*.mncs", "library/std/*.mncs"],
}

# Known repository alias mappings between Commons IDs and workspace directory names.
COMMONS_DIR_ALIASES: dict[str, list[str]] = {
    "mncds": ["machine-native-complexity-development-specification", "mncds"],
    "mncs": ["machine-native-complexity-standard", "mncs"],
    "mncs-commons": ["MNCS-Commons", "mncs-commons"],
    "mnel": ["Machine-Native-Experimental-Learning", "mnel"],
    "ravel": ["RAVEL", "mncs-ravel", "ravel"],
}

_MOD_RE = re.compile(r"^\s*module\s+([A-Za-z0-9_.-]+)\s*;", re.MULTILINE)
_VER_RE = re.compile(r"^\s*mncs\s+([0-9]+\.[0-9]+)\s*;", re.MULTILINE)
_USE_RE = re.compile(r"^\s*use\s+([A-Za-z0-9_.-]+)(?:\s+as\s+[A-Za-z0-9_]+)?\s*;", re.MULTILINE)
_FN_RE = re.compile(r"^\s*(?:pub(?:lic)?\s+)?fn\s+([A-Za-z0-9_]+)\s*(?:<[^>]*>)?\s*\(", re.MULTILINE)
_TEST_RE = re.compile(r"^\s*test\s+[A-Za-z0-9_]+\s*\(", re.MULTILINE)
_APP_RE = re.compile(r"\bApplicationContext\b|\bApplicationExit\b|\bcapability\s+[A-Za-z0-9_]+", re.MULTILINE)

PRODUCTION_CATEGORIES = frozenset({
    "executable_production_module",
    "production_library",
    "native_application_or_provider",
})

ALL_CATEGORIES = (
    "executable_production_module",
    "production_library",
    "native_application_or_provider",
    "compiler_implementation",
    "test_suite",
    "fixture_or_negative_control",
    "example_or_demo",
    "experimental_or_pressure_repro",
    "generated_or_historical",
    "unresolved",
)

# Priority order for choosing canonical owner when the same module identity appears
# in multiple repositories (e.g., mncs-stdlib vs mirrored mncs-language/library or vendor).
_OWNER_PRIORITY: dict[str, int] = {
    "mncs-stdlib": 100,
    "MNCS-Commons": 95,
    "mncs-compiler": 90,
    "mncs-vm": 85,
    "mncs-cli": 85,
    "mncs-environment": 85,
    "mncs-test": 85,
    "mncs-debug": 85,
    "mncs-doctor": 85,
    "mncs-forge": 85,
    "mncs-automation": 85,
    "mncs-language-service": 85,
    "mncs-language": 10,  # Mirrors mncs-stdlib/library for Stage-0 bootstrap
}


def _git_output(repo_dir: Path, args: list[str]) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_dir), *args],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        return res.returncode == 0, res.stdout
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def _load_commons_registry(ws: Path) -> tuple[list[dict[str, Any]], str | None]:
    reg_path = ws / "MNCS-Commons" / "repositories.json"
    if not reg_path.is_file():
        return [], f"missing:{reg_path}"
    try:
        doc = json.loads(reg_path.read_text(encoding="utf-8"))
        repos = doc.get("repositories") if isinstance(doc, dict) else None
        if not isinstance(repos, list):
            return [], f"invalid_schema:{reg_path}"
        return [r for r in repos if isinstance(r, dict)], None
    except (OSError, ValueError) as exc:
        return [], f"unreadable:{reg_path}:{exc}"


def _discover_environment_repositories(ws: Path) -> tuple[dict[str, dict[str, Any]], str | None]:
    env_repo = ws / "mncs-environment"
    if not env_repo.is_dir():
        return {}, "mncs-environment checkout not present"
    added = False
    if str(env_repo) not in sys.path:
        sys.path.insert(0, str(env_repo))
        added = True
    try:
        from mncs_env import workspace as env_ws  # type: ignore[import-not-found]
        snap = env_ws.discover_workspace(ws)
        by_name: dict[str, dict[str, Any]] = {}
        for item in snap.get("repositories") or []:
            if not isinstance(item, dict):
                continue
            if item.get("worktree_of"):
                continue  # Exclude linked worktrees from primary repository inventory
            name = str(item.get("name") or "")
            if name:
                by_name[name] = item
        return by_name, None
    except Exception as exc:  # noqa: BLE001
        return {}, f"env_discover_failed:{exc}"
    finally:
        if added and str(env_repo) in sys.path:
            sys.path.remove(str(env_repo))


def _read_repo_manifest_info(repo_dir: Path) -> dict[str, Any]:
    info: dict[str, Any] = {
        "has_project_json": False,
        "has_project_env_json": False,
        "has_env_json": False,
        "declared_project_id": None,
        "declared_repository": None,
        "declared_obligations_file": False,
    }
    for rel, flag in (
        (".mncs/project.json", "has_project_json"),
        (".mncs/project-environment.json", "has_project_env_json"),
        (".mncs/environment.json", "has_env_json"),
    ):
        p = repo_dir / rel
        if p.is_file():
            info[flag] = True
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    if not info["declared_project_id"]:
                        info["declared_project_id"] = d.get("project_id") or d.get("id") or d.get("name")
                    if not info["declared_repository"]:
                        info["declared_repository"] = d.get("repository")
            except (OSError, ValueError):
                pass
    if (repo_dir / ".mncs" / "verification-obligations.json").is_file():
        info["declared_obligations_file"] = True
    return info


def _is_mncs_ecosystem_dir(name: str, repo_dir: Path, commons_dir_names: set[str]) -> bool:
    if name.startswith("."):
        return False
    if name in commons_dir_names:
        return True
    low = name.lower()
    if low.startswith("mncs-") or low.startswith("machine-native-"):
        return True
    if (repo_dir / ".mncs" / "project-environment.json").is_file() or (repo_dir / ".mncs" / "project.json").is_file():
        return True
    return False


def classify_mncs_source(repo: str, rel_path: str, content: str, declared_module: str | None) -> tuple[str, str]:
    """Deterministically classify a tracked `.mncs` source file into an ownership category.

    Returns (category, reason).
    """
    norm = rel_path.replace("\\", "/")
    parts = [p.lower() for p in Path(norm).parts]
    fname = parts[-1] if parts else ""
    dir_parts = set(parts[:-1])

    # 1. Explicit mirrors / vendor / generated / historical
    if "vendor" in dir_parts or "generated" in dir_parts or "archive" in dir_parts:
        return "generated_or_historical", "vendored_or_generated_path"
    if repo == "mncs-language" and parts and parts[0] == "library":
        return "generated_or_historical", "stage0_stdlib_bootstrap_mirror"
    if repo == "mncs-language" and parts and parts[0] == "crates":
        return "fixture_or_negative_control", "stage0_crate_embedded_fixture"

    # 2. Experimental / pressure reproducers
    if dir_parts & {"pressure", "pressures", "pressure-reproducers", "repro", "repros", "development-pressure", "development-evidence"}:
        return "experimental_or_pressure_repro", "pressure_or_reproducer_directory"
    if repo == "machine-native-complexity-development-specification" and "implementations" in dir_parts:
        return "experimental_or_pressure_repro", "spec_reference_implementation"

    # 3. Fixtures / negative controls / corpus / synthetic test variants
    if (
        dir_parts & {"fixtures", "negative", "corpus", "interoperability", "variants"}
        or fname.startswith("synthetic-")
        or fname.startswith("synthetic_")
    ):
        return "fixture_or_negative_control", "fixture_or_negative_directory"

    # 4. Examples / benchmarks / syntax-highlighting integrations
    if dir_parts & {"examples", "benches", "integration"}:
        return "example_or_demo", "example_or_bench_directory"

    # 5. Test suites (path-based or `test fn` declarations)
    if (
        (parts and parts[0] in ("tests", "test"))
        or "tests" in dir_parts
        or fname.endswith("_suite.mncs")
        or fname.endswith("_test.mncs")
        or bool(_TEST_RE.search(content))
    ):
        return "test_suite", "test_directory_or_test_declaration"

    # 6. Compiler implementation
    if repo == "mncs-compiler" and len(parts) >= 2 and parts[0] == "src" and parts[1] == "compiler":
        return "compiler_implementation", "self_hosted_compiler_source"

    # 7. Unresolved if no valid `module <name>;` declaration
    if not declared_module:
        return "unresolved", "missing_module_declaration"

    # 8. Production libraries (stdlib & Commons shared contracts)
    if repo == "mncs-stdlib" and parts and parts[0] == "library":
        return "production_library", "stdlib_library_module"
    if repo == "MNCS-Commons" and parts and parts[0] == "src":
        return "production_library", "commons_shared_contract_module"

    # 9. Native applications & providers vs executable production modules
    if _APP_RE.search(content):
        return "native_application_or_provider", "application_or_capability_provider_module"

    return "executable_production_module", "production_module_with_declarations"


def discover_ecosystem_inventory(ws: Path) -> dict[str, Any]:
    """Build a complete, reproducible, evidence-backed whole-ecosystem MNCS inventory."""
    commons_entries, commons_err = _load_commons_registry(ws)
    env_repos, env_err = _discover_environment_repositories(ws)
    discovery_errors: list[dict[str, Any]] = []
    if commons_err:
        discovery_errors.append({"source": "MNCS-Commons/repositories.json", "error": commons_err})
    if env_err:
        discovery_errors.append({"source": "mncs_env.workspace", "error": env_err})

    # Map Commons registry entries to on-disk directories
    commons_by_dir: dict[str, dict[str, Any]] = {}
    missing_registered_repos: list[dict[str, Any]] = []
    for entry in commons_entries:
        cid = str(entry.get("id") or "")
        repo_slug = str(entry.get("repository") or "")
        slug_tail = repo_slug.split("/")[-1] if "/" in repo_slug else cid
        candidates = list(COMMONS_DIR_ALIASES.get(cid, [])) + [slug_tail, cid]
        for alias in entry.get("aliases") or []:
            candidates.append(str(alias))
        matched_dir = None
        for cand in candidates:
            p = ws / cand
            if p.is_dir() and (p / ".git").exists():
                matched_dir = cand
                break
        if matched_dir:
            commons_by_dir[matched_dir] = entry
        else:
            missing_registered_repos.append({
                "commons_id": cid,
                "repository": repo_slug,
                "role": entry.get("role"),
                "candidates_checked": list(dict.fromkeys(candidates)),
            })

    # Reconcile all MNCS ecosystem repositories on disk
    all_candidate_dirs: set[str] = set(commons_by_dir.keys())
    for d in sorted(ws.iterdir()):
        if not d.is_dir() or not (d / ".git").exists():
            continue
        if _is_mncs_ecosystem_dir(d.name, d, set(commons_by_dir.keys())):
            all_candidate_dirs.add(d.name)

    repositories_report: dict[str, dict[str, Any]] = {}
    unregistered_in_commons: list[str] = []
    missing_from_env_discovery: list[str] = []
    all_sources: list[dict[str, Any]] = []
    category_counts: dict[str, int] = {c: 0 for c in ALL_CATEGORIES}
    module_occurrences: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for repo_name in sorted(all_candidate_dirs):
        rdir = ws / repo_name
        ok_head, head_out = _git_output(rdir, ["rev-parse", "HEAD"])
        head_rev = head_out.strip() if ok_head else None
        ok_ls, ls_out = _git_output(rdir, ["ls-files", "*.mncs"])
        if not ok_ls:
            discovery_errors.append({"source": repo_name, "error": f"git_ls_files_failed:{ls_out.strip()}"})
            tracked_files: list[str] = []
        else:
            tracked_files = sorted(x.strip() for x in ls_out.splitlines() if x.strip())

        in_commons = repo_name in commons_by_dir
        in_env = repo_name in env_repos
        if not in_commons:
            unregistered_in_commons.append(repo_name)
        if not in_env:
            missing_from_env_discovery.append(repo_name)

        manifest_info = _read_repo_manifest_info(rdir)
        repo_cat_counts: dict[str, int] = defaultdict(int)
        repo_prod_modules: list[str] = []

        for rel in tracked_files:
            fpath = rdir / rel
            if not fpath.is_file():
                discovery_errors.append({"source": f"{repo_name}/{rel}", "error": "tracked_file_missing_on_disk"})
                continue
            raw = fpath.read_bytes()
            txt = raw.decode("utf-8", errors="replace")
            m_mod = _MOD_RE.search(txt)
            m_ver = _VER_RE.search(txt)
            declared_mod = m_mod.group(1).strip() if m_mod else None
            profile_ver = m_ver.group(1).strip() if m_ver else None
            uses = sorted(set(_USE_RE.findall(txt)))
            fns = _FN_RE.findall(txt)
            cat, reason = classify_mncs_source(repo_name, rel, txt, declared_mod)
            # A packaged copy is a mirror only while its tracked owner exists
            # and the bytes agree. Drift must stay visible to reconciliation.
            if repo_name == "mncs-rights-provenance" and rel.startswith("src/mncs_rights_provenance/resources/"):
                owner = "language/" + fpath.name
                if owner in tracked_files and (rdir / owner).is_file() and (rdir / owner).read_bytes() == raw:
                    cat, reason = "generated_or_historical", "identical_packaged_language_resource"
            category_counts[cat] += 1
            repo_cat_counts[cat] += 1
            rec = {
                "repository": repo_name,
                "path": rel,
                "module": declared_mod,
                "profile": profile_ver,
                "category": cat,
                "classification_reason": reason,
                "is_production": cat in PRODUCTION_CATEGORIES,
                "bytes": len(raw),
                "pages_1024": max(1, (len(raw) + 1023) // 1024),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "imports": uses,
                "function_count": len(fns),
                "has_test_declarations": bool(_TEST_RE.search(txt)),
            }
            all_sources.append(rec)
            if declared_mod:
                module_occurrences[declared_mod].append(rec)
            if cat in PRODUCTION_CATEGORIES and declared_mod:
                repo_prod_modules.append(declared_mod)

        repositories_report[repo_name] = {
            "head": head_rev,
            "registered_in_commons": in_commons,
            "commons_id": (commons_by_dir.get(repo_name) or {}).get("id"),
            "commons_role": (commons_by_dir.get(repo_name) or {}).get("role"),
            "discovered_by_environment": in_env,
            "manifest": manifest_info,
            "total_tracked_mncs_files": len(tracked_files),
            "production_module_count": len(set(repo_prod_modules)),
            "counts_by_category": dict(sorted(repo_cat_counts.items())),
        }

    # Explicit duplicate module identity resolution
    duplicate_module_identities: list[dict[str, Any]] = []
    canonical_production_modules: dict[str, dict[str, Any]] = {}
    production_occurrences: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for mod_name, occs in sorted(module_occurrences.items()):
        if len(occs) > 1:
            ranked = sorted(
                occs,
                key=lambda o: (
                    1 if o["is_production"] else 0,
                    _OWNER_PRIORITY.get(o["repository"], 50),
                    -len(o["path"]),
                ),
                reverse=True,
            )
            duplicate_module_identities.append({
                "module": mod_name,
                "occurrence_count": len(occs),
                "canonical_owner": {"repository": ranked[0]["repository"], "path": ranked[0]["path"], "category": ranked[0]["category"]},
                "occurrences": [
                    {
                        "repository": o["repository"],
                        "path": o["path"],
                        "category": o["category"],
                        "sha256": o["sha256"],
                        "identical_to_canonical": o["sha256"] == ranked[0]["sha256"],
                    }
                    for o in ranked
                ],
            })
        prod_occs = [o for o in occs if o["is_production"]]
        if prod_occs:
            production_occurrences[mod_name] = prod_occs
            best = sorted(
                prod_occs,
                key=lambda o: (_OWNER_PRIORITY.get(o["repository"], 50), -len(o["path"])),
                reverse=True,
            )[0]
            canonical_production_modules[mod_name] = best

    prod_by_repo: dict[str, list[str]] = defaultdict(list)
    for mod_name, rec in sorted(canonical_production_modules.items()):
        prod_by_repo[rec["repository"]].append(mod_name)

    # The comparison denominator belongs to the recorded cohort. Live globs
    # grow as repositories add modules, which silently changes past coverage.
    snapshot = Path(__file__).resolve().parents[1] / "evidence/ecosystem-production-inventory-20261220.json"
    history = json.loads(snapshot.read_text(encoding="utf-8"))["historical_120_cohort"]
    hist_modules_by_repo = history["modules_by_repository"]
    hist_total = sum(map(len, hist_modules_by_repo.values()))
    if hist_total != history["total_modules"] or hist_total != 120:
        raise ValueError("invalid historical production cohort")
    historical_names = {name for names in hist_modules_by_repo.values() for name in names}

    # Compute canonical inventory digest
    inv_hash_payload = [
        (s["repository"], s["path"], s["module"], s["category"], s["sha256"])
        for s in sorted(all_sources, key=lambda x: (x["repository"], x["path"]))
    ]
    inventory_sha256 = hashlib.sha256(
        json.dumps(inv_hash_payload, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return {
        "schema_version": INVENTORY_SCHEMA,
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workspace_root": str(ws.resolve()),
        "inventory_sha256": inventory_sha256,
        "authorities_reconciled": [
            "mncs_env.workspace.discover_workspace",
            "MNCS-Commons/repositories.json",
            "per_repo_.mncs_manifests",
            "git_ls_files_mncs",
        ],
        "summary": {
            "total_ecosystem_repositories_scanned": len(repositories_report),
            "repositories_with_tracked_mncs": sum(1 for r in repositories_report.values() if r["total_tracked_mncs_files"] > 0),
            "repositories_with_production_modules": len(prod_by_repo),
            "total_tracked_mncs_files": len(all_sources),
            "distinct_production_modules": len(canonical_production_modules),
            "production_files_including_duplicates": sum(len(v) for v in production_occurrences.values()),
            "historical_120_cohort_modules": hist_total,
            "newly_discovered_production_modules_beyond_120": len(set(canonical_production_modules) - historical_names),
            "counts_by_category": category_counts,
            "duplicate_module_identities_count": len(duplicate_module_identities),
            "unresolved_files_count": category_counts["unresolved"],
            "missing_commons_registered_repositories_count": len(missing_registered_repos),
            "unregistered_in_commons_count": len(unregistered_in_commons),
            "missing_from_env_discovery_count": len(missing_from_env_discovery),
            "discovery_errors_count": len(discovery_errors),
        },
        "historical_120_cohort": {
            "total_modules": hist_total,
            "per_repository_counts": {k: len(v) for k, v in sorted(hist_modules_by_repo.items())},
            "modules_by_repository": hist_modules_by_repo,
        },
        "corrected_production_inventory": {
            "distinct_production_modules": len(canonical_production_modules),
            "per_repository_counts": {k: len(v) for k, v in sorted(prod_by_repo.items())},
            "modules_by_repository": dict(sorted(prod_by_repo.items())),
        },
        "reconciliation_findings": {
            "missing_commons_registered_repositories": missing_registered_repos,
            "workspace_repos_unregistered_in_commons": sorted(unregistered_in_commons),
            "workspace_repos_missing_from_env_discovery": sorted(missing_from_env_discovery),
            "discovery_errors": discovery_errors,
            "unresolved_files": [
                {"repository": s["repository"], "path": s["path"], "reason": s["classification_reason"]}
                for s in all_sources
                if s["category"] == "unresolved"
            ],
        },
        "duplicate_module_identities": duplicate_module_identities,
        "repositories": repositories_report,
        "production_module_records": {
            k: {
                "repository": v["repository"],
                "path": v["path"],
                "profile": v["profile"],
                "category": v["category"],
                "bytes": v["bytes"],
                "pages_1024": v["pages_1024"],
                "sha256": v["sha256"],
                "imports": v["imports"],
                "function_count": v["function_count"],
            }
            for k, v in sorted(canonical_production_modules.items())
        },
    }


def build_authoritative_module_index(ws: Path) -> dict[str, Path]:
    """Build a canonical module-name -> Path index across ALL production modules in the ecosystem.

    Resolves duplicates deterministically using the same canonical ownership rules
    as `discover_ecosystem_inventory` (e.g. `mncs-stdlib` wins over `mncs-language/library`
    mirrors, and `MNCS-Commons/src/mncs_commons`, `mncs-doctor/mncs`, `mncs-automation/native`,
    `mncs-forge/src/mncs_forge/resources/native`, `mncs-stdlib/library/{family,jit}`, and nested
    `mncs-test/native/mncs` are all discovered automatically).
    """
    inv = discover_ecosystem_inventory(ws)
    out: dict[str, Path] = {}
    for mod_name, rec in inv["production_module_records"].items():
        p = ws / rec["repository"] / rec["path"]
        if p.is_file():
            out[mod_name] = p
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parent.parent.parent)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    ws = args.workspace.resolve()
    # Handle running from a linked worktree under <ws>/.worktrees/<campaign>/mncs-compiler
    if ws.parent.name == ".worktrees":
        ws = ws.parent.parent
    elif ws.name == ".worktrees":
        ws = ws.parent
    inv = discover_ecosystem_inventory(ws)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(inv, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(inv["summary"], indent=2))
    print("\n=== CORRECTED PRODUCTION MODULES BY REPOSITORY ===")
    for r, n in sorted(inv["corrected_production_inventory"]["per_repository_counts"].items()):
        print(f"  {r:42s} {n:3d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
