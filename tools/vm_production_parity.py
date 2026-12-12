#!/usr/bin/env python3
"""Phase 3 production parity harnesses for mncs-vm native MNCS components.

Compiles unchanged mncs-vm production sources through either:
- the verified self-hosted <4096,1024> successor compiler (default), or
- an explicitly attributed development candidate emitter (for validating
  compiler repairs before a full successor rebuild).

Seals each emitted executable IR using native_vm_artifact, admits it in a
fresh canonical mncs-vm, verifies tampered-artifact refusal and deterministic
emission, and compares complete return values and canonical type identities
against BOTH the independent locked Stage-0 oracle (6a3f6907) and the
existing embedded VM artifact.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import compiler_diagnosis  # noqa: E402
import native_vm_artifact  # noqa: E402
import run_family_campaign as fam  # noqa: E402
import test_native_decl_vm_emit as decl_vm  # noqa: E402
import test_native_vm_emit as single_emit  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402

SEM = decl_vm.sem
BATCH = decl_vm.batch

U64_MAX = (1 << 64) - 1

BATCH_SUMMARY_FIELDS = (
    "calls",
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
    "steps_total",
    "steps_max",
    "memory_cells_max",
    "effects_total",
    "call_depth_max",
    "unrecognized_outcomes",
    "overflowed",
    "valid",
)

POLICY_STATE_FIELDS = (
    "status",
    "steps",
    "call_depth",
    "memory_cells",
    "effects",
    "iterations",
    "seen_steps",
    "seen_call_depth",
    "seen_memory_cells",
    "seen_effects",
    "seen_iterations",
)

ENVELOPE_MERGE_FIELDS = (
    "status",
    "steps",
    "call_depth",
    "memory_cells",
    "effects",
    "iterations",
    "seen_steps",
    "seen_call_depth",
    "seen_memory_cells",
    "seen_effects",
    "seen_iterations",
    "seen_override_steps",
    "seen_override_call_depth",
    "seen_override_memory_cells",
    "seen_override_effects",
    "seen_override_iterations",
)

BOUND_DECISION_FIELDS = ("status", "index")
CALL_DECISION_FIELDS = ("status", "index")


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


def _emit_via_hosted_compiler(
    compiler_artifact_path: Path,
    srcs: list[tuple[str, Path, bytes]],
    target_idx: int,
    target_callable: str,
) -> dict:
    args = hosted._build_project_args(srcs, target_idx, stride=1024) + [
        hosted._semantic_id_wire_value(target_callable),
    ]
    res, rss, elapsed = hosted._run_vm_one_shot(
        compiler_artifact_path,
        hosted.VM_EMIT_4096_CALLER_MODULE,
        hosted.VM_EMIT_4096_CALLER_FN,
        args,
        step_budget=500_000_000,
        max_memory_cells=30_000_000,
        workload_profile="compiler",
    )
    outcome = res.get("outcome", {}).get("kind")
    usage = res.get("record", {}).get("usage", {})
    wire_sha = None
    emitted = None
    if outcome == "completed":
        ret_wire = res["record"]["returned"][0]
        wire_sha = hashlib.sha256(
            json.dumps(ret_wire, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        emitted = hosted._decode_vm_batch_value(ret_wire)
    return {
        "outcome": outcome,
        "steps": usage.get("steps"),
        "max_memory_cells": usage.get("max_memory_cells"),
        "peak_rss_bytes": rss,
        "elapsed_seconds": round(elapsed, 4),
        "wire_sha256": wire_sha,
        "emitted": emitted,
    }


def _emit_via_candidate_cranelift(
    worktree_root: Path,
    std_repo: Path,
    srcs: list[tuple[str, Path, bytes]],
    target_idx: int,
    target_callable: str,
) -> dict:
    """Validate compiler repairs through the Cranelift candidate emitter before a full rebuild."""
    targs = [SEM.nat_arg(64), SEM.nat_arg(1024)]
    env = dict(os.environ)
    env["MNCS_PROBE_BACKEND"] = "cranelift"
    env.pop("MNCS_PROBE_COMPACT_RESPONSE", None)
    env["MNCS_LIBRARY_PATH"] = f"{worktree_root / 'src'}:{std_repo / 'library'}"
    env["MNCS_PROBE_MODULES"] = ""
    env["MNCS_PROBE_LIBRARY_MODULES"] = decl_vm.EMITTER
    env["MNCS_PROBE_EXECUTION_MODULES"] = decl_vm.EMITTER
    env["MNCS_PROBE_GENERIC_SEEDS"] = json.dumps([
        {"module": decl_vm.EMITTER, "function": "compile_and_emit_project_vm_callable", "type_arguments": targs}
    ])
    env["MNCS_PROBE_CACHE_DIR"] = str(single_emit.CACHE_DIR)
    env["MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES"] = str(single_emit.MAX_AS_BYTES)
    env["MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT"] = str(worktree_root)

    t0 = time.monotonic()
    proc = subprocess.Popen(
        [str(single_emit.STAGE0_ORACLE_PROBE_BIN)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        cwd=worktree_root,
        env=env,
    )
    try:
        args = hosted._build_project_args(srcs, target_idx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        req = {
            "schema_version": "0.1",
            "target": {"module": decl_vm.EMITTER, "function": "compile_and_emit_project_vm_callable"},
            "arguments": args,
            "type_arguments": targs,
            "step_budget": 8_000_000,
        }
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(req) + "\n")
        proc.stdin.flush()
        reply = json.loads(proc.stdout.readline())
        elapsed = time.monotonic() - t0
        ok_status = reply.get("status") == "returned"
        wire_sha = None
        emitted = None
        if ok_status:
            ret_wire = reply["returned"][0]
            wire_sha = hashlib.sha256(
                json.dumps(ret_wire, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            emitted = SEM.decode(ret_wire)
        return {
            "outcome": "completed" if ok_status else str(reply.get("status")),
            "steps": reply.get("steps"),
            "max_memory_cells": None,
            "peak_rss_bytes": None,
            "elapsed_seconds": round(elapsed, 4),
            "wire_sha256": wire_sha,
            "emitted": emitted,
        }
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=60)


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


def run_batch_summary_parity(
    *,
    compiler_artifact_path: Path,
    compiler_info: dict,
    custody_dir: Path,
    check_determinism: bool = True,
) -> dict:
    """Compile and independently verify mncs-vm batch_summary::summarize_chunk."""
    ws = fam.resolve_workspace_root(ROOT)
    vm_repo = fam.resolve_workspace_repository(ws, "mncs-vm")
    src_path = vm_repo / "native/mncs/vm/batch_summary.mncs"
    emb_path = vm_repo / "native/mncs/vm/batch_summary.artifact.json"
    raw = src_path.read_bytes()
    srcs = [("00_batch_summary.mncs", src_path, raw)]
    target_callable = "mncs:0.2:function:mncs.vm.batch_summary.v1::summarize_chunk"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_rev = lock["revision"]

    run1 = _emit_via_hosted_compiler(compiler_artifact_path, srcs, 0, target_callable)
    emitted1 = run1["emitted"]
    assert run1["outcome"] == "completed" and emitted1 and emitted1["ok"], (
        run1["outcome"], BATCH._emit_detail_summary(emitted1) if emitted1 else None
    )

    digests = [("00_batch_summary.mncs", hashlib.sha256(raw).hexdigest())]
    art1 = native_vm_artifact.package_native_vm_artifact(
        emitted1,
        raw,
        allow_multi_module=False,
        closure_source_digests=digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=compiler_info["emitter_source_sha256"],
        compiler_revision=compiler_info["origin_compiler_revision"],
        stage0_revision=stage0_rev,
    )
    custody_dir.mkdir(parents=True, exist_ok=True)
    art_path = custody_dir / "vm_batch_summary_summarize_chunk.artifact.json"
    art_bytes1 = json.dumps(art1, sort_keys=True, separators=(",", ":")).encode("utf-8")
    art_path.write_bytes(art_bytes1)
    art_sha1 = hashlib.sha256(art_bytes1).hexdigest()

    admit = BATCH._admit_artifact(art_path)
    tampered_refused = _check_tampered_refusal(art_path)

    cases = build_batch_summary_cases()
    diff = run_differential_corpus(
        module_name="mncs.vm.batch_summary.v1",
        function_name="summarize_chunk",
        cases=cases,
        generated_artifact_path=art_path,
        embedded_artifact_path=emb_path,
        stage0_library_paths=[vm_repo / "native/mncs"],
        toolchain_identity_root=vm_repo,
    )

    determinism = None
    if check_determinism:
        run2 = _emit_via_hosted_compiler(compiler_artifact_path, srcs, 0, target_callable)
        emitted2 = run2["emitted"]
        assert run2["outcome"] == "completed" and emitted2 and emitted2["ok"], run2["outcome"]
        art2 = native_vm_artifact.package_native_vm_artifact(
            emitted2,
            raw,
            allow_multi_module=False,
            closure_source_digests=digests,
            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
            emitter_source_sha256=compiler_info["emitter_source_sha256"],
            compiler_revision=compiler_info["origin_compiler_revision"],
            stage0_revision=stage0_rev,
        )
        art_bytes2 = json.dumps(art2, sort_keys=True, separators=(",", ":")).encode("utf-8")
        art_sha2 = hashlib.sha256(art_bytes2).hexdigest()
        determinism = {
            "wire_equal": run1["wire_sha256"] == run2["wire_sha256"],
            "sealed_bytes_equal": art_bytes1 == art_bytes2,
            "run1_wire_sha256": run1["wire_sha256"],
            "run2_wire_sha256": run2["wire_sha256"],
            "run1_sealed_sha256": art_sha1,
            "run2_sealed_sha256": art_sha2,
            "run2_steps": run2["steps"],
            "run2_max_memory_cells": run2["max_memory_cells"],
            "run2_peak_rss_bytes": run2["peak_rss_bytes"],
            "run2_elapsed_seconds": run2["elapsed_seconds"],
        }

    return {
        "target": "vm-batch-summary",
        "module": "mncs.vm.batch_summary.v1",
        "callable": target_callable,
        "source_path": str(src_path),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "compiler_run": {
            "vm_outcome": run1["outcome"],
            "steps": run1["steps"],
            "max_memory_cells": run1["max_memory_cells"],
            "peak_rss_bytes": run1["peak_rss_bytes"],
            "elapsed_seconds": run1["elapsed_seconds"],
            "wire_sha256": run1["wire_sha256"],
            "function_count": emitted1["function_count"],
            "record_type_count": emitted1["record_type_count"],
            "block_count": emitted1["block_count"],
            "instruction_count": emitted1["instruction_count"],
        },
        "generated_artifact": {
            "path": str(art_path),
            "artifact_id": art1["artifact_id"],
            "artifact_sha256": art_sha1,
            "artifact_bytes": len(art_bytes1),
            "admitted": bool(admit["ok"]),
            "tampered_refused": tampered_refused,
        },
        "determinism": determinism,
        "differential": diff,
    }


def run_request_policy_candidate_parity(
    *,
    worktree_root: Path,
    custody_dir: Path,
    include_extra_entrypoints: bool = True,
    check_determinism: bool = True,
) -> dict:
    """Validate corrected decl.mncs on request_policy.mncs through candidate emitter."""
    ws = fam.resolve_workspace_root(worktree_root)
    vm_repo = fam.resolve_workspace_repository(ws, "mncs-vm")
    std_repo = fam.resolve_workspace_repository(ws, "mncs-stdlib")

    srcs = [
        ("00_bytes.mncs", std_repo / "library/core/bytes.mncs", (std_repo / "library/core/bytes.mncs").read_bytes()),
        ("01_text_scan.mncs", std_repo / "library/std/text_scan.mncs", (std_repo / "library/std/text_scan.mncs").read_bytes()),
        ("02_request_policy.mncs", vm_repo / "native/mncs/vm/request_policy.mncs", (vm_repo / "native/mncs/vm/request_policy.mncs").read_bytes()),
    ]
    emb_path = vm_repo / "native/mncs/vm/request_policy.artifact.json"
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_rev = lock["revision"]
    emitter_sha = compiler_diagnosis.file_sha256(worktree_root / "src/compiler/vm_emit.mncs")
    decl_sha = compiler_diagnosis.file_sha256(worktree_root / "src/compiler/decl.mncs")
    digests = [(sid, hashlib.sha256(raw).hexdigest()) for sid, _, raw in srcs]

    entrypoint_corpora: dict[str, list[tuple[str, list[dict]]]] = {
        "resolve_request_policy_for_workload": build_request_policy_cases(),
    }
    if include_extra_entrypoints:
        entrypoint_corpora.update(build_extra_policy_entrypoint_cases())

    custody_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {}
    for fn_name, cases in entrypoint_corpora.items():
        callable_id = f"mncs:0.2:function:mncs.vm.request_policy.v1::{fn_name}"
        run1 = _emit_via_candidate_cranelift(worktree_root, std_repo, srcs, 2, callable_id)
        emitted1 = run1["emitted"]
        if not (run1["outcome"] == "completed" and emitted1 and emitted1["ok"]):
            results[fn_name] = {
                "callable": callable_id,
                "emitted_ok": False,
                "outcome": run1["outcome"],
                "detail": BATCH._emit_detail_summary(emitted1) if emitted1 else None,
            }
            continue
        art1 = native_vm_artifact.package_native_vm_artifact(
            emitted1,
            srcs[2][2],
            allow_multi_module=True,
            closure_source_digests=digests,
            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<64,1024>",
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
            emitter_source_sha256=emitter_sha,
            compiler_revision=BATCH.single_emit._git_head(worktree_root),
            stage0_revision=stage0_rev,
        )
        art_path = custody_dir / f"vm_request_policy_{fn_name}.artifact.json"
        art_bytes1 = json.dumps(art1, sort_keys=True, separators=(",", ":")).encode("utf-8")
        art_path.write_bytes(art_bytes1)
        art_sha1 = hashlib.sha256(art_bytes1).hexdigest()
        admit = BATCH._admit_artifact(art_path)
        tampered_refused = _check_tampered_refusal(art_path)

        diff = run_differential_corpus(
            module_name="mncs.vm.request_policy.v1",
            function_name=fn_name,
            cases=cases,
            generated_artifact_path=art_path,
            embedded_artifact_path=emb_path,
            stage0_library_paths=[vm_repo / "native/mncs", std_repo / "library"],
            toolchain_identity_root=vm_repo,
        )

        det = None
        if check_determinism and fn_name == "resolve_request_policy_for_workload":
            run2 = _emit_via_candidate_cranelift(worktree_root, std_repo, srcs, 2, callable_id)
            emitted2 = run2["emitted"]
            art2 = native_vm_artifact.package_native_vm_artifact(
                emitted2,
                srcs[2][2],
                allow_multi_module=True,
                closure_source_digests=digests,
                producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<64,1024>",
                ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
                emitter_source_sha256=emitter_sha,
                compiler_revision=BATCH.single_emit._git_head(worktree_root),
                stage0_revision=stage0_rev,
            )
            art_bytes2 = json.dumps(art2, sort_keys=True, separators=(",", ":")).encode("utf-8")
            det = {
                "wire_equal": run1["wire_sha256"] == run2["wire_sha256"],
                "sealed_bytes_equal": art_bytes1 == art_bytes2,
                "run1_sealed_sha256": art_sha1,
                "run2_sealed_sha256": hashlib.sha256(art_bytes2).hexdigest(),
            }

        results[fn_name] = {
            "callable": callable_id,
            "emitted_ok": True,
            "elapsed_seconds": run1["elapsed_seconds"],
            "function_count": emitted1["function_count"],
            "record_type_count": emitted1["record_type_count"],
            "block_count": emitted1["block_count"],
            "instruction_count": emitted1["instruction_count"],
            "generated_artifact": {
                "path": str(art_path),
                "artifact_id": art1["artifact_id"],
                "artifact_sha256": art_sha1,
                "artifact_bytes": len(art_bytes1),
                "admitted": bool(admit["ok"]),
                "tampered_refused": tampered_refused,
            },
            "determinism": det,
            "differential": diff,
        }

    return {
        "target": "vm-request-policy",
        "compiler_role": "corrected_source_candidate_emitter_not_verified_successor",
        "decl_source_sha256": decl_sha,
        "emitter_source_sha256": emitter_sha,
        "sources": [
            {"source_id": sid, "path": str(p), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
            for sid, p, raw in srcs
        ],
        "entrypoints": results,
    }


if __name__ == "__main__":
    print("vm_production_parity module loaded; batch cases:", len(build_batch_summary_cases()), "policy cases:", len(build_request_policy_cases()))
