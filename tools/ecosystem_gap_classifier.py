#!/usr/bin/env python3
"""Machine-readable production ecosystem gap classifier and expansion candidate explorer.

Classifies every tracked production MNCS module across the workspace against
verified compiler qualification evidence, explicitly distinguishing:
- qualified modules
- unattempted pure concrete modules ready for qualification
- unsupported language semantics (f64, simd_vec, structured_digest)
- effectful / capability-bound modules
- generic-only / types-only modules
- missing dependency closures
- historical 120-cohort reconciliation (66/120 vs 65/120 explanation)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import family_production_expansion as fpe  # noqa: E402
import native_test_comparison_bridge as nt_bridge  # noqa: E402


FN_SIG_RE = re.compile(
    r"^\s*fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(<[^>]*>)?\s*\(([^)]*)\)\s*->\s*\(([^)]*)\)\s*(effects\s+[^{]+)?\{",
    re.M,
)


def _classify_unverified_source(
    mod_name: str,
    src_text: str,
    mod_index: dict[str, Path],
) -> tuple[str, dict[str, Any]]:
    # Check transitive dependency closure first
    try:
        deps, _, missing = nt_bridge.resolve_transitive_closure(src_text, module_index=mod_index)
    except Exception as exc:
        return "missing_dependency_closure", {"error": str(exc)}
    if missing:
        return "missing_dependency_closure", {"missing_imports": sorted(missing)}

    full_text = src_text + "\n" + "\n".join(deps.values())

    if re.search(r"\bvec\s*<|\bmask\s*<", full_text):
        return "unsupported_language_semantics_simd_vec", {"feature": "simd_vec_type"}
    if re.search(r"\bstructured_digest\b", full_text):
        return "unsupported_language_semantics_structured_digest", {"feature": "structured_digest"}
    if re.search(r"\bf64\b|\bf32\b", full_text):
        return "unsupported_language_semantics_f64", {"feature": "f64_floating_point"}

    fns = []
    has_effectful_fn = False
    has_generic_fn = False
    for m in FN_SIG_RE.finditer(src_text):
        fname, generics, params, ret, eff = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5)
        if eff:
            has_effectful_fn = True
            continue
        if generics:
            has_generic_fn = True
            continue
        fns.append({
            "name": fname,
            "params": " ".join(params.split()),
            "return": " ".join(ret.split()),
        })

    if fns:
        return "unattempted_pure_concrete_ready", {
            "dep_count": len(deps),
            "concrete_pure_fn_count": len(fns),
            "sample_fns": fns[:6],
        }
    if has_effectful_fn:
        return "effectful_or_capability_bound", {"dep_count": len(deps)}
    if has_generic_fn:
        return "generic_only_or_types_only", {"dep_count": len(deps), "has_generic_fn": True}
    return "generic_only_or_types_only", {"dep_count": len(deps), "has_generic_fn": False}


def classify_ecosystem_gaps(
    *,
    inventory_path: Path,
    qual_path: Path,
    output_path: Path | None = None,
) -> dict[str, Any]:
    inv = json.loads(inventory_path.read_text(encoding="utf-8"))
    qual = json.loads(qual_path.read_text(encoding="utf-8"))
    ws = ROOT.parent.parent.parent if ".worktrees" in ROOT.parts else ROOT.parent
    if not (ws / "mncs-stdlib").exists():
        ws = Path("/home/epi13/Documents/Projects")
    mod_index = nt_bridge.build_workspace_module_index(ws)

    verified_mods: set[str] = set()
    for mods in qual.get("behaviorally_verified_modules_by_repository", {}).values():
        verified_mods.update(mods)

    # Reconcile Gen 4 corrected (66/120) vs Gen 5 (65/120) historical cohort accounting
    hist_120: set[str] = set()
    for mods in inv.get("historical_120_cohort", {}).get("modules_by_repository", {}).values():
        hist_120.update(mods)
    gen4_qual_p = ROOT / "evidence/phase3-gen4-production-qualification-20261216.json"
    gen4_sup_p = ROOT / "evidence/phase3-gen4-production-qualification-superseding-20261216.json"
    gen4_hist_reconciliation: dict[str, Any] = {
        "strict_120_cohort_size": len(hist_120),
        "gen5_in_strict_120": len(verified_mods & hist_120),
    }
    if gen4_qual_p.exists():
        g4 = json.loads(gen4_qual_p.read_text(encoding="utf-8")).get("production_expansion_campaign", {})
        g4_mods: set[str] = set()
        for mods in g4.get("behaviorally_verified_modules_by_repository", {}).values():
            g4_mods.update(mods)
        g4_sup_reported = None
        if gen4_sup_p.exists():
            g4_sup_reported = (
                json.loads(gen4_sup_p.read_text(encoding="utf-8"))
                .get("dual_denominator_coverage", {})
                .get("historical_120_cohort", {})
                .get("verified_modules")
            )
        gen4_hist_reconciliation.update({
            "gen4_original_verified_total": len(g4_mods),
            "gen4_original_in_strict_120": len(g4_mods & hist_120),
            "gen4_original_outside_strict_120": sorted(g4_mods - hist_120),
            "gen4_superseding_reported_historical": g4_sup_reported,
            "gen5_verified_total": len(verified_mods),
            "in_gen4_not_gen5": sorted(g4_mods - verified_mods),
            "in_gen4_strict_120_not_gen5": sorted((g4_mods & hist_120) - (verified_mods & hist_120)),
            "explanation": (
                "Gen 4 original verified 63 modules (62 inside strict 120-module cohort + 1 outside: "
                "mncs.family.rfc_status.v1). Gen 4 superseding added 3 mncs-test modules and summed 63+3=66; "
                "Gen 5 computed the exact strict intersection |verified ∩ strict_120| = 62+3 = 65. Zero regressions."
            ),
            "verdict": (
                "ACCOUNTING_CORRECTION_ZERO_REGRESSION"
                if not (g4_mods - verified_mods)
                else "REGRESSION_OR_SELECTION_DIFF"
            ),
        })

    by_category: Counter[str] = Counter()
    by_repo_cat: dict[str, Counter[str]] = defaultdict(Counter)
    entries: list[dict[str, Any]] = []

    prod_map = inv.get("production_module_records", {})
    for mod_name, rec in sorted(prod_map.items(), key=lambda kv: (kv[1]["repository"], kv[0])):
        repo = rec["repository"]
        rel_path = rec["path"]
        abs_p = ws / repo / rel_path
        if mod_name in verified_mods:
            cat = "qualified"
            detail: dict[str, Any] = {"qualified_in": (qual.get("compiler_under_test") or {}).get("generation")}
        elif not abs_p.exists():
            cat = "missing_source_file"
            detail = {"path": str(abs_p)}
        else:
            cat, detail = _classify_unverified_source(mod_name, abs_p.read_text(encoding="utf-8", errors="replace"), mod_index)
        by_category[cat] += 1
        by_repo_cat[repo][cat] += 1
        entries.append({
            "repository": repo,
            "module_name": mod_name,
            "relative_path": rel_path,
            "inventory_category": rec["category"],
            "gap_classification": cat,
            "detail": detail,
        })

    unrepresented_repos_ready = sorted([
        {
            "repository": repo,
            "ready_modules": cnt["unattempted_pure_concrete_ready"],
            "qualified_modules": cnt["qualified"],
            "total_production_modules": sum(cnt.values()),
            "breakdown": dict(sorted(cnt.items())),
        }
        for repo, cnt in by_repo_cat.items()
        if cnt["qualified"] == 0 and cnt["unattempted_pure_concrete_ready"] > 0
    ], key=lambda x: (-x["ready_modules"], x["repository"]))

    report = {
        "schema_version": "mncs-compiler.ecosystem-gap-classification/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inventory_source": str(inventory_path.relative_to(ROOT)),
        "qualification_baseline": str(qual_path.relative_to(ROOT)),
        "total_distinct_production_modules": len(entries),
        "counts_by_gap_classification": dict(sorted(by_category.items())),
        "historical_120_cohort_reconciliation": gen4_hist_reconciliation,
        "unrepresented_repositories_with_ready_modules": unrepresented_repos_ready,
        "repositories_summary": {
            repo: dict(sorted(cnt.items())) for repo, cnt in sorted(by_repo_cat.items())
        },
        "modules": entries,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inventory", type=Path, default=ROOT / "evidence/ecosystem-production-inventory-20261220.json")
    ap.add_argument("--qual", type=Path, default=ROOT / "evidence/phase3-gen5-production-qualification-20261219.json")
    ap.add_argument("--output", type=Path, default=ROOT / "evidence/ecosystem-gap-classification-20261220.json")
    args = ap.parse_args(argv)
    rep = classify_ecosystem_gaps(inventory_path=args.inventory, qual_path=args.qual, output_path=args.output)
    print(json.dumps({
        "total_distinct_production_modules": rep["total_distinct_production_modules"],
        "counts_by_gap_classification": rep["counts_by_gap_classification"],
        "historical_120_cohort_reconciliation": rep["historical_120_cohort_reconciliation"],
        "unrepresented_repos_ready_count": len(rep["unrepresented_repositories_with_ready_modules"]),
    }, indent=2))
    print("\n=== TOP UNREPRESENTED REPOS WITH PURE CONCRETE MODULES ===")
    for r in rep["unrepresented_repositories_with_ready_modules"]:
        print(f"  {r['repository']:42s} ready={r['ready_modules']:2d} / total={r['total_production_modules']:2d}  {r['breakdown']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
