#!/usr/bin/env python3
"""Phase 3 production parity harness for the machine-native MNCS CLI (mncs-cli).

Compiles unchanged mncs-cli production modules (with their authoritative
mncs-stdlib closure: mncs.std.text_view.v1 and mncs.std.application.v1),
seals the emitted executable IR via native_vm_artifact, admits it in a fresh
canonical mncs-vm, verifies deterministic emission and tampered-artifact
refusal, and compares complete return values (including CommandExit,
has_outcome, Outcome, ExitClass, exit_code, exact stdout/stderr bytes, and
canonical type identities) against the independent locked Stage-0 oracle
(6a3f6907).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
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
import test_project as project  # noqa: E402
import test_vm_hosted_vm_emit as hosted  # noqa: E402
import vm_production_parity as vm_prod  # noqa: E402

SEM = decl_vm.sem
BATCH = decl_vm.batch


def build_cli_closure_sources(ws: Path) -> list[tuple[str, Path, bytes]]:
    cli_repo = fam.resolve_workspace_repository(ws, "mncs-cli")
    std_repo = fam.resolve_workspace_repository(ws, "mncs-stdlib")
    return [
        ("00_text_view.mncs", std_repo / "library/std/text_view.mncs", (std_repo / "library/std/text_view.mncs").read_bytes()),
        ("01_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
        ("02_token.mncs", cli_repo / "src/cli/token.mncs", (cli_repo / "src/cli/token.mncs").read_bytes()),
        ("03_schema.mncs", cli_repo / "src/cli/schema.mncs", (cli_repo / "src/cli/schema.mncs").read_bytes()),
        ("04_parse.mncs", cli_repo / "src/cli/parse.mncs", (cli_repo / "src/cli/parse.mncs").read_bytes()),
        ("05_render.mncs", cli_repo / "src/cli/render.mncs", (cli_repo / "src/cli/render.mncs").read_bytes()),
        ("06_outcome.mncs", cli_repo / "src/cli/outcome.mncs", (cli_repo / "src/cli/outcome.mncs").read_bytes()),
        ("07_app.mncs", cli_repo / "src/cli/app.mncs", (cli_repo / "src/cli/app.mncs").read_bytes()),
    ]


def _deep_wire_signature(wire_val: Any) -> Any:
    """Canonical recursive value + type_identity projection for CommandExit et al."""
    if not isinstance(wire_val, dict):
        return wire_val
    if "record" in wire_val:
        rec = wire_val["record"]
        raw_fields = rec["fields"]
        items = (
            list(raw_fields.items())
            if isinstance(raw_fields, dict)
            else [(f["name"], f["value"]) if isinstance(f, dict) else (f[0], f[1]) for f in raw_fields]
        )
        return {
            "kind": "record",
            "type_identity": rec["type_identity"],
            "fields": {fname: _deep_wire_signature(fval) for fname, fval in items},
        }
    if "finite" in wire_val:
        fin = wire_val["finite"]
        return {
            "kind": "finite",
            "type_identity": fin["type_identity"],
            "variant_identity": fin.get("variant_identity"),
            "discriminant": fin["discriminant"],
        }
    if "sequence" in wire_val:
        vals = wire_val["sequence"]["values"]
        if vals and isinstance(vals[0], dict) and "byte" in vals[0]:
            return {
                "kind": "bytes",
                "len": len(vals),
                "bytes": [v["byte"]["value"] for v in vals],
            }
        return {
            "kind": "sequence",
            "values": [_deep_wire_signature(v) for v in vals],
        }
    if "float" in wire_val:
        return {
            "kind": "float",
            "type_identity": hosted.scalar_type_identity(wire_val),
            "bits": int(wire_val["float"]["bits"]),
        }
    return {
        "kind": "scalar",
        "type_identity": hosted.scalar_type_identity(wire_val),
        "value": SEM.decode(wire_val),
    }


def _token_wire(token_tid: str, raw: bytes, *, truncated: bool = False) -> dict:
    """Construct a wire Token record matching mncs.cli.token.v1::Token."""
    if len(raw) > 64:
        take = 64
        truncated = True
    else:
        take = len(raw)
    padded = list(raw[:take]) + [0] * (64 - take)
    return {
        "record": {
            "type_identity": token_tid,
            "name": "Token",
            "fields": [
                ["bytes", vm_prod._seq_wire([vm_prod._byte_wire(b) for b in padded])],
                ["len", vm_prod._u64_wire(take)],
                ["truncated", vm_prod._bool_wire(truncated)],
            ],
        }
    }


def _argv_wire(token_tid: str, words: list[bytes], argv_count: int | None = None) -> list[dict]:
    empty = _token_wire(token_tid, b"")
    toks = [_token_wire(token_tid, w) for w in words[:8]]
    while len(toks) < 8:
        toks.append(empty)
    cnt = len(words) if argv_count is None else argv_count
    return [vm_prod._seq_wire(toks), vm_prod._u64_wire(cnt)]


def build_cli_dispatch_cases(token_tid: str) -> list[tuple[str, list[dict]]]:
    """All 21 native CLI scenarios from tests/native/cliapp.mncs + argv_count>8 boundary."""
    return [
        # 5001: bare invocation (0 args)
        ("bare_invocation_lists_commands", _argv_wire(token_tid, [], 0)),
        # 5002: prog only (1 arg)
        ("prog_only_lists_commands", _argv_wire(token_tid, [b"mncs"], 1)),
        # 5003: unknown command -> usage (64)
        ("unknown_command_is_usage", _argv_wire(token_tid, [b"mncs", b"bogus"], 2)),
        # 5004: truncated command (>64 bytes) -> usage (64)
        ("truncated_command_is_usage", _argv_wire(token_tid, [b"mncs", b"-" * 100], 2)),
        # 5005: help --command verdict
        ("help_for_command", _argv_wire(token_tid, [b"mncs", b"help", b"--command", b"verdict"], 4)),
        # 5006: help --command zzz -> usage (64)
        ("help_unknown_command", _argv_wire(token_tid, [b"mncs", b"help", b"--command", b"zzz"], 4)),
        # 5007: commands
        ("commands_lists_index", _argv_wire(token_tid, [b"mncs", b"commands"], 2)),
        # 5008: version
        ("version_contract", _argv_wire(token_tid, [b"mncs", b"version"], 2)),
        # 5009: schema --command version
        ("schema_for_version", _argv_wire(token_tid, [b"mncs", b"schema", b"--command", b"version"], 4)),
        # 5010: schema (missing --command)
        ("schema_missing_command", _argv_wire(token_tid, [b"mncs", b"schema"], 2)),
        # 5011: verdict --outcome pass -> exit 0
        ("verdict_pass_maps_zero", _argv_wire(token_tid, [b"mncs", b"verdict", b"--outcome", b"pass"], 4)),
        # 5012: verdict --outcome fail -> exit 1
        ("verdict_fail_maps_one", _argv_wire(token_tid, [b"mncs", b"verdict", b"--outcome", b"fail"], 4)),
        # 5013: verdict --outcome unknown -> exit 2
        ("verdict_unknown_maps_two", _argv_wire(token_tid, [b"mncs", b"verdict", b"--outcome", b"unknown"], 4)),
        # 5014: verdict --outcome bogus -> usage 64
        ("verdict_bad_word_is_usage", _argv_wire(token_tid, [b"mncs", b"verdict", b"--outcome", b"bogus"], 4)),
        # 5015: verdict (missing --outcome) -> usage 64
        ("verdict_missing_outcome", _argv_wire(token_tid, [b"mncs", b"verdict"], 2)),
        # 5016: forge --action start --target w1 -> delegated UNKNOWN (2)
        ("forge_delegates_unknown", _argv_wire(token_tid, [b"mncs", b"forge", b"--action", b"start", b"--target", b"w1"], 6)),
        # 5017: forge (missing --action) -> usage 64
        ("forge_missing_action", _argv_wire(token_tid, [b"mncs", b"forge"], 2)),
        # 5018: test --action run -> delegated UNKNOWN (2)
        ("test_delegates", _argv_wire(token_tid, [b"mncs", b"test", b"--action", b"run"], 4)),
        # 5019: debug --action show -> delegated UNKNOWN (2)
        ("debug_delegates", _argv_wire(token_tid, [b"mncs", b"debug", b"--action", b"show"], 4)),
        # 5020: doctor --action check -> delegated UNKNOWN (2)
        ("doctor_delegates", _argv_wire(token_tid, [b"mncs", b"doctor", b"--action", b"check"], 4)),
        # 5021: version --bogus -> usage 64
        ("version_rejects_unknown_option", _argv_wire(token_tid, [b"mncs", b"version", b"--bogus"], 3)),
        # Boundary: argv_count > 8 -> usage 64
        ("argv_count_exceeds_capacity_8", _argv_wire(token_tid, [b"mncs", b"version"], 9)),
    ]


def _extract_command_exit_summary(sig: dict) -> dict:
    """Compact human-readable projection of a CommandExit signature."""
    fields = sig["fields"]
    exit_fields = fields["exit"]["fields"]
    stdout_bytes = bytes(exit_fields["stdout"]["bytes"]).rstrip(b"\x00")
    stderr_bytes = bytes(exit_fields["stderr"]["bytes"]).rstrip(b"\x00")
    return {
        "has_outcome": fields["has_outcome"]["value"],
        "outcome_disc": fields["outcome"]["discriminant"],
        "class_disc": fields["class"]["discriminant"],
        "exit_code": exit_fields["exit_code"]["value"],
        "stdout_len": len(stdout_bytes),
        "stdout_preview": stdout_bytes[:80].decode("utf-8", errors="replace"),
        "stderr_len": len(stderr_bytes),
        "stderr_preview": stderr_bytes[:80].decode("utf-8", errors="replace"),
    }


def run_cli_dispatch_differential(
    *,
    generated_artifact_path: Path,
    cli_repo: Path,
    std_repo: Path,
    token_tid: str,
) -> dict:
    """Execute all 22 CLI dispatch cases in fresh canonical VM vs locked Stage-0."""
    probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    probe_sha = compiler_diagnosis.file_sha256(probe_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    probe_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""

    cases = build_cli_dispatch_cases(token_tid)
    s0 = single_emit.Stage0ModuleOracle(
        "mncs.cli.app.v1",
        [cli_repo / "src", std_repo / "library"],
        probe_bin=probe_bin,
        toolchain_identity_root=cli_repo,
    )
    vm_gen = single_emit.FreshVmSession(generated_artifact_path)
    results = []
    all_passed = True
    try:
        for case_name, args in cases:
            r_gen = vm_gen.call("mncs.cli.app.v1", "dispatch", args)
            r_s0 = s0.call("dispatch", args)

            gen_ok = r_gen["outcome"]["kind"] == "completed"
            s0_ok = r_s0.get("status") == "returned"
            if not (gen_ok and s0_ok):
                all_passed = False
                results.append({
                    "case": case_name,
                    "gen_outcome": r_gen["outcome"]["kind"],
                    "stage0_status": r_s0.get("status"),
                    "matches_locked_stage0": False,
                })
                continue

            sig_gen = _deep_wire_signature(r_gen["execution"]["returned"][0])
            sig_s0 = _deep_wire_signature(r_s0["returned"][0])
            matched = sig_gen == sig_s0
            if not matched:
                all_passed = False
            results.append({
                "case": case_name,
                "type_identity": sig_gen["type_identity"],
                "matches_locked_stage0": matched,
                "steps": r_gen["record"]["usage"]["steps"],
                "max_memory_cells": r_gen["record"]["usage"]["max_memory_cells"],
                "summary": _extract_command_exit_summary(sig_gen),
                "mismatch": None if matched else {"generated": sig_gen, "stage0": sig_s0},
            })
    finally:
        s0.close()
        vm_gen.close()

    return {
        "all_cases_passed": all_passed,
        "cases_passed": sum(1 for r in results if r.get("matches_locked_stage0")),
        "total_cases": len(results),
        "expected_cases": len(cases),
        "locked_stage0_oracle": {
            "executable": str(probe_bin),
            "sha256": probe_sha,
            "revision": probe_rev,
            "mode": "Stage0ModuleOracle",
        },
        "vm_peak_rss_bytes": vm_gen.peak_rss_bytes,
        "vm_elapsed_seconds": round(vm_gen.elapsed_s, 4),
        "cases": results,
    }


def _emit_cli_via_candidate_cranelift(
    worktree_root: Path,
    std_repo: Path,
    srcs: list[tuple[str, Path, bytes]],
    target_idx: int,
    target_callable: str,
    *,
    max_pages: int = 128,
) -> dict:
    targs = [SEM.nat_arg(max_pages), SEM.nat_arg(1024)]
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
            "elapsed_seconds": round(elapsed, 4),
            "wire_sha256": wire_sha,
            "emitted": emitted,
        }
    finally:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=60)


def run_cli_candidate_parity(
    *,
    worktree_root: Path,
    custody_dir: Path,
    token_tid: str,
    check_determinism: bool = True,
) -> dict:
    """Compile and independently verify mncs.cli.app.v1::dispatch via corrected candidate."""
    ws = fam.resolve_workspace_root(worktree_root)
    cli_repo = fam.resolve_workspace_repository(ws, "mncs-cli")
    std_repo = fam.resolve_workspace_repository(ws, "mncs-stdlib")
    srcs = build_cli_closure_sources(ws)
    target_callable = "mncs:0.2:function:mncs.cli.app.v1::dispatch"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_rev = lock["revision"]
    emitter_sha = compiler_diagnosis.file_sha256(worktree_root / "src/compiler/vm_emit.mncs")
    decl_sha = compiler_diagnosis.file_sha256(worktree_root / "src/compiler/decl.mncs")
    ssa_sha = compiler_diagnosis.file_sha256(worktree_root / "src/compiler/ssa.mncs")
    digests = [(sid, hashlib.sha256(raw).hexdigest()) for sid, _, raw in srcs]

    run1 = _emit_cli_via_candidate_cranelift(worktree_root, std_repo, srcs, 7, target_callable)
    emitted1 = run1["emitted"]
    assert run1["outcome"] == "completed" and emitted1 and emitted1["ok"], (
        run1["outcome"], BATCH._emit_detail_summary(emitted1) if emitted1 else None
    )

    art1 = native_vm_artifact.package_native_vm_artifact(
        emitted1,
        srcs[7][2],
        allow_multi_module=True,
        closure_source_digests=digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<128,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_sha,
        compiler_revision=BATCH.single_emit._git_head(worktree_root),
        stage0_revision=stage0_rev,
    )
    custody_dir.mkdir(parents=True, exist_ok=True)
    art_path = custody_dir / "cli_app_dispatch.artifact.json"
    art_bytes1 = json.dumps(art1, sort_keys=True, separators=(",", ":")).encode("utf-8")
    art_path.write_bytes(art_bytes1)
    art_sha1 = hashlib.sha256(art_bytes1).hexdigest()
    admit = BATCH._admit_artifact(art_path)
    tampered_refused = vm_prod._check_tampered_refusal(art_path)

    diff = run_cli_dispatch_differential(
        generated_artifact_path=art_path,
        cli_repo=cli_repo,
        std_repo=std_repo,
        token_tid=token_tid,
    )

    det = None
    if check_determinism:
        run2 = _emit_cli_via_candidate_cranelift(worktree_root, std_repo, srcs, 7, target_callable)
        emitted2 = run2["emitted"]
        assert run2["outcome"] == "completed" and emitted2 and emitted2["ok"], run2["outcome"]
        art2 = native_vm_artifact.package_native_vm_artifact(
            emitted2,
            srcs[7][2],
            allow_multi_module=True,
            closure_source_digests=digests,
            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<128,1024>",
            ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
            emitter_source_sha256=emitter_sha,
            compiler_revision=BATCH.single_emit._git_head(worktree_root),
            stage0_revision=stage0_rev,
        )
        art_bytes2 = json.dumps(art2, sort_keys=True, separators=(",", ":")).encode("utf-8")
        det = {
            "wire_equal": run1["wire_sha256"] == run2["wire_sha256"],
            "sealed_bytes_equal": art_bytes1 == art_bytes2,
            "run1_wire_sha256": run1["wire_sha256"],
            "run2_wire_sha256": run2["wire_sha256"],
            "run1_sealed_sha256": art_sha1,
            "run2_sealed_sha256": hashlib.sha256(art_bytes2).hexdigest(),
        }

    return {
        "target": "cli-dispatch",
        "compiler_role": "corrected_source_candidate_emitter_not_verified_successor",
        "callable": target_callable,
        "compiler_source_hashes": {
            "decl.mncs": decl_sha,
            "ssa.mncs": ssa_sha,
            "vm_emit.mncs": emitter_sha,
        },
        "sources": [
            {
                "source_id": sid,
                "path": str(p),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "pages_1024": len(project.chunk(raw, 1024)),
            }
            for sid, p, raw in srcs
        ],
        "compiler_run": {
            "outcome": run1["outcome"],
            "elapsed_seconds": run1["elapsed_seconds"],
            "wire_sha256": run1["wire_sha256"],
            "function_count": emitted1["function_count"],
            "record_type_count": emitted1["record_type_count"],
            "finite_type_count": emitted1["finite_type_count"],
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
        "determinism": det,
        "differential": diff,
    }


def _padded_bytes_wire(raw: bytes, width: int) -> dict:
    take = min(len(raw), width)
    padded = list(raw[:take]) + [0] * (width - take)
    return vm_prod._seq_wire([vm_prod._byte_wire(b) for b in padded])


def _option_spec_wire(
    opt_tid: str,
    kind_tid: str,
    kind_vids: dict[int, str],
    name: bytes,
    kind_disc: int,
    required: bool,
) -> dict:
    return {
        "record": {
            "type_identity": opt_tid,
            "name": "OptionSpec",
            "fields": [
                ["name", _padded_bytes_wire(name, 32)],
                ["name_len", vm_prod._u64_wire(min(len(name), 32))],
                ["kind", {"finite": {"type_identity": kind_tid, "variant_identity": kind_vids[kind_disc], "discriminant": kind_disc}}],
                ["required", vm_prod._bool_wire(required)],
            ],
        }
    }


def _parse_spec_wire(spec_tid: str, opt_tid: str, kind_tid: str, kind_vids: dict[int, str]) -> dict:
    """Reference CommandSpec matching mncs-cli/tests/native/cliparse.mncs::parse_spec()."""
    empty_opt = _option_spec_wire(opt_tid, kind_tid, kind_vids, b"", 0, False)
    opts = [
        _option_spec_wire(opt_tid, kind_tid, kind_vids, b"format", 1, False),
        _option_spec_wire(opt_tid, kind_tid, kind_vids, b"verbose", 0, False),
        _option_spec_wire(opt_tid, kind_tid, kind_vids, b"mode", 1, True),
        empty_opt,
        empty_opt,
        empty_opt,
        empty_opt,
        empty_opt,
    ]
    return {
        "record": {
            "type_identity": spec_tid,
            "name": "CommandSpec",
            "fields": [
                ["code", {"integer": {"type": {"signed": True, "bits": 64}, "value": 42}}],
                ["name", _padded_bytes_wire(b"t", 32)],
                ["name_len", vm_prod._u64_wire(1)],
                ["summary", _padded_bytes_wire(b"test", 64)],
                ["summary_len", vm_prod._u64_wire(4)],
                ["options", vm_prod._seq_wire(opts)],
                ["option_count", vm_prod._u64_wire(3)],
                ["delegated", vm_prod._bool_wire(False)],
                ["owner", _padded_bytes_wire(b"cli", 32)],
                ["owner_len", vm_prod._u64_wire(3)],
            ],
        }
    }


def _outbuf_wire(outbuf_tid: str, raw: bytes, *, ok: bool = True) -> dict:
    take = min(len(raw), 1024)
    return {
        "record": {
            "type_identity": outbuf_tid,
            "name": "OutBuf",
            "fields": [
                ["bytes", _padded_bytes_wire(raw, 1024)],
                ["len", vm_prod._u64_wire(take)],
                ["ok", vm_prod._bool_wire(ok)],
            ],
        }
    }


def _run_cli_module_differential(
    *,
    module_name: str,
    function_name: str,
    cases: list[tuple[str, list[dict]]],
    generated_artifact_path: Path,
    cli_repo: Path,
    std_repo: Path,
) -> dict:
    """Compare generated CLI module artifact in fresh VM against locked Stage-0."""
    probe_bin = decl_vm.LOCKED_ORACLE_PROBE.resolve()
    probe_sha = compiler_diagnosis.file_sha256(probe_bin)
    rev_file = BATCH.single_emit.MAIN_ROOT / ".bootstrap/revision"
    probe_rev = rev_file.read_text(encoding="utf-8").strip() if rev_file.is_file() else ""

    oracle = single_emit.Stage0ModuleOracle(
        module_name,
        [cli_repo / "src", std_repo / "library"],
        probe_bin=probe_bin,
        toolchain_identity_root=cli_repo,
    )
    vm = hosted.VmSessionWithBudget(generated_artifact_path)
    t0 = time.monotonic()
    case_results: list[dict] = []
    passed = 0
    try:
        for name, args in cases:
            s0_reply = oracle.call(function_name, args)
            assert s0_reply.get("status") == "returned", (module_name, function_name, name, s0_reply)
            s0_sig = _deep_wire_signature(s0_reply["returned"][0])

            vm_res = vm.call_with_budget(module_name, function_name, args, step_budget=2_000_000)
            assert vm_res["outcome"]["kind"] == "completed", (module_name, function_name, name, vm_res["outcome"])
            vm_wire = vm_res["execution"]["returned"][0]
            vm_sig = _deep_wire_signature(vm_wire)
            ok = vm_sig == s0_sig
            if ok:
                passed += 1
            usage = vm_res.get("record", {}).get("usage", {})
            case_results.append({
                "case": name,
                "matches_locked_stage0": ok,
                "steps": usage.get("steps"),
                "max_memory_cells": usage.get("max_memory_cells"),
                "mismatch": None if ok else {"vm": vm_sig, "stage0": s0_sig},
            })
    finally:
        oracle.close()
        vm.close()

    return {
        "module": module_name,
        "function": function_name,
        "all_cases_passed": passed == len(cases) and len(cases) > 0,
        "cases_passed": passed,
        "total_cases": len(cases),
        "expected_cases": len(cases),
        "locked_stage0_oracle": {
            "executable": str(probe_bin),
            "sha256": probe_sha,
            "revision": probe_rev,
            "mode": "Stage0ModuleOracle",
        },
        "vm_elapsed_seconds": round(time.monotonic() - t0, 4),
        "cases": case_results,
    }


def _artifact_type_identities(artifact_path: Path) -> tuple[dict[str, str], dict[str, tuple[str, dict[int, str]]]]:
    """Extract canonical record and finite type identities directly from an admitted artifact."""
    import test_native_source_ascii_loop_vm_emit as source_ascii_emit
    doc = json.loads(artifact_path.read_text(encoding="utf-8"))
    mod = source_ascii_emit._extract_dag_module(doc)
    rec_ids: dict[str, str] = {}
    fin_ids: dict[str, tuple[str, dict[int, str]]] = {}
    for rt in mod.get("record_types", []):
        if isinstance(rt, dict) and rt.get("name"):
            tid = rt.get("identity") or rt.get("type_identity")
            if tid:
                rec_ids[rt["name"]] = tid
    for ft in mod.get("finite_types", []):
        if isinstance(ft, dict) and ft.get("name"):
            tid = ft.get("identity") or ft.get("type_identity")
            if tid:
                vids = {
                    int(v["discriminant"]): (v.get("identity") or v.get("variant_identity"))
                    for v in ft.get("variants", [])
                    if isinstance(v, dict) and "discriminant" in v and (v.get("identity") or v.get("variant_identity"))
                }
                fin_ids[ft["name"]] = (tid, vids)
    return rec_ids, fin_ids


def run_cli_token_differential(
    *, generated_artifact_path: Path, cli_repo: Path, std_repo: Path,
) -> dict:
    raw_cases = [
        ("empty_entry", b"", 0),
        ("normal_word", b"version", 7),
        ("long_flag", b"--format", 8),
        ("assignment", b"--f=json", 8),
        ("exact_64_bytes", b"a" * 64, 64),
        ("truncated_70_bytes", b"b" * 70, 70),
        ("len_clamped_to_slice", b"abc", 10),
    ]
    cases = [
        (name, [vm_prod._seq_wire([vm_prod._byte_wire(b) for b in raw]), vm_prod._u64_wire(ln)])
        for name, raw, ln in raw_cases
    ]
    return _run_cli_module_differential(
        module_name="mncs.cli.token.v1",
        function_name="from_entry",
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        cli_repo=cli_repo,
        std_repo=std_repo,
    )


def run_cli_schema_differential(
    *, generated_artifact_path: Path, cli_repo: Path, std_repo: Path,
) -> dict:
    rec_ids, fin_ids = _artifact_type_identities(generated_artifact_path)
    kind_tid, kind_vids = fin_ids["OptionKind"]
    spec = _parse_spec_wire(rec_ids["CommandSpec"], rec_ids["OptionSpec"], kind_tid, kind_vids)
    tok_tid = rec_ids["Token"]
    cases = [
        ("hit_format", [spec, _token_wire(tok_tid, b"format")]),
        ("hit_verbose", [spec, _token_wire(tok_tid, b"verbose")]),
        ("hit_mode", [spec, _token_wire(tok_tid, b"mode")]),
        ("miss_unknown", [spec, _token_wire(tok_tid, b"bogus")]),
        ("miss_empty", [spec, _token_wire(tok_tid, b"")]),
    ]
    return _run_cli_module_differential(
        module_name="mncs.cli.schema.v1",
        function_name="find_option",
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        cli_repo=cli_repo,
        std_repo=std_repo,
    )


def run_cli_parse_differential(
    *, generated_artifact_path: Path, cli_repo: Path, std_repo: Path,
) -> dict:
    rec_ids, fin_ids = _artifact_type_identities(generated_artifact_path)
    kind_tid, kind_vids = fin_ids["OptionKind"]
    spec = _parse_spec_wire(rec_ids["CommandSpec"], rec_ids["OptionSpec"], kind_tid, kind_vids)
    tok_tid = rec_ids["Token"]
    raw_cases: list[tuple[str, list[bytes]]] = [
        ("valid_separated_and_flag", [b"--mode", b"fast", b"--verbose", b"--format", b"json"]),
        ("valid_attached_assignments", [b"--mode=strict", b"--format=yaml"]),
        ("missing_required_option", [b"--verbose"]),
        ("unknown_option", [b"--mode", b"fast", b"--bogus"]),
        ("missing_option_value", [b"--mode"]),
        ("unexpected_positional", [b"--mode", b"fast", b"extra"]),
        ("truncated_token_rejected", [b"x" * 70]),
    ]
    cases = [
        (name, [spec] + _argv_wire(tok_tid, words))
        for name, words in raw_cases
    ]
    return _run_cli_module_differential(
        module_name="mncs.cli.parse.v1",
        function_name="parse_args",
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        cli_repo=cli_repo,
        std_repo=std_repo,
    )


def run_cli_render_differential(
    *, generated_artifact_path: Path, cli_repo: Path, std_repo: Path,
) -> dict:
    rec_ids, _ = _artifact_type_identities(generated_artifact_path)
    outbuf_tid = rec_ids["OutBuf"]
    cases = [
        ("empty_outbuf", [_outbuf_wire(outbuf_tid, b"", ok=True)]),
        ("hello_world", [_outbuf_wire(outbuf_tid, b"hello world\n", ok=True)]),
        ("sixty_four_bytes", [_outbuf_wire(outbuf_tid, (b"mncs-cli" * 8), ok=True)]),
        ("full_capacity_poisoned", [_outbuf_wire(outbuf_tid, b"Z" * 1024, ok=False)]),
    ]
    return _run_cli_module_differential(
        module_name="mncs.cli.render.v1",
        function_name="finish",
        cases=cases,
        generated_artifact_path=generated_artifact_path,
        cli_repo=cli_repo,
        std_repo=std_repo,
    )


if __name__ == "__main__":
    print("cli_production_parity loaded; dispatch cases:", len(build_cli_dispatch_cases("dummy")))
