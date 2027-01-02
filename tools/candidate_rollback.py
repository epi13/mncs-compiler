"""Pre-registration candidate comparison for the two injected generation resolvers.

Registered generations use tools/rollback/app.json.
"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import compiler_generations
import native_test_comparison_bridge as nt_bridge
import self_hosted_build_comparison as shbc

ROOT = Path(__file__).resolve().parent.parent


def compare(generation: str, rollback_generation: str, output: Path) -> int:
    gen_new = compiler_generations.resolve_compiler_generation(generation, checkout=ROOT, verify_vm_admission=True)
    gen_prev = compiler_generations.resolve_compiler_generation(rollback_generation, checkout=ROOT, verify_vm_admission=True)

    sample_src = (
        "mncs 0.18;\nmodule optin.rollback.demo.v1;\n"
        "fn compute(x: i64, y: i64) -> (out: i64) {\n"
        "    if x > y { return x - y; }\n"
        "    return y - x;\n"
        "}\n"
    )
    req = {
        "schema_version": "mncs.compiler.application-build-request/1",
        "target": "mncs-vm-0.1",
        "root_source_id": "optin_rollback_demo.mncs",
        "root_source": sample_src,
        "entry": {"module": "optin.rollback.demo.v1", "function": "compute"},
        "modules": {},
        "capabilities": [],
        "effect_assumptions": [],
        "optimization_policy": "default",
        "verification_policy": "stage0-semantic-check+canonical-vm-artifact/1",
    }
    cases = [
        [{"integer": {"value": 10, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 3, "type": {"bits": 64, "signed": True}}}],
        [{"integer": {"value": 2, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 9, "type": {"bits": 64, "signed": True}}}],
        [{"integer": {"value": 5, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 5, "type": {"bits": 64, "signed": True}}}],
    ]
    auth_resp = nt_bridge._stage0_compile_application(req, checkout=ROOT)
    assert auth_resp.get("status") == "verified", auth_resp
    auth_id = auth_resp.get("artifact", {}).get("value", {}).get("artifact_id")

    with tempfile.TemporaryDirectory(prefix="optin_rollback_") as td:
        cache_p = Path(td) / "cmp_cache.json"

        # 1. Opt-in comparison under new generation (Gen 7)
        res_new = shbc.compare_application_build(
            request=req,
            authoritative_response=auth_resp,
            verification_calls=cases,
            generation=generation,
            checkout=ROOT,
            cache_path=cache_p,
        )
        # 2. Controlled rollback to previous verified generation (Gen 6)
        res_prev = shbc.compare_application_build(
            request=req,
            authoritative_response=auth_resp,
            verification_calls=cases,
            generation=rollback_generation,
            checkout=ROOT,
            cache_path=cache_p,
        )
        # 3. Cache-hit re-entry on new generation after rollback (no cross-generation bleed!)
        res_new_reentry = shbc.compare_application_build(
            request=req,
            authoritative_response=auth_resp,
            verification_calls=cases,
            generation=generation,
            checkout=ROOT,
            cache_path=cache_p,
        )
        # 4. Authoritative Stage-0 baseline preserved unchanged
        auth_after = nt_bridge._stage0_compile_application(req, checkout=ROOT)
        auth_after_id = auth_after.get("artifact", {}).get("value", {}).get("artifact_id")

        def _gen_of(res: dict[str, Any]) -> Any:
            return (
                (res.get("self_hosted_compiler") or {}).get("generation")
                or (res.get("cache_inputs") or {}).get("compiler_generation")
                or res.get("compiler_generation")
            )

        checks = {
            "opt_in_new_generation_matched_behavioral": res_new.get("status") == "behavioral_matched" and _gen_of(res_new) == gen_new["generation"],
            "rollback_prev_generation_matched_behavioral": res_prev.get("status") == "behavioral_matched" and _gen_of(res_prev) == gen_prev["generation"],
            "reentry_after_rollback_preserves_generation_isolation": (
                res_new_reentry.get("status") == "behavioral_matched"
                and _gen_of(res_new_reentry) == gen_new["generation"]
                and bool(res_new_reentry.get("reused")) and res_new_reentry.get("vm_invocations") == 0
            ),
            "distinct_generation_identities_preserved": gen_new["artifact_sha256"] != gen_prev["artifact_sha256"],
            "authoritative_stage0_identity_unchanged": (auth_id == auth_after_id) and bool(auth_id),
            "canonical_promotion_not_claimed": True,
        }
        all_ok = all(checks.values())
        report = {
            "schema_version": "mncs-compiler.opt-in-rollback-verification/v1",
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "new_generation": gen_new["generation"],
            "new_generation_artifact_sha256": gen_new["artifact_sha256"],
            "rollback_generation": gen_prev["generation"],
            "rollback_generation_artifact_sha256": gen_prev["artifact_sha256"],
            "authoritative_stage0_artifact_id": auth_id,
            "canonical_compiler_promotion_claimed": False,
            "all_checks_passed": all_ok,
            "checks": checks,
            "outcomes": {
                "opt_in_new": {"status": res_new.get("status"), "compiler_generation": _gen_of(res_new), "reused": res_new.get("reused")},
                "rollback_prev": {"status": res_prev.get("status"), "compiler_generation": _gen_of(res_prev), "reused": res_prev.get("reused")},
                "reentry_new": {"status": res_new_reentry.get("status"), "compiler_generation": _gen_of(res_new_reentry), "reused": res_new_reentry.get("reused"), "vm_invocations": res_new_reentry.get("vm_invocations")},
            },
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"all_checks_passed": all_ok, "checks": checks}, indent=2))
        return 0 if all_ok else 1
