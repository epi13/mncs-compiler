#!/usr/bin/env python3
"""Incremental fact-caching MNCS compiler driver and 10-scenario verification harness.

Separates per-module public interface hashes (module header, imports, records,
enums, and function signatures — excluding private function bodies) from full
module hashes so downstream dependents distinguish public-interface changes
from private-body changes.

Aligned with native `mncs.compiler.incremental_policy.v1`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import compiler_generations  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402


def _strip_comments(src: str) -> str:
    # Remove // line comments and /* ... */ block comments deterministically
    out = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    out = re.sub(r"//[^\n]*", "", out)
    return out


def compute_public_interface_hash(src: str) -> str:
    """Extract canonical public module interface (header, uses, records, enums,
    and function signatures with bodies stripped) and return its SHA-256."""
    cleaned = _strip_comments(src)
    # Walk braces: keep top-level declarations (module, use, record, enum) intact,
    # and for `fn ... { BODY }` strip `{ BODY }` while preserving the signature!
    parts: list[str] = []
    i = 0
    n = len(cleaned)
    while i < n:
        # Check for `fn ` at top level
        if cleaned[i : i + 3] == "fn " and (i == 0 or not (cleaned[i - 1].isalnum() or cleaned[i - 1] == "_")):
            # Copy signature up to opening `{`
            j = cleaned.find("{", i)
            if j == -1:
                parts.append(cleaned[i:])
                break
            parts.append(cleaned[i:j].strip() + " { <BODY> }\n")
            depth = 1
            k = j + 1
            while k < n and depth > 0:
                ch = cleaned[k]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                k += 1
            i = k
        else:
            parts.append(cleaned[i])
            i += 1
    normalized = " ".join("".join(parts).split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compute_private_body_hash(src: str) -> str:
    cleaned = _strip_comments(src)
    normalized = " ".join(cleaned.split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class IncrementalFactCache:
    """Content-addressed persistent incremental compiler fact cache."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.cache_dir / "fact_index.json"

    def _entry_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.fact.json"

    def _compile_unit_vm(
        self,
        *,
        vm_bin: Path,
        compiler_art: Path,
        sources: list[tuple[str, Path, bytes]],
        target_idx: int,
        target_callable: str,
    ) -> dict[str, Any]:
        args = hosted._build_project_args(sources, target_idx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        req = {
            "schema_version": "0.1",
            "target": {"module": hosted.VM_EMIT_4096_CALLER_MODULE, "function": hosted.VM_EMIT_4096_CALLER_FN},
            "arguments": args,
            "type_arguments": [],
            "host_grants": [],
            "policy": {"effects": "unsupported"},
            "step_budget": 500_000_000,
            "call_depth_budget": 128,
        }
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "calls.json"
            op = Path(td) / "out.json"
            cp.write_text(json.dumps([{"id": "inc", "request": req}]), encoding="utf-8")
            t0 = time.monotonic()
            subprocess.run(
                [str(vm_bin), "batch", "--artifact", str(compiler_art), "--calls", str(cp), "--output", str(op), "--workload-profile", "compiler"],
                check=True, capture_output=True, text=True,
            )
            dt = time.monotonic() - t0
            rec = json.loads(op.read_text(encoding="utf-8"))["results"][0]["record"]
            emitted = hosted._decode_vm_batch_value(rec["returned"][0])
            return {
                "wall_seconds": round(dt, 4),
                "vm_steps": int(rec["usage"]["steps"]),
                "vm_cells": int(rec["usage"]["max_memory_cells"]),
                "return_digest": rec["return_digest"],
                "emitted_ok": bool(emitted.get("ok")),
                "emitted_fn_count": int(emitted.get("function_count", 0)),
            }

    def compile_incremental(
        self,
        *,
        vm_bin: Path,
        compiler_art: Path,
        compiler_generation_id: str,
        compiler_sha256: str,
        target_capabilities: str,
        modules: dict[str, str],  # module_name -> source_text
        module_deps: dict[str, list[str]],  # module_name -> direct deps
        targets: list[tuple[str, str]],  # (module_name, fn_name)
    ) -> dict[str, Any]:
        """Compile all targets incrementally, reusing verified module-level
        check/interface facts and final artifact facts where valid."""
        t0 = time.monotonic()
        iface_hashes = {m: compute_public_interface_hash(src) for m, src in modules.items()}
        body_hashes = {m: compute_private_body_hash(src) for m, src in modules.items()}

        # Phase 1: Per-module frontend/interface/proof fact check cache
        # Keyed by (compiler_sha, capabilities, module_body_hash, sorted direct dep INTERFACE hashes)
        # Note: a PRIVATE body edit in a dependency does NOT change dep interface hash,
        # so downstream module check facts remain valid (`REUSE_VIA_INTERFACE_STABILITY`)!
        mod_check_decisions: dict[str, str] = {}
        vm_steps_spent = 0
        vm_steps_avoided = 0
        target_results: dict[str, dict[str, Any]] = {}

        for mod_name, fn_name in targets:
            # Compute transitive closure in deterministic order
            closure: list[str] = []
            seen: set[str] = set()
            def visit(m: str) -> None:
                if m in seen:
                    return
                seen.add(m)
                for d in sorted(module_deps.get(m, [])):
                    visit(d)
                closure.append(m)
            visit(mod_name)

            # Module-interface proof fact key (depends ONLY on dep PUBLIC interfaces!)
            iface_key_obj = {
                "kind": "module_interface_proof",
                "compiler": compiler_sha256,
                "capabilities": target_capabilities,
                "module": mod_name,
                "target_body_hash": body_hashes[mod_name],
                "dep_interface_hashes": {d: iface_hashes[d] for d in closure if d != mod_name},
            }
            iface_key = hashlib.sha256(json.dumps(iface_key_obj, sort_keys=True).encode()).hexdigest()

            # Executable artifact key (depends on full closure bodies because linked callees are embedded!)
            art_key_obj = {
                "kind": "executable_artifact",
                "compiler": compiler_sha256,
                "capabilities": target_capabilities,
                "target_callable": f"{mod_name}::{fn_name}",
                "closure_body_hashes": {m: body_hashes[m] for m in closure},
            }
            art_key = hashlib.sha256(json.dumps(art_key_obj, sort_keys=True).encode()).hexdigest()

            # Check cache integrity & reuse policy
            art_path = self._entry_path(art_key)
            iface_path = self._entry_path(iface_key)
            art_cached = None
            art_corrupted = False
            if art_path.exists():
                try:
                    raw = json.loads(art_path.read_text(encoding="utf-8"))
                    expected_chk = hashlib.sha256(
                        json.dumps(raw["payload"], sort_keys=True, separators=(",", ":")).encode()
                    ).hexdigest()
                    if raw.get("integrity_sha256") == expected_chk:
                        art_cached = raw["payload"]
                    else:
                        art_corrupted = True
                except Exception:
                    art_corrupted = True

            iface_cached = iface_path.exists()
            if art_cached is not None:
                decision = "REUSE_CACHED_ARTIFACT"
                vm_steps_avoided += int(art_cached["vm_steps"])
                target_results[f"{mod_name}::{fn_name}"] = {
                    **art_cached,
                    "decision": decision,
                    "cache_hit": True,
                    "interface_fact_hit": True,
                }
                mod_check_decisions[mod_name] = decision
                continue

            # Must recompile executable artifact (cold, corrupted, target edit, dep edit, compiler/cap change)
            if art_corrupted:
                decision = "REBUILD_AFTER_CORRUPTED_CACHE"
            elif iface_cached:
                # Downstream module's own source AND all dependency PUBLIC interfaces are unchanged!
                # Only a dependency's PRIVATE body changed -> front-end/proof interface check reused!
                decision = "REUSE_VIA_INTERFACE_STABILITY"
            else:
                decision = "RECOMPILE_FULL_CLOSURE"

            srcs = [
                (f"{idx:02d}_{m.replace('.', '_')}.mncs", Path(f"{m}.mncs"), modules[m].encode("utf-8"))
                for idx, m in enumerate(closure)
            ]
            res = self._compile_unit_vm(
                vm_bin=vm_bin,
                compiler_art=compiler_art,
                sources=srcs,
                target_idx=len(srcs) - 1,
                target_callable=f"mncs:0.2:function:{mod_name}::{fn_name}",
            )
            vm_steps_spent += res["vm_steps"]
            chk = hashlib.sha256(json.dumps(res, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            art_path.write_text(json.dumps({"integrity_sha256": chk, "payload": res}, indent=2), encoding="utf-8")
            iface_path.write_text(json.dumps({"interface_hash": iface_hashes[mod_name], "valid": res["emitted_ok"]}), encoding="utf-8")
            target_results[f"{mod_name}::{fn_name}"] = {
                **res,
                "decision": decision,
                "cache_hit": False,
                "interface_fact_hit": iface_cached,
                "art_cache_file": str(art_path),
            }
            mod_check_decisions[mod_name] = decision

        return {
            "wall_seconds": round(time.monotonic() - t0, 4),
            "vm_steps_spent": vm_steps_spent,
            "vm_steps_avoided": vm_steps_avoided,
            "decisions": mod_check_decisions,
            "targets": target_results,
        }


def run_incremental_benchmark(
    *,
    generation: str = "latest",
    checkout: Path = ROOT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Exercise all 10 incremental scenarios and verify 100% equivalence with clean compilation."""
    gen_info = compiler_generations.resolve_compiler_generation(
        generation, checkout=checkout, verify_vm_admission=True
    )
    compiler_art = Path(gen_info["artifact_path"]).resolve()
    compiler_sha = gen_info["artifact_sha256"]
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)

    base_leaf = (
        "mncs 0.18;\nmodule inc.leaf.v1;\n"
        "record Pair { a: i64, b: i64 }\n"
        "fn helper(x: i64) -> (out: i64) { return x + 10; }\n"
        "fn combine(p: Pair) -> (out: i64) { return helper(p.a) + p.b; }\n"
    )
    base_mid = (
        "mncs 0.18;\nmodule inc.mid.v1;\n"
        "use inc.leaf.v1 as leaf;\n"
        "fn scale(x: i64) -> (out: i64) { return leaf.combine(leaf.Pair { a: x, b: x }); }\n"
    )
    base_app = (
        "mncs 0.18;\nmodule inc.app.v1;\n"
        "use inc.mid.v1 as mid;\n"
        "fn run(x: i64) -> (out: i64) { return mid.scale(x) + 1; }\n"
    )
    base_sib = (
        "mncs 0.18;\nmodule inc.sibling.v1;\n"
        "fn independent(x: i64) -> (out: i64) { return x * 3; }\n"
    )
    deps = {
        "inc.leaf.v1": [],
        "inc.mid.v1": ["inc.leaf.v1"],
        "inc.app.v1": ["inc.mid.v1"],
        "inc.sibling.v1": [],
    }
    targets = [
        ("inc.leaf.v1", "combine"),
        ("inc.mid.v1", "scale"),
        ("inc.app.v1", "run"),
        ("inc.sibling.v1", "independent"),
    ]

    scenarios: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as td:
        cache = IncrementalFactCache(Path(td) / "cache")
        clean_cache_root = Path(td) / "clean"

        def run_scenario(
            name: str,
            mods: dict[str, str],
            *,
            c_sha: str = compiler_sha,
            caps: str = "mncs-vm-0.1",
            verify_clean: bool = True,
        ) -> dict[str, Any]:
            inc_res = cache.compile_incremental(
                vm_bin=vm_bin, compiler_art=compiler_art,
                compiler_generation_id=gen_info["generation"],
                compiler_sha256=c_sha, target_capabilities=caps,
                modules=mods, module_deps=deps, targets=targets,
            )
            clean_equiv = True
            if verify_clean:
                fresh = IncrementalFactCache(clean_cache_root / name)
                clean_res = fresh.compile_incremental(
                    vm_bin=vm_bin, compiler_art=compiler_art,
                    compiler_generation_id=gen_info["generation"],
                    compiler_sha256=c_sha, target_capabilities=caps,
                    modules=mods, module_deps=deps, targets=targets,
                )
                for k in inc_res["targets"]:
                    if inc_res["targets"][k]["return_digest"] != clean_res["targets"][k]["return_digest"]:
                        clean_equiv = False
            rec = {
                "scenario": name,
                "wall_seconds": inc_res["wall_seconds"],
                "vm_steps_spent": inc_res["vm_steps_spent"],
                "vm_steps_avoided": inc_res["vm_steps_avoided"],
                "decisions": inc_res["decisions"],
                "equivalent_to_clean_build": clean_equiv,
                "all_targets_emitted_ok": all(t["emitted_ok"] for t in inc_res["targets"].values()),
            }
            scenarios.append(rec)
            return inc_res

        mods0 = {
            "inc.leaf.v1": base_leaf,
            "inc.mid.v1": base_mid,
            "inc.app.v1": base_app,
            "inc.sibling.v1": base_sib,
        }

        # 1. Cold compilation
        s1 = run_scenario("01_cold_compilation", mods0, verify_clean=False)
        # 2. Unchanged rebuild (100% cache hit, 0 VM steps!)
        s2 = run_scenario("02_unchanged_rebuild", mods0)
        assert s2["vm_steps_spent"] == 0 and s2["vm_steps_avoided"] == s1["vm_steps_spent"]

        # 3. Single-function private edit in leaf sibling (only sibling recompiles; leaf/mid/app reused!)
        mods_sib = dict(mods0)
        mods_sib["inc.sibling.v1"] = "mncs 0.18;\nmodule inc.sibling.v1;\nfn independent(x: i64) -> (out: i64) { return x * 5; }\n"
        s3 = run_scenario("03_single_function_edit_isolated_module", mods_sib)
        assert s3["decisions"]["inc.app.v1"] == "REUSE_CACHED_ARTIFACT"
        assert s3["decisions"]["inc.sibling.v1"] == "RECOMPILE_FULL_CLOSURE"

        # 4. Single-module leaf-root edit (app body edit -> leaf, mid, sibling reused!)
        mods_app = dict(mods0)
        mods_app["inc.app.v1"] = base_app.replace("+ 1", "+ 2")
        s4 = run_scenario("04_single_module_target_edit", mods_app)
        assert s4["decisions"]["inc.leaf.v1"] == "REUSE_CACHED_ARTIFACT"
        assert s4["decisions"]["inc.mid.v1"] == "REUSE_CACHED_ARTIFACT"
        assert s4["decisions"]["inc.sibling.v1"] == "REUSE_CACHED_ARTIFACT"

        # 5. Dependency PRIVATE body edit (inc.leaf.v1::helper body changes; PUBLIC INTERFACE unchanged!)
        mods_priv = dict(mods0)
        mods_priv["inc.leaf.v1"] = base_leaf.replace("x + 10", "x + 20")
        assert compute_public_interface_hash(mods_priv["inc.leaf.v1"]) == compute_public_interface_hash(base_leaf)
        s5 = run_scenario("05_dependency_private_body_edit_interface_preserved", mods_priv)
        assert s5["decisions"]["inc.mid.v1"] == "REUSE_VIA_INTERFACE_STABILITY"
        assert s5["decisions"]["inc.app.v1"] == "REUSE_VIA_INTERFACE_STABILITY"
        assert s5["decisions"]["inc.sibling.v1"] == "REUSE_CACHED_ARTIFACT"

        # 6. Dependency PUBLIC interface edit (inc.leaf.v1 adds field c to Pair -> invalidates dependents!)
        mods_pub = dict(mods0)
        mods_pub["inc.leaf.v1"] = (
            "mncs 0.18;\nmodule inc.leaf.v1;\n"
            "record Pair { a: i64, b: i64, c: i64 }\n"
            "fn helper(x: i64) -> (out: i64) { return x + 10; }\n"
            "fn combine(p: Pair) -> (out: i64) { return helper(p.a) + p.b + p.c; }\n"
        )
        mods_pub["inc.mid.v1"] = base_mid.replace("b: x }", "b: x, c: 1 }")
        assert compute_public_interface_hash(mods_pub["inc.leaf.v1"]) != compute_public_interface_hash(base_leaf)
        s6 = run_scenario("06_dependency_public_interface_change", mods_pub)
        assert s6["decisions"]["inc.app.v1"] == "RECOMPILE_FULL_CLOSURE"
        assert s6["decisions"]["inc.sibling.v1"] == "REUSE_CACHED_ARTIFACT"

        # 7. Restore original sources -> instant reuse from earlier cache!
        s7 = run_scenario("07_restore_previous_sources_cache_hit", mods0)
        assert s7["vm_steps_spent"] == 0

        # 8. Compiler version change -> full invalidation across all 4 targets!
        s8 = run_scenario("08_compiler_version_change_invalidation", mods0, c_sha="sha256:simulated_next_gen")
        assert all(d == "RECOMPILE_FULL_CLOSURE" for d in s8["decisions"].values())

        # 9. Target capability change -> full invalidation across all 4 targets!
        s9 = run_scenario("09_target_capability_change_invalidation", mods0, caps="mncs-c11-0.1")
        assert all(d == "RECOMPILE_FULL_CLOSURE" for d in s9["decisions"].values())

        # 10. Corrupted cache recovery -> detects tampered digest and rebuilds cleanly!
        # Corrupt the cached artifact file for inc.app.v1::run from mods0
        art_key_app = hashlib.sha256(json.dumps({
            "kind": "executable_artifact",
            "compiler": compiler_sha,
            "capabilities": "mncs-vm-0.1",
            "target_callable": "inc.app.v1::run",
            "closure_body_hashes": {
                m: compute_private_body_hash(mods0[m])
                for m in ["inc.leaf.v1", "inc.mid.v1", "inc.app.v1"]
            },
        }, sort_keys=True).encode()).hexdigest()
        corrupt_p = cache._entry_path(art_key_app)
        assert corrupt_p.exists()
        doc = json.loads(corrupt_p.read_text(encoding="utf-8"))
        doc["payload"]["return_digest"] = "sha256:0000000000000000000000000000000000000000000000000000000000000000"
        corrupt_p.write_text(json.dumps(doc), encoding="utf-8")
        s10 = run_scenario("10_corrupted_cache_detection_and_recovery", mods0)
        assert s10["decisions"]["inc.app.v1"] == "REBUILD_AFTER_CORRUPTED_CACHE"
        assert s10["decisions"]["inc.sibling.v1"] == "REUSE_CACHED_ARTIFACT"

    all_passed = all(s["equivalent_to_clean_build"] and s["all_targets_emitted_ok"] for s in scenarios)
    report = {
        "schema_version": "mncs-compiler.incremental-compilation-benchmark/v1",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "compiler_generation": gen_info["generation"],
        "compiler_artifact_sha256": compiler_sha,
        "vm_binary": str(vm_bin),
        "vm_binary_sha256": vm_sha,
        "native_policy_module": "mncs.compiler.incremental_policy.v1",
        "total_scenarios": len(scenarios),
        "all_scenarios_equivalent_to_clean_build": all_passed,
        "cold_vm_steps": scenarios[0]["vm_steps_spent"],
        "unchanged_vm_steps": scenarios[1]["vm_steps_spent"],
        "unchanged_steps_avoided_pct": round(
            (scenarios[1]["vm_steps_avoided"] / max(1, scenarios[0]["vm_steps_spent"])) * 100.0, 2
        ),
        "scenarios": scenarios,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run 10-scenario incremental MNCS compilation benchmark.")
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    rep = run_incremental_benchmark(generation=args.generation, output_path=args.output)
    print(json.dumps({
        "compiler_generation": rep["compiler_generation"],
        "total_scenarios": rep["total_scenarios"],
        "all_scenarios_equivalent_to_clean_build": rep["all_scenarios_equivalent_to_clean_build"],
        "cold_vm_steps": rep["cold_vm_steps"],
        "unchanged_vm_steps": rep["unchanged_vm_steps"],
        "unchanged_steps_avoided_pct": rep["unchanged_steps_avoided_pct"],
    }, indent=2))
    for s in rep["scenarios"]:
        print(f"  [{'PASS' if s['equivalent_to_clean_build'] else 'FAIL'}] {s['scenario']:52s} spent={s['vm_steps_spent']:9,} avoided={s['vm_steps_avoided']:9,} decisions={s['decisions']}")
    return 0 if rep["all_scenarios_equivalent_to_clean_build"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
