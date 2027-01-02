#!/usr/bin/env python3
"""VM corpora and differential checks for the Stage 2 family conformance driver.

Compare complete return values and canonical type identities against the
locked Stage-0 oracle and the embedded VM artifact. The caller owns emission.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_vm_emit as single_emit  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402

SEM = decl_vm.sem
BATCH = decl_vm.batch

U64_MAX = (1 << 64) - 1

def _u64_wire(v: int) -> dict:
    return single_emit._u64_val(int(v))


def _bool_wire(v: bool) -> dict:
    return single_emit._bool_val(bool(v))


def _byte_wire(b: int) -> dict:
    return single_emit._byte_val(int(b))


def _seq_wire(items: list[dict]) -> dict:
    return {"sequence": {"values": items}}


def _bytes_seq_wire(text: str | bytes) -> dict:
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    return _seq_wire([_byte_wire(b) for b in raw])


def _u64_seq_wire(vals: list[int]) -> dict:
    return _seq_wire([_u64_wire(v) for v in vals])


def _wire_record_signature(wire_val: dict) -> dict:
    """Extract canonical type_identity and per-field values + scalar/record types."""
    if "record" in wire_val:
        rec = wire_val["record"]
        fields_out: dict[str, Any] = {}
        field_types: dict[str, Any] = {}
        raw_fields = rec["fields"]
        if isinstance(raw_fields, dict):
            items = list(raw_fields.items())
        else:
            items = [
                (f["name"], f["value"]) if isinstance(f, dict) else (f[0], f[1])
                for f in raw_fields
            ]
        for fname, fval in items:
            fields_out[fname] = SEM.decode(fval)
            field_types[fname] = hosted.scalar_type_identity(fval)
        return {
            "kind": "record",
            "type_identity": rec["type_identity"],
            "fields": fields_out,
            "field_types": field_types,
        }
    return {
        "kind": "scalar",
        "type_identity": hosted.scalar_type_identity(wire_val),
        "value": SEM.decode(wire_val),
    }


def _check_tampered_refusal(artifact_path: Path) -> bool:
    raw = bytearray(artifact_path.read_bytes())
    # Flip a byte inside the JSON payload without breaking UTF-8/JSON structure:
    # mutate the artifact_id hex character.
    needle = b'"artifact_id":"sha256:'
    idx = raw.find(needle)
    if idx >= 0:
        pos = idx + len(needle)
        raw[pos] = ord("0") if raw[pos] != ord("0") else ord("1")
    else:
        raw[-2] = ord(" ") if raw[-2] != ord(" ") else ord("\t")
    with tempfile.TemporaryDirectory(prefix="mncs_tamper_") as td:
        tampered = Path(td) / "tampered.artifact.json"
        tampered.write_bytes(bytes(raw))
        res = BATCH._admit_artifact(tampered)
        return not bool(res["ok"])


def build_batch_summary_cases() -> list[tuple[str, list[dict]]]:
    """Comprehensive BatchSummary differential corpus covering all 8 required dimensions."""
    def make_args(
        tags: list[str],
        steps: list[int],
        mem: list[int],
        effects: list[int],
        depths: list[int],
        *,
        prior: dict[str, Any] | None = None,
    ) -> list[dict]:
        p = prior or {}
        args = [
            _u64_wire(p.get("calls", 0)),
            _u64_wire(p.get("completed", 0)),
            _u64_wire(p.get("program_failure", 0)),
            _u64_wire(p.get("trap", 0)),
            _u64_wire(p.get("capability_denied", 0)),
            _u64_wire(p.get("unsupported", 0)),
            _u64_wire(p.get("invalid_request", 0)),
            _u64_wire(p.get("budget_exhausted", 0)),
            _u64_wire(p.get("provider_failure", 0)),
            _u64_wire(p.get("host_failure", 0)),
            _u64_wire(p.get("terminated", 0)),
            _u64_wire(p.get("steps_total", 0)),
            _u64_wire(p.get("steps_max", 0)),
            _u64_wire(p.get("memory_cells_max", 0)),
            _u64_wire(p.get("effects_total", 0)),
            _u64_wire(p.get("call_depth_max", 0)),
            _u64_wire(p.get("unrecognized_outcomes", 0)),
            _bool_wire(p.get("overflowed", False)),
            _seq_wire([_bytes_seq_wire(t) for t in tags]),
            _u64_seq_wire(steps),
            _u64_seq_wire(mem),
            _u64_seq_wire(effects),
            _u64_seq_wire(depths),
        ]
        return args

    all_10_plus_unknown = [
        "completed",
        "program_failure",
        "trap",
        "capability_denied",
        "unsupported",
        "invalid_request",
        "budget_exhausted",
        "provider_failure",
        "host_failure",
        "terminated",
        "future_outcome",
    ]
    cases: list[tuple[str, list[dict]]] = [
        # 1. Empty batch
        ("empty_batch", make_args([], [], [], [], [])),
        # 2. All 10 recognized outcomes + unknown tag + resource totals & maximums
        (
            "all_outcomes_and_unknown_tag",
            make_args(
                all_10_plus_unknown,
                [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
                [2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22],
                [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                [1, 3, 2, 4, 1, 2, 3, 4, 5, 6, 7],
            ),
        ),
        # 3. Unknown outcome tags edge cases (empty string, 32-byte tag, prefix collision)
        (
            "unknown_tags_edge_cases",
            make_args(
                ["", "completed_", "a" * 32, "trapped"],
                [10, 20, 30, 40],
                [100, 50, 200, 150],
                [1, 0, 2, 3],
                [2, 8, 4, 6],
            ),
        ),
        # 4. Multi-chunk accumulation (seeded with prior non-zero chunk state)
        (
            "multi_chunk_accumulation",
            make_args(
                ["completed", "trap", "budget_exhausted"],
                [500, 100, 900],
                [4000, 1000, 3000],
                [7, 0, 3],
                [5, 12, 9],
                prior={
                    "calls": 11,
                    "completed": 5,
                    "program_failure": 1,
                    "trap": 2,
                    "capability_denied": 1,
                    "unsupported": 0,
                    "invalid_request": 1,
                    "budget_exhausted": 0,
                    "provider_failure": 0,
                    "host_failure": 1,
                    "terminated": 0,
                    "steps_total": 1200,
                    "steps_max": 600,
                    "memory_cells_max": 3500,
                    "effects_total": 15,
                    "call_depth_max": 10,
                    "unrecognized_outcomes": 0,
                    "overflowed": False,
                },
            ),
        ),
        # 5. Maximum supported chunk length (64 items)
        (
            "max_chunk_length_64",
            make_args(
                [all_10_plus_unknown[i % len(all_10_plus_unknown)] for i in range(64)],
                [i + 1 for i in range(64)],
                [(i * 7) % 100 + 1 for i in range(64)],
                [i % 5 for i in range(64)],
                [(i % 16) + 1 for i in range(64)],
            ),
        ),
        # 6. Mismatched parallel sequence lengths (each sequence mismatch)
        ("mismatch_steps_len", make_args(["completed"], [], [1], [0], [1])),
        ("mismatch_memory_cells_len", make_args(["completed", "trap"], [1, 2], [1], [0, 0], [1, 1])),
        ("mismatch_effects_len", make_args(["completed"], [1], [1], [0, 1], [1])),
        ("mismatch_call_depths_len", make_args(["completed"], [1], [1], [0], [])),
        # 7. Overflow: calls + completed + steps_total
        (
            "overflow_calls_completed_steps",
            make_args(
                ["completed"],
                [1],
                [0],
                [0],
                [0],
                prior={
                    "calls": U64_MAX,
                    "completed": U64_MAX,
                    "steps_total": U64_MAX,
                },
            ),
        ),
        # 8. Overflow: effects_total + unrecognized_outcomes + prior_overflowed sticky
        (
            "overflow_effects_and_unrecognized",
            make_args(
                ["future_x"],
                [5],
                [10],
                [2],
                [1],
                prior={
                    "effects_total": U64_MAX - 1,
                    "unrecognized_outcomes": U64_MAX,
                },
            ),
        ),
        (
            "overflow_prior_sticky",
            make_args(
                ["completed"],
                [1],
                [1],
                [1],
                [1],
                prior={"overflowed": True},
            ),
        ),
    ]
    return cases


def build_request_policy_cases() -> list[tuple[str, list[dict]]]:
    """Comprehensive resolve_request_policy_for_workload differential corpus."""
    def make_args(
        schema: str,
        *,
        has_host_grants: bool = False,
        effect_policy: int = 0,
        step_budget: int = 100_000,
        has_call_depth: bool = False,
        call_depth: int = 0,
        overrides: list[tuple[str, int]] | None = None,
        override_count: int | None = None,
        override_lengths: list[int] | None = None,
        override_values: list[int] | None = None,
        workload_profile: int = 0,
        schema_length: int | None = None,
    ) -> list[dict]:
        ovs = overrides or []
        dims = [_bytes_seq_wire(name) for name, _ in ovs]
        lens = override_lengths if override_lengths is not None else [len(name.encode()) for name, _ in ovs]
        vals = override_values if override_values is not None else [v for _, v in ovs]
        cnt = override_count if override_count is not None else len(ovs)
        slen = schema_length if schema_length is not None else len(schema.encode())
        return [
            _bytes_seq_wire(schema),
            _u64_wire(slen),
            _bool_wire(has_host_grants),
            _u64_wire(effect_policy),
            _u64_wire(step_budget),
            _bool_wire(has_call_depth),
            _u64_wire(call_depth),
            _u64_wire(cnt),
            _seq_wire(dims),
            _u64_seq_wire(lens),
            _u64_seq_wire(vals),
            _u64_wire(workload_profile),
        ]

    return [
        # 1. Standard 10M-cell workload profile (default call_depth=1024)
        ("standard_10m_defaults", make_args("0.1", step_budget=8_000_000, workload_profile=0)),
        # 2. Standard 10M-cell with explicit call_depth budget
        ("standard_explicit_call_depth", make_args("0.1", step_budget=8_000_000, has_call_depth=True, call_depth=7, workload_profile=0)),
        # 3. Compiler 30M-cell workload profile
        ("compiler_30m_defaults", make_args("0.1", step_budget=100_000, workload_profile=1)),
        # 4. Tightening-only overrides across all 5 dimensions (standard)
        (
            "tightening_all_5_dimensions",
            make_args(
                "0.1",
                step_budget=80_000,
                overrides=[
                    ("steps", 23),
                    ("call_depth", 9),
                    ("memory_cells", 321),
                    ("effects", 4),
                    ("iterations", 17),
                ],
                workload_profile=0,
            ),
        ),
        # 5. Looser overrides clamped to baseline across all 5 dimensions (standard)
        (
            "looser_overrides_clamped_standard",
            make_args(
                "0.1",
                step_budget=80_000,
                overrides=[
                    ("steps", 90_000),
                    ("call_depth", 2048),
                    ("memory_cells", 20_000_000),
                    ("effects", 2048),
                    ("iterations", 2_000_000),
                ],
                workload_profile=0,
            ),
        ),
        # 6. Compiler profile: looser 50M clamped to 30M; tighter 20M honored
        (
            "compiler_30m_looser_clamped",
            make_args("0.1", step_budget=100_000, overrides=[("memory_cells", 50_000_000)], workload_profile=1),
        ),
        (
            "compiler_30m_tighter_honored",
            make_args("0.1", step_budget=100_000, overrides=[("memory_cells", 20_000_000)], workload_profile=1),
        ),
        # 7. Duplicate resource dimension -> status 3
        (
            "duplicate_dimension_rejected",
            make_args("0.1", step_budget=100, overrides=[("steps", 2), ("steps", 1)], workload_profile=0),
        ),
        # 8. Unknown resource dimension -> status 3
        (
            "unknown_dimension_rejected",
            make_args("0.1", step_budget=100, overrides=[("unknown", 2)], workload_profile=0),
        ),
        # 9. Invalid workload profile (2) -> status 3
        (
            "invalid_workload_profile_2",
            make_args("0.1", step_budget=100, workload_profile=2),
        ),
        # 10. Malformed override sequences (count > 5, mismatched lengths/values) -> status 3
        (
            "malformed_override_count_mismatch",
            make_args("0.1", step_budget=100, overrides=[("steps", 10)], override_count=2),
        ),
        (
            "malformed_override_values_mismatch",
            make_args("0.1", step_budget=100, overrides=[("steps", 10)], override_values=[]),
        ),
        (
            "malformed_override_count_gt_5",
            make_args("0.1", step_budget=100, overrides=[], override_count=6),
        ),
        # 11. Unsupported request schema -> status 1 (takes precedence over grants/policy/overrides)
        (
            "unsupported_schema_precedence",
            make_args(
                "0.2",
                has_host_grants=True,
                effect_policy=2,
                step_budget=50,
                overrides=[("unrecognized", 1)],
                workload_profile=2,
            ),
        ),
        # 12. Unsupported policy combinations (host_grants=true, effect_policy!=0) -> status 2
        (
            "host_grants_rejected",
            make_args("0.1", has_host_grants=True, effect_policy=0, step_budget=50),
        ),
        (
            "effect_policy_nonzero_rejected",
            make_args("0.1", has_host_grants=False, effect_policy=1, step_budget=50, overrides=[("unrecognized", 1)]),
        ),
    ]


def build_extra_policy_entrypoint_cases() -> dict[str, list[tuple[str, list[dict]]]]:
    """Additional public policy entrypoints required by the VM's embedded artifact contract."""
    return {
        "classify_artifact_schema": [
            ("valid_artifact_schema", [_bytes_seq_wire("mncs.vm.artifact/1"), _u64_wire(18)]),
            ("invalid_artifact_schema", [_bytes_seq_wire("mncs.vm.artifact/2"), _u64_wire(18)]),
            ("short_length_mismatch", [_bytes_seq_wire("mncs.vm.artifact/1"), _u64_wire(17)]),
        ],
        "classify_vm_contract": [
            ("valid_vm_contract", [_bytes_seq_wire("mncs.vm/0.1"), _u64_wire(11)]),
            ("invalid_vm_contract", [_bytes_seq_wire("mncs.vm/0.2"), _u64_wire(11)]),
        ],
        "classify_ssa_schema": [
            ("valid_ssa_05", [_bytes_seq_wire("0.5"), _u64_wire(3)]),
            ("valid_ssa_06", [_bytes_seq_wire("0.6"), _u64_wire(3)]),
            ("invalid_ssa_04", [_bytes_seq_wire("0.4"), _u64_wire(3)]),
        ],
        "classify_bound_dimensions": [
            (
                "all_valid_5_dims",
                [
                    _seq_wire([_bytes_seq_wire(d) for d in ("steps", "call_depth", "memory_cells", "effects", "iterations")]),
                    _u64_seq_wire([5, 10, 12, 7, 10]),
                    _u64_wire(5),
                ],
            ),
            (
                "unsupported_dim_at_index_1",
                [
                    _seq_wire([_bytes_seq_wire("steps"), _bytes_seq_wire("bogus")]),
                    _u64_seq_wire([5, 5]),
                    _u64_wire(2),
                ],
            ),
            (
                "inconsistent_count",
                [
                    _seq_wire([_bytes_seq_wire("steps")]),
                    _u64_seq_wire([5]),
                    _u64_wire(2),
                ],
            ),
        ],
        "merge_runtime_envelope": [
            (
                "declared_and_tighter_override",
                [
                    _u64_wire(2),
                    _seq_wire([_bytes_seq_wire("steps"), _bytes_seq_wire("memory_cells")]),
                    _u64_seq_wire([5, 12]),
                    _u64_seq_wire([1000, 5000]),
                    _u64_wire(2),
                    _seq_wire([_bytes_seq_wire("steps"), _bytes_seq_wire("effects")]),
                    _u64_seq_wire([5, 7]),
                    _u64_seq_wire([400, 99]),
                ],
            ),
            (
                "duplicate_declared_rejected",
                [
                    _u64_wire(2),
                    _seq_wire([_bytes_seq_wire("steps"), _bytes_seq_wire("steps")]),
                    _u64_seq_wire([5, 5]),
                    _u64_seq_wire([1000, 500]),
                    _u64_wire(0),
                    _seq_wire([]),
                    _u64_seq_wire([]),
                    _u64_seq_wire([]),
                ],
            ),
            (
                "unsupported_override_dim",
                [
                    _u64_wire(0),
                    _seq_wire([]),
                    _u64_seq_wire([]),
                    _u64_seq_wire([]),
                    _u64_wire(1),
                    _seq_wire([_bytes_seq_wire("weird")]),
                    _u64_seq_wire([5]),
                    _u64_seq_wire([10]),
                ],
            ),
        ],
        "is_completed_outcome": [
            ("completed_true", [_bytes_seq_wire("completed"), _u64_wire(9)]),
            ("trap_false", [_bytes_seq_wire("trap"), _u64_wire(4)]),
            ("budget_exhausted_false", [_bytes_seq_wire("budget_exhausted"), _u64_wire(16)]),
        ],
        "resolve_call_policy": [
            (
                "concrete_by_id_found",
                [
                    _u64_wire(0), _bool_wire(False), _bool_wire(True), _u64_wire(3),
                    _bytes_seq_wire(""), _u64_wire(0),
                    _seq_wire([]), _u64_seq_wire([]), _u64_wire(0),
                ],
            ),
            (
                "generic_matching_candidate_1",
                [
                    _u64_wire(1), _bool_wire(True), _bool_wire(False), _u64_wire(0),
                    _bytes_seq_wire("nat:64"), _u64_wire(6),
                    _seq_wire([_bytes_seq_wire("nat:32"), _bytes_seq_wire("nat:64")]),
                    _u64_seq_wire([6, 6]), _u64_wire(2),
                ],
            ),
            (
                "generic_missing_type_args",
                [
                    _u64_wire(1), _bool_wire(False), _bool_wire(False), _u64_wire(0),
                    _bytes_seq_wire(""), _u64_wire(0),
                    _seq_wire([_bytes_seq_wire("nat:32")]),
                    _u64_seq_wire([6]), _u64_wire(1),
                ],
            ),
        ],
    }


def run_differential_corpus(
    *,
    module_name: str,
    function_name: str,
    cases: list[tuple[str, list[dict]]],
    generated_artifact_path: Path,
    embedded_artifact_path: Path,
    stage0_library_paths: list[Path],
    toolchain_identity_root: Path,
) -> dict:
    """Execute every case against generated artifact, locked Stage-0, and embedded VM artifact."""
    probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    probe_sha = compiler_diagnosis.file_sha256(probe_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    probe_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""

    emb_admit = BATCH._admit_artifact(embedded_artifact_path)
    assert emb_admit["ok"], emb_admit
    emb_sha = compiler_diagnosis.file_sha256(embedded_artifact_path)
    emb_id = emb_admit["output"]["artifact_id"]

    s0 = single_emit.Stage0ModuleOracle(
        module_name,
        stage0_library_paths,
        probe_bin=probe_bin,
        toolchain_identity_root=toolchain_identity_root,
    )
    vm_gen = single_emit.FreshVmSession(generated_artifact_path)
    vm_emb = single_emit.FreshVmSession(embedded_artifact_path)
    case_results = []
    all_passed = True
    try:
        for case_name, args in cases:
            r_gen = vm_gen.call(module_name, function_name, args)
            r_emb = vm_emb.call(module_name, function_name, args)
            r_s0 = s0.call(function_name, args)

            gen_ok = r_gen["outcome"]["kind"] == "completed"
            emb_ok = r_emb["outcome"]["kind"] == "completed"
            s0_ok = r_s0.get("status") == "returned"
            if not (gen_ok and emb_ok and s0_ok):
                all_passed = False
                case_results.append({
                    "case": case_name,
                    "gen_outcome": r_gen["outcome"]["kind"],
                    "emb_outcome": r_emb["outcome"]["kind"],
                    "stage0_status": r_s0.get("status"),
                    "matches_locked_stage0": False,
                    "matches_embedded_artifact": False,
                })
                continue

            sig_gen = _wire_record_signature(r_gen["execution"]["returned"][0])
            sig_emb = _wire_record_signature(r_emb["execution"]["returned"][0])
            sig_s0 = _wire_record_signature(r_s0["returned"][0])

            match_s0 = sig_gen == sig_s0
            match_emb = sig_gen == sig_emb
            if not (match_s0 and match_emb):
                all_passed = False
            case_results.append({
                "case": case_name,
                "type_identity": sig_gen["type_identity"],
                "matches_locked_stage0": match_s0,
                "matches_embedded_artifact": match_emb,
                "steps": r_gen["record"]["usage"]["steps"],
                "max_memory_cells": r_gen["record"]["usage"]["max_memory_cells"],
                "value": sig_gen.get("fields") if sig_gen["kind"] == "record" else sig_gen.get("value"),
                "stage0_mismatch": None if match_s0 else {"generated": sig_gen, "stage0": sig_s0},
                "embedded_mismatch": None if match_emb else {"generated": sig_gen, "embedded": sig_emb},
            })
    finally:
        s0.close()
        vm_gen.close()
        vm_emb.close()

    return {
        "all_cases_passed": all_passed,
        "cases_passed": sum(
            1 for c in case_results if c.get("matches_locked_stage0") and c.get("matches_embedded_artifact")
        ),
        "total_cases": len(case_results),
        "expected_cases": len(cases),
        "locked_stage0_oracle": {
            "executable": str(probe_bin),
            "sha256": probe_sha,
            "revision": probe_rev,
            "mode": "Stage0ModuleOracle",
        },
        "embedded_vm_artifact": {
            "path": str(embedded_artifact_path),
            "sha256": emb_sha,
            "artifact_id": emb_id,
        },
        "vm_peak_rss_bytes": vm_gen.peak_rss_bytes,
        "vm_elapsed_seconds": round(vm_gen.elapsed_s, 4),
        "cases": case_results,
    }


if __name__ == "__main__":
    print("vm_production_parity module loaded; batch cases:", len(build_batch_summary_cases()), "policy cases:", len(build_request_policy_cases()))
