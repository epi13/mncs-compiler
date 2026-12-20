#!/usr/bin/env python3
"""Connect native MNCS tests (`test` declarations & verification obligations)
to opt-in Generation 3 self-hosted compiler comparison.

Discovers existing native `.mncs` test suites from `.mncs/verification-obligations.json`,
workspace `tests/` directories, or caller-supplied test sources, resolves their
real transitive module import closures automatically (keeping every production
source byte-for-byte unchanged), compiles each discovered zero-argument test
case through both authoritative Stage-0 and verified Generation 3, executes them
in independent canonical mncs-vm instances, compares complete `TestResult`
values and canonical type identities, and caches receipts incrementally via
`self_hosted_build_comparison.compare_application_build`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import ecosystem_inventory  # noqa: E402
import self_hosted_build_comparison as shc  # noqa: E402

NATIVE_TEST_BRIDGE_SCHEMA = "mncs.compiler.native-test-comparison/1"

_MODULE_RE = re.compile(r"^\s*module\s+([A-Za-z0-9_.]+)\s*;", re.MULTILINE)
_USE_RE = re.compile(r"^\s*use\s+([A-Za-z0-9_.]+)(?:\s+as\s+[A-Za-z0-9_]+)?\s*;", re.MULTILINE)
_TEST_DECL_RE = re.compile(r"(?m)^(\s*)test(\s+[A-Za-z_][A-Za-z0-9_]*\s*\(\s*\)\s*->)")
_TEST_NAME_RE = re.compile(r"(?m)^\s*test\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\)\s*->")


def default_workspace_library_roots(workspace_root: Path) -> list[Path]:
    """Ordered authoritative MNCS module roots across the workspace."""
    candidates = [
        workspace_root / "mncs-stdlib" / "library",
        workspace_root / "MNCS-Commons" / "src" / "mncs_commons",
        workspace_root / "mncs-test" / "native",
        workspace_root / "mncs-cli" / "src",
        workspace_root / "mncs-environment" / "native",
        workspace_root / "mncs-language-service" / "mncs",
        workspace_root / "mncs-debug" / "native",
        workspace_root / "mncs-doctor" / "mncs",
        workspace_root / "mncs-automation" / "native",
        workspace_root / "mncs-forge" / "src" / "mncs_forge" / "resources" / "native",
        workspace_root / "mncs-vm" / "native",
        workspace_root / "mncs-compiler" / "src",
    ]
    return [p for p in candidates if p.is_dir()]


def build_workspace_module_index(workspace_root: Path) -> dict[str, Path]:
    """Authoritative whole-ecosystem `module <name>;` -> absolute source path index.

    Uses `ecosystem_inventory.build_authoritative_module_index` so every production
    repository across the workspace resolves deterministically with canonical ownership
    (excluding Stage-0 bootstrap mirrors, fixtures, tests, and vendored copies).
    """
    idx = ecosystem_inventory.build_authoritative_module_index(workspace_root)
    if idx:
        return idx
    return build_module_index(default_workspace_library_roots(workspace_root))


def build_module_index(library_roots: list[Path]) -> dict[str, Path]:
    """Index declared `module <name>;` -> absolute source path across library roots."""
    index: dict[str, Path] = {}
    for root in library_roots:
        if not root.is_dir():
            continue
        for mncs_file in sorted(root.rglob("*.mncs")):
            try:
                head = mncs_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            m = _MODULE_RE.search(head)
            if m and m.group(1) not in index:
                index[m.group(1)] = mncs_file.resolve()
    return index


def resolve_transitive_closure(
    root_source: str,
    *,
    module_index: dict[str, Path],
    extra_modules: dict[str, str] | None = None,
) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """Resolve all `use` imports recursively.

    Returns (modules_text_by_name, tracked_paths_sha256, missing_imports).
    Production files are read verbatim without modification.
    """
    extra = dict(extra_modules or {})
    root_mod = _MODULE_RE.search(root_source)
    root_mod_name = root_mod.group(1) if root_mod else "__root__"

    resolved_text: dict[str, str] = {}
    tracked_paths: dict[str, str] = {}
    missing: list[str] = []
    visited: set[str] = set()

    def walk(mod_name: str, text: str) -> None:
        if mod_name in visited:
            return
        visited.add(mod_name)
        for dep in _USE_RE.findall(text):
            if dep == root_mod_name:
                continue
            if dep in extra:
                resolved_text[dep] = extra[dep]
                walk(dep, extra[dep])
            elif dep in module_index:
                p = module_index[dep]
                raw = p.read_bytes()
                dep_text = raw.decode("utf-8")
                resolved_text[dep] = dep_text
                tracked_paths[str(p)] = hashlib.sha256(raw).hexdigest()
                walk(dep, dep_text)
            elif f"{dep}.v1" in module_index:
                canon_dep = f"{dep}.v1"
                p = module_index[canon_dep]
                raw = p.read_bytes()
                dep_text = raw.decode("utf-8")
                resolved_text[canon_dep] = dep_text
                tracked_paths[str(p)] = hashlib.sha256(raw).hexdigest()
                walk(canon_dep, dep_text)
            elif dep not in missing:
                missing.append(dep)

    walk(root_mod_name, root_source)
    return resolved_text, tracked_paths, missing


def project_test_suite_for_vm_callable(suite_source: str) -> tuple[str, list[str]]:
    """Project `test foo() -> ...` declarations to `fn foo() -> ...` for pure VM entry.

    Only applies to the test driver module; imported production modules remain
    byte-for-byte untouched.
    """
    names = _TEST_NAME_RE.findall(suite_source)
    projected = _TEST_DECL_RE.sub(r"\1fn\2", suite_source)
    return projected, names


def discover_native_test_suites(
    workspace_root: Path,
    *,
    repositories: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Discover native `.mncs` test suites from verification inventories and `tests/`."""
    if repositories is not None:
        repos = list(repositories)
    else:
        eco_repos = sorted(
            d.name for d in workspace_root.iterdir()
            if d.is_dir() and not d.name.startswith(".") and (d / ".git").exists()
            and ((d / ".mncs" / "verification-obligations.json").is_file() or (d / "tests").is_dir())
        ) if workspace_root.is_dir() else []
        repos = eco_repos or [
            "mncs-test",
            "mncs-cli",
            "mncs-compiler",
            "mncs-stdlib",
            "mncs-environment",
            "mncs-language-service",
            "mncs-debug",
            "mncs-doctor",
            "mncs-automation",
            "mncs-forge",
            "MNCS-Commons",
        ]
    seen_paths: set[Path] = set()
    suites: list[dict[str, Any]] = []

    def add_suite(repo_name: str, path: Path, obligation_id: str | None = None, libs: list[Path] | None = None) -> None:
        resolved = path.resolve()
        if resolved in seen_paths or not resolved.is_file():
            return
        try:
            text = resolved.read_text(encoding="utf-8")
        except OSError:
            return
        test_names = _TEST_NAME_RE.findall(text)
        if not test_names:
            return
        mod_m = _MODULE_RE.search(text)
        if not mod_m:
            return
        seen_paths.add(resolved)
        suites.append({
            "repository": repo_name,
            "path": str(resolved),
            "module": mod_m.group(1),
            "imports": _USE_RE.findall(text),
            "test_names": test_names,
            "obligation_id": obligation_id,
            "library_paths": [str(p.resolve()) for p in (libs or []) if p.is_dir()],
        })

    for repo_name in repos:
        repo_dir = workspace_root / repo_name
        if not repo_dir.is_dir():
            continue
        inv = repo_dir / ".mncs/verification-obligations.json"
        if inv.is_file():
            try:
                doc = json.loads(inv.read_text(encoding="utf-8"))
                for ob in doc.get("obligations", []):
                    ex = ob.get("executor") or {}
                    if ex.get("kind") != "native_first_class_test":
                        continue
                    libs = [(repo_dir / lp) for lp in (ex.get("library_paths") or [])]
                    for sp in ex.get("source_paths") or []:
                        add_suite(repo_name, repo_dir / sp, obligation_id=ob.get("identity"), libs=libs)
            except (OSError, json.JSONDecodeError):
                pass
        tests_dir = repo_dir / "tests"
        if tests_dir.is_dir():
            for mncs_file in sorted(tests_dir.rglob("*.mncs")):
                if "fixtures" in mncs_file.parts:
                    continue
                add_suite(repo_name, mncs_file)
    return suites


def _stage0_compile_application(
    request: dict[str, Any],
    *,
    checkout: Path,
    probe_bin: Path | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Run independent locked Stage-0 `compile_application` for a test entrypoint."""
    import test_native_decl_vm_emit as decl_vm

    probe = probe_bin or decl_vm.LOCKED_ORACLE_PROBE.resolve()
    env = os.environ.copy()
    env["MNCS_PROBE_MODULES"] = ""
    env["MNCS_PROBE_EXECUTION_MODULES"] = ""
    env["MNCS_PROBE_GENERIC_SEEDS"] = "[]"
    env.pop("MNCS_PROBE_BACKEND", None)
    env["MNCS_PROBE_CACHE_DIR"] = str(decl_vm.batch.single_emit.CACHE_DIR)
    env["MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES"] = str(decl_vm.batch.single_emit.MAX_AS_BYTES)
    env["MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT"] = str(checkout)

    wire = (
        json.dumps({"execution_status": True}) + "\n"
        + json.dumps({"compile_application": request}) + "\n"
    ).encode("utf-8")
    proc = subprocess.run(
        [str(probe)],
        cwd=checkout,
        env=env,
        input=wire,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"locked Stage-0 probe exited {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[-500:]}")
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    return json.loads(lines[-1])


def run_native_test_suite_comparison(
    *,
    suite_source: str,
    suite_source_id: str,
    extra_modules: dict[str, str] | None = None,
    tracked_source_paths: dict[str, str] | None = None,
    library_roots: list[Path] | None = None,
    selected_tests: list[str] | None = None,
    generation: str = "latest",
    checkout: Path = ROOT,
    cache_path: Path | None = None,
    step_budget: int = shc.DEFAULT_COMPILE_STEP_BUDGET,
    call_step_budget: int = shc.DEFAULT_BEHAVIORAL_CALL_STEP_BUDGET,
    max_tests: int = 16,
    authoritative_override_by_test: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compile and behaviorally compare native `test` cases through Stage-0 and Gen 3."""
    t0 = time.monotonic()
    checkout = checkout.resolve()
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    roots = library_roots if library_roots is not None else default_workspace_library_roots(ws)
    mod_index = build_module_index(roots)

    projected_src, all_tests = project_test_suite_for_vm_callable(suite_source)
    mod_m = _MODULE_RE.search(projected_src)
    if not mod_m:
        return {
            "schema_version": NATIVE_TEST_BRIDGE_SCHEMA,
            "status": "unavailable_evidence",
            "reason": "test suite missing module declaration",
            "elapsed_seconds": round(time.monotonic() - t0, 4),
        }
    suite_module = mod_m.group(1)

    modules_map, resolved_tracked, missing = resolve_transitive_closure(
        projected_src, module_index=mod_index, extra_modules=extra_modules,
    )
    combined_tracked = dict(resolved_tracked)
    if tracked_source_paths:
        combined_tracked.update(tracked_source_paths)

    wanted_tests = list(all_tests)
    if selected_tests:
        wanted_set = set(selected_tests)
        wanted_tests = [t for t in all_tests if t in wanted_set]
    wanted_tests = wanted_tests[:max_tests]

    per_test: list[dict[str, Any]] = []
    status_counts: dict[str, int] = {}
    reused_count = 0
    total_vm_invocations = 0

    for test_name in wanted_tests:
        req = {
            "schema_version": "mncs.compiler.application-build-request/1",
            "target": "mncs-vm-0.1",
            "root_source_id": suite_source_id,
            "root_source": projected_src,
            "entry": {"module": suite_module, "function": test_name},
            "modules": modules_map,
            "capabilities": [],
            "effect_assumptions": [],
            "optimization_policy": "default",
            "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
        }
        if authoritative_override_by_test and test_name in authoritative_override_by_test:
            auth_resp = authoritative_override_by_test[test_name]
        else:
            auth_resp = _stage0_compile_application(req, checkout=checkout)

        comp = shc.compare_application_build(
            request=req,
            authoritative_response=auth_resp,
            generation=generation,
            checkout=checkout,
            cache_path=cache_path,
            tracked_source_paths=combined_tracked,
            step_budget=step_budget,
            call_step_budget=call_step_budget,
        )
        st = str(comp.get("status") or "unknown")
        status_counts[st] = status_counts.get(st, 0) + 1
        if comp.get("reused"):
            reused_count += 1
        total_vm_invocations += int(comp.get("vm_invocations") or 0)
        beh = comp.get("behavioral_comparison") or {}
        per_test.append({
            "test": test_name,
            "target_callable": comp.get("target_callable"),
            "status": st,
            "verdict": comp.get("verdict"),
            "verification_depth": comp.get("verification_depth"),
            "evidence_levels": comp.get("evidence_levels"),
            "reused": bool(comp.get("reused")),
            "vm_invocations": int(comp.get("vm_invocations") or 0),
            "cases_passed": beh.get("cases_passed", 0),
            "total_cases": beh.get("total_cases", 0),
            "reason": comp.get("reason"),
            "discrepancy_details": comp.get("discrepancy_details"),
            "declaring_modules": (comp.get("self_hosted_artifact") or {}).get("declaring_modules", []),
        })

    beh_passed = status_counts.get("behavioral_matched", 0)
    discrepancies = status_counts.get("semantic_disagreement", 0)
    if not wanted_tests:
        overall = "unavailable_evidence"
    elif discrepancies > 0:
        overall = "semantic_disagreement"
    elif beh_passed == len(wanted_tests):
        overall = "behavioral_matched"
    elif status_counts.get("resource_exhaustion", 0) > 0:
        overall = "resource_exhaustion"
    else:
        overall = "partial_or_unavailable"

    return {
        "schema_version": NATIVE_TEST_BRIDGE_SCHEMA,
        "suite_module": suite_module,
        "suite_source_id": suite_source_id,
        "status": overall,
        "verdict": "PASS" if overall == "behavioral_matched" else ("DISCREPANCY" if discrepancies > 0 else "INCOMPLETE"),
        "discovered_test_count": len(all_tests),
        "executed_test_count": len(wanted_tests),
        "behavioral_matched": beh_passed,
        "discrepancies": discrepancies,
        "reused_count": reused_count,
        "total_vm_invocations": total_vm_invocations,
        "status_counts": status_counts,
        "missing_imports": missing,
        "resolved_dependency_modules": sorted(modules_map.keys()),
        "per_test": per_test,
        "elapsed_seconds": round(time.monotonic() - t0, 4),
    }


def run_discovered_native_tests_for_request(
    *,
    request: dict[str, Any],
    generation: str = "latest",
    checkout: Path = ROOT,
    cache_path: Path | None = None,
    max_suites: int = 2,
    max_tests_per_suite: int = 8,
) -> dict[str, Any]:
    """Discover native `.mncs` test suites exercising `request['entry']['module']` and run them."""
    checkout = checkout.resolve()
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    entry = request.get("entry") or {}
    target_mod = str(entry.get("module") or "")
    if not target_mod:
        return {
            "schema_version": NATIVE_TEST_BRIDGE_SCHEMA,
            "status": "unavailable_evidence",
            "reason": "request has no concrete entry module for native test discovery",
            "suites": [],
        }

    # Combine caller-supplied modules + root_source so edits in the request override disk!
    override_modules = dict(request.get("modules") or {})
    root_src = str(request.get("root_source") or "")
    if root_src:
        override_modules[target_mod] = root_src

    all_suites = discover_native_test_suites(ws)
    matching = [s for s in all_suites if target_mod in s["imports"]][:max_suites]
    if not matching:
        return {
            "schema_version": NATIVE_TEST_BRIDGE_SCHEMA,
            "status": "no_matching_native_tests",
            "target_module": target_mod,
            "discovered_suite_count": len(all_suites),
            "matched_suite_count": 0,
            "suites": [],
        }

    suite_reports = []
    for s in matching:
        sp = Path(s["path"])
        raw = sp.read_bytes()
        rep = run_native_test_suite_comparison(
            suite_source=raw.decode("utf-8"),
            suite_source_id=sp.name,
            extra_modules=override_modules,
            tracked_source_paths={str(sp): hashlib.sha256(raw).hexdigest()},
            generation=generation,
            checkout=checkout,
            cache_path=cache_path,
            max_tests=max_tests_per_suite,
        )
        rep["obligation_id"] = s.get("obligation_id")
        suite_reports.append(rep)

    all_passed = bool(suite_reports) and all(r["status"] == "behavioral_matched" for r in suite_reports)
    any_disc = any(r.get("discrepancies", 0) > 0 for r in suite_reports)
    return {
        "schema_version": NATIVE_TEST_BRIDGE_SCHEMA,
        "target_module": target_mod,
        "status": "behavioral_matched" if all_passed else ("semantic_disagreement" if any_disc else "partial_or_unavailable"),
        "matched_suite_count": len(suite_reports),
        "total_tests_executed": sum(r.get("executed_test_count", 0) for r in suite_reports),
        "total_tests_behavioral_matched": sum(r.get("behavioral_matched", 0) for r in suite_reports),
        "total_tests_reused": sum(r.get("reused_count", 0) for r in suite_reports),
        "total_vm_invocations": sum(r.get("total_vm_invocations", 0) for r in suite_reports),
        "suites": suite_reports,
    }
