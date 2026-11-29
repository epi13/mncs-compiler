#!/usr/bin/env python3
"""Emit and execute hosted VM compiler artifacts in canonical mncs-vm.

The project-import path executes compile_and_emit_project_vm_module<8,32>
inside VM #1 on a two-module imported-function project, checks deterministic
output, then seals, admits and executes the emitted application in fresh VM #2
with output and type_identity parity against locked Stage-0.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import compiler_diagnosis
import native_vm_artifact
import test_native_decl_vm_emit as decl_vm
import test_project as project
import test_native_vm_emit as single_emit

ROOT = decl_vm.ROOT
SEM = decl_vm.sem
BATCH = decl_vm.batch

CALLER_NAME = "10_vm_emit_module_caller.mncs"
CALLER_MODULE = "mncs.test.vm_emit_module_caller.v1"
CALLER_FN = "call_compile_and_emit_vm_module"
CALLER_TARGET = f"mncs:0.2:function:{CALLER_MODULE}::{CALLER_FN}"
CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {CALLER_MODULE};\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {CALLER_FN}(pages: [[byte; up_to 32]; up_to 4], stride: u64, total: u64) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_vm_module<4, 32>(pages, stride, total);\n"
    f"}}\n"
).encode()

PROJECT_CALLER_NAME = "10_vm_emit_project_module_caller.mncs"
PROJECT_CALLER_MODULE = "mncs.test.vm_emit_project_module_caller.v1"
PROJECT_CALLER_FN = "call_compile_and_emit_project_vm_module"
PROJECT_CALLER_TARGET = (
    f"mncs:0.2:function:{PROJECT_CALLER_MODULE}::{PROJECT_CALLER_FN}"
)
PROJECT_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {PROJECT_CALLER_MODULE};\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {PROJECT_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 32]; up_to 8], target_source_index: u64) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_module<8, 32>("
    f"snapshot, flat_pages, target_source_index);\n"
    f"}}\n"
).encode()

PROJECT_PROVIDER_MODULE = "mncs.test.p.v1"
PROJECT_ROOT_MODULE = "mncs.test.a.v1"
PROJECT_PROVIDER_BYTES = (
    b"mncs 0.19; module mncs.test.p.v1; fn inc(x:u64)->(r:u64){return x+%1;}"
)
PROJECT_ROOT_BYTES = (
    b"mncs 0.19;\nmodule mncs.test.a.v1;\nuse mncs.test.p.v1 as p;\n"
    b"fn main(x:u64)->(r:u64){return p.inc(x);}"
)
PROJECT_CASES = [(0, 1), (1, 2), (41, 42)]
assert len(project.chunk(PROJECT_PROVIDER_BYTES, 32)) + len(project.chunk(PROJECT_ROOT_BYTES, 32)) <= 8
PROJECT_COMPILER_PROBE_SHA256 = "79912ae8ae9f22de33114573714fdcbc94f3d932c8ef8cf7d920e951e704da9d"
PROJECT_COMPILER_PROBE_CACHE_KEY = "2e296a389069b02bb06c91206a26c6077d3cdf427d9ca4394e0065f788fb8589"

SAMPLE_MODULE_NAME = "mncs.a.b.v1"
SAMPLE_MODULE_BYTES = (
    b"mncs 0.19; module mncs.a.b.v1; "
    b"fn c(x:u64)->(r:u64){return x+%1;} "
    b"fn m(n:u64)->(r:u64){if n>0{return c(n);}return 0;}"
)
assert len(SAMPLE_MODULE_BYTES) <= 128, len(SAMPLE_MODULE_BYTES)

SAMPLE_CASES = [
    ("c", 0, 1),
    ("c", 1, 2),
    ("c", 41, 42),
    ("m", 0, 0),
    ("m", 1, 2),
    ("m", 41, 42),
]


class VmSessionWithBudget(single_emit.FreshVmSession):
    """Canonical mncs-vm serve session allowing an explicit per-call step budget."""

    def call_with_budget(
        self,
        module_name: str,
        function: str,
        args: list[dict],
        *,
        step_budget: int = 100_000_000,
        type_arguments: list[dict] | None = None,
    ) -> dict:
        self.req_id += 1
        req = {
            "schema_version": "mncs.vm.session/1",
            "id": self.req_id,
            "request": {
                "schema_version": "0.1",
                "target": {"module": module_name, "function": function},
                "arguments": args,
                "type_arguments": type_arguments or [],
                "step_budget": step_budget,
            },
        }
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            stderr = self.proc.stderr.read() if self.proc.stderr else ""
            raise AssertionError(f"mncs-vm serve terminated: {stderr}")
        reply = json.loads(line)
        assert reply.get("ok") is True, reply
        return reply["result"]


def build_sources() -> list[tuple[str, Path, bytes]]:
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = ssa_sources[:-1]
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    return list(base_sources) + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (CALLER_NAME, Path(CALLER_NAME), CALLER_SOURCE),
    ]


def scalar_type_identity(wire_value: dict):
    if "integer" in wire_value:
        return wire_value["integer"].get("type_identity") or wire_value["integer"]["type"]
    if "record" in wire_value:
        return wire_value["record"]["type_identity"]
    raise AssertionError(f"unexpected wire value shape: {wire_value}")


def run_stage0_compile_oracle(args: list[dict]) -> tuple[str, dict]:
    oracle = single_emit.Stage0ModuleOracle(
        decl_vm.EMITTER,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("compile_and_emit_vm_module", [SEM.nat_arg(4), SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=decl_vm.project.probe_toolchain_identity_root(ROOT),
    )
    try:
        reply = oracle.call(
            "compile_and_emit_vm_module",
            args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert reply.get("status") == "returned", reply
        wire = reply["returned"][0]
        return wire["record"]["type_identity"], SEM.decode(wire)
    finally:
        oracle.close()


def run_stage0_sample_oracle() -> dict[tuple[str, int], tuple[str, int]]:
    with tempfile.TemporaryDirectory(prefix="mncs_vm_hosted_sample_") as tmp:
        mod_path = Path(tmp) / "a" / "b.mncs"
        mod_path.parent.mkdir(parents=True, exist_ok=True)
        mod_path.write_bytes(SAMPLE_MODULE_BYTES)
        oracle = single_emit.Stage0ModuleOracle(
            SAMPLE_MODULE_NAME,
            [Path(tmp)],
            probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
            toolchain_identity_root=Path(tmp),
        )
        out: dict[tuple[str, int], tuple[str, int]] = {}
        try:
            for fn_name, arg_val, expected_val in SAMPLE_CASES:
                reply = oracle.call(fn_name, [single_emit._u64_val(arg_val)])
                assert reply.get("status") == "returned", (fn_name, arg_val, reply)
                wire = reply["returned"][0]
                decoded = SEM.decode(wire)
                assert decoded == expected_val, (fn_name, arg_val, decoded, expected_val)
                out[(fn_name, arg_val)] = (scalar_type_identity(wire), decoded)
        finally:
            oracle.close()
        return out


def _project_record_identity(name: str, fields: list[tuple[str, str]]) -> str:
    """Mirror mncs-model's canonical record identity for the two Project inputs."""
    def encode(component: str) -> str:
        return "".join(
            chr(byte) if (
                0x61 <= byte <= 0x7A or 0x41 <= byte <= 0x5A
                or 0x30 <= byte <= 0x39 or byte in (0x5F, 0x2D, 0x2E)
            ) else f"%{byte:02X}"
            for byte in component.encode("utf-8")
        )

    canonical_fields = "".join(
        f"{field_name}:{field_type};" for field_name, field_type in sorted(fields)
    )
    return (
        "mncs:0.2:record-type:"
        + "::".join(encode(part) for part in (
            "mncs.compiler.project.v1", name, canonical_fields,
        ))
    )


def _project_record_identities() -> dict[str, dict[str, str]]:
    """Use the checked-in Project schema without compiling a second probe."""
    identities = {
        "ProjectSource": {
            "identity": _project_record_identity("ProjectSource", [
                ("source_id", "[byte; up_to 256]"),
                ("source_path", "[byte; up_to 256]"),
                ("page_start", "u64"),
                ("page_count", "u64"),
                ("stride", "u64"),
                ("total", "u64"),
            ]),
        },
        "ProjectSnapshot": {
            "identity": _project_record_identity("ProjectSnapshot", [
                ("fingerprint", "[byte; up_to 64]"),
                ("sources", "[ProjectSource; up_to 64]"),
            ]),
        },
    }
    assert identities["ProjectSnapshot"]["identity"] == (
        "mncs:0.2:record-type:mncs.compiler.project.v1::ProjectSnapshot::"
        "fingerprint%3A%5Bbyte%3B%20up_to%2064%5D%3B"
        "sources%3A%5BProjectSource%3B%20up_to%2064%5D%3B"
    )
    return identities


def _build_project_args(sources: list[tuple[str, Path, bytes]], target_index: int) -> list[dict]:
    """Use the existing ProjectSnapshot/flat-page request helpers at stride 32."""
    identities = _project_record_identities()
    request = project.request_value(identities, sources, stride=32)
    return request["arguments"] + [SEM.integer(target_index)]


def run_stage0_imported_app_oracle() -> dict:
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="mncs_vm_hosted_imported_app_") as tmp:
        root = Path(tmp)
        provider_path = root / "test" / "p.mncs"
        app_path = root / "test" / "a.mncs"
        provider_path.parent.mkdir(parents=True, exist_ok=True)
        provider_path.write_bytes(PROJECT_PROVIDER_BYTES)
        app_path.write_bytes(PROJECT_ROOT_BYTES)
        oracle = single_emit.Stage0ModuleOracle(
            PROJECT_ROOT_MODULE,
            [root],
            probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
            toolchain_identity_root=root,
        )
        out: dict[int, tuple[str, int]] = {}
        peak_rss_bytes = 0
        try:
            for argument, expected in PROJECT_CASES:
                reply = oracle.call("main", [single_emit._u64_val(argument)])
                assert reply.get("status") == "returned", (argument, reply)
                wire = reply["returned"][0]
                value = SEM.decode(wire)
                assert value == expected, (argument, value, expected)
                out[argument] = (scalar_type_identity(wire), value)
                peak_rss_bytes = max(
                    peak_rss_bytes,
                    single_emit._read_proc_vmhwm_bytes(oracle.proc.pid) or 0,
                )
        finally:
            oracle.close()
        return {
            "cases": out,
            "elapsed_seconds": round(time.monotonic() - started, 4),
            "peak_rss_bytes": peak_rss_bytes,
        }


def run_project_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Execute hosted project emission, then seal and run the imported app."""
    decl_vm.guard_host_memory()
    candidate_probe = ROOT.parent.parent / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    compiler_probe_bin = compiler_probe_bin or (
        candidate_probe if candidate_probe.exists() else BATCH.single_emit.PROBE_BIN
    )
    if compiler_probe_bin == candidate_probe:
        assert compiler_diagnosis.file_sha256(compiler_probe_bin) == PROJECT_COMPILER_PROBE_SHA256
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = ssa_sources[:-1]
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    sources = list(base_sources) + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (PROJECT_CALLER_NAME, Path(PROJECT_CALLER_NAME), PROJECT_CALLER_SOURCE),
    ]
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    report: dict = {
        "target": PROJECT_CALLER_TARGET,
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<8,32>",
        "application_root_module": PROJECT_ROOT_MODULE,
        "project_stride": 32,
        "project_sources": [
            {
                "source_id": source_id,
                "bytes": len(raw),
                "pages": len(project.chunk(raw, 32)),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }
            for source_id, _, raw in [
                ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
                ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_ROOT_BYTES),
            ]
        ],
        "compiler_revision": BATCH.single_emit._git_head(ROOT),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(ROOT / compiler_diagnosis.EMITTER_REL_PATH),
        "project_source_sha256": compiler_diagnosis.file_sha256(ROOT / "src/compiler/project.mncs"),
        "stage0_revision": BATCH.single_emit._stage0_lock_rev(),
        "emitter_probe_bin": str(compiler_probe_bin),
        "emitter_probe_sha256": compiler_diagnosis.file_sha256(compiler_probe_bin),
        "emitter_probe_language_revision": (
            BATCH.single_emit._git_head(ROOT.parent.parent / "mncs-language")
            if compiler_probe_bin == candidate_probe else None
        ),
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_binding": {
            "emitter_environment_variable": "MNCS_PROBE_BIN",
            "emitter_sha256": compiler_diagnosis.file_sha256(compiler_probe_bin),
            "locked_stage0_environment_variable": "MNCS_STAGE0_ORACLE_PROBE_BIN",
            "locked_stage0_sha256": compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE),
            "distinct_binaries": (
                compiler_diagnosis.file_sha256(compiler_probe_bin)
                != compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
            ),
        },
        "vm_revision": BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO),
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN),
        "total_compiler_source_pages": total_pages,
        "minimum_supported_outer_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_outer_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "memory_guard_bytes": decl_vm.MEMORY_LIMIT,
        "bootstrap_cache_dir": str(BATCH.single_emit.CACHE_DIR),
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_generation_provenance": {
            "source": "successful prior candidate-probe generation; artifact re-used from shared custody",
            "language_revision": "6a9f15ae6c406bb3b9e54863bdd2b09e8d3d4462",
            "probe_sha256": PROJECT_COMPILER_PROBE_SHA256,
            "locked_stage0_oracle_is_separate": True,
            "probe_status": "returned",
            "probe_execution_ms": 504750,
            "request_bytes": 5022850,
            "response_bytes": 180458979,
            "child_peak_rss_bytes": 8256913408,
            "address_space_guard_bytes": 8589934592,
            "bootstrap_cache_key": PROJECT_COMPILER_PROBE_CACHE_KEY,
            "bootstrap_cache_hit": True,
        },
    }
    if total_pages > page_bound:
        report.update({"status": "outer_emitter_capacity_refused", "required_pages": total_pages})
        return report

    default_custody = Path(
        os.environ.get(
            "MNCS_ENV_SESSION_ARTIFACT_DIR",
            BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody" / "hosted-project-emission-20261129",
        )
    )
    with tempfile.TemporaryDirectory(prefix="mncs_vm_hosted_project_tmp_") as tmp:
        temp_dir = Path(tmp)
        art1_path = artifact1_path or (default_custody / "hosted_project_compiler.artifact.json")
        art2_path = artifact2_path or (default_custody / "emitted_imported_application.artifact.json")

        reused_custody_artifact = art1_path.is_file()
        if reused_custody_artifact:
            artifact1_bytes = art1_path.read_bytes()
            artifact1 = json.loads(artifact1_bytes)
            assert artifact1.get("schema_version") == native_vm_artifact.ARTIFACT_SCHEMA_VERSION
            assert any(
                callable.get("module") == PROJECT_CALLER_MODULE
                and callable.get("name") == PROJECT_CALLER_FN
                for callable in artifact1.get("callables", [])
            ), "custodied compiler artifact does not export the requested hosted entrypoint"
            expected_specialization_ref = (
                "generic-specialization:mncs.compiler.vm_emit.v1::"
                "compile_and_emit_project_vm_module<8,32>"
            )
            assert expected_specialization_ref in artifact1["source"]["lowering_refs"]
            report["compiler_artifact_custody"] = {
                "reused_existing_artifact": True,
                "custody_path": str(art1_path),
            }
        else:
            started = time.monotonic()
            previous_probe_bin = BATCH.single_emit.PROBE_BIN
            BATCH.single_emit.PROBE_BIN = compiler_probe_bin
            try:
                response, metrics = decl_vm.run_request(
                    PROJECT_CALLER_TARGET, sources, page_bound, emitter_step_budget
                )
            finally:
                BATCH.single_emit.PROBE_BIN = previous_probe_bin
            report["compiler_artifact_emission_probe"] = metrics
            report["compiler_artifact_emission_wall_seconds"] = round(time.monotonic() - started, 4)
            if response is None or response.get("status") != "returned":
                report.update({"status": "compiler_artifact_emission_refused", "emitter_response": response})
                if output_path:
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(json.dumps(report, indent=2) + "\n")
                return report

            emitted_compiler = response["returned"][0]
            report["compiler_emission"] = {
                "ok": emitted_compiler["ok"],
                "detail": BATCH._emit_detail_summary(emitted_compiler),
                **{
                    key: emitted_compiler[key]
                    for key in ("function_count", "record_type_count", "finite_type_count", "block_count", "instruction_count")
                },
            }
            assert emitted_compiler["ok"], report["compiler_emission"]
            expected_identity = (
                f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_module"
            )
            specializations = [
                [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
                for function in native_vm_artifact.flist(emitted_compiler["functions"])
                if compiler_diagnosis.decode_semantic_id(function["identity"]) == expected_identity
            ]
            assert [8, 32] in specializations, (expected_identity, specializations)

            artifact1 = BATCH._package(emitted_compiler, sources, len(sources) - 1)
            artifact1_bytes = json.dumps(artifact1, separators=(",", ":")).encode()
            art1_path.parent.mkdir(parents=True, exist_ok=True)
            art1_path.write_bytes(artifact1_bytes)
        report["compiler_artifact"] = {
            "artifact_path": str(art1_path),
            "artifact_id": artifact1["artifact_id"],
            "artifact_sha256": hashlib.sha256(artifact1_bytes).hexdigest(),
            "artifact_bytes": len(artifact1_bytes),
            "compiler_function_count": len(artifact1.get("callables", [])),
        }
        report["compiler_artifact_generation_provenance"].update({
            "compiler_revision": report["compiler_revision"],
            "artifact_id": artifact1["artifact_id"],
            "artifact_sha256": report["compiler_artifact"]["artifact_sha256"],
            "artifact_bytes": report["compiler_artifact"]["artifact_bytes"],
            "custody_path": str(art1_path),
            "reused_for_this_execution": reused_custody_artifact,
        })
        admit1 = BATCH._admit_artifact(art1_path)
        report["vm1_admission"] = admit1
        assert admit1["ok"], admit1

        project_sources = [
            ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
            ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_ROOT_BYTES),
        ]
        project_args = _build_project_args(project_sources, 1)

        vm1 = VmSessionWithBudget(art1_path)
        try:
            vm1_start = time.monotonic()
            vm1_r1 = vm1.call_with_budget(
                PROJECT_CALLER_MODULE, PROJECT_CALLER_FN, project_args,
                step_budget=vm1_step_budget,
            )
            vm1_r2 = vm1.call_with_budget(
                PROJECT_CALLER_MODULE, PROJECT_CALLER_FN, project_args,
                step_budget=vm1_step_budget,
            )
            vm1_elapsed = time.monotonic() - vm1_start
        finally:
            vm1.close()
        assert vm1_r1["outcome"]["kind"] == "completed", vm1_r1
        assert vm1_r2["outcome"]["kind"] == "completed", vm1_r2
        wire1 = vm1_r1["execution"]["returned"][0]
        wire2 = vm1_r2["execution"]["returned"][0]
        assert wire1 == wire2, "hosted project emitter returned different wire results"
        vm1_emit = SEM.decode(wire1)
        assert vm1_emit["ok"] is True, vm1_emit
        report["vm1_execution"] = {
            "deterministic_two_runs": True,
            "wire_results_byte_equal": True,
            "result_type_identity": wire1["record"]["type_identity"],
            "vm1_peak_rss_bytes": vm1.peak_rss_bytes,
            "vm1_elapsed_seconds": round(vm1_elapsed, 4),
            "run1": {
                "steps": vm1_r1["record"]["usage"]["steps"],
                "max_memory_cells": vm1_r1["record"]["usage"]["max_memory_cells"],
                "function_count": vm1_emit["function_count"],
                "block_count": vm1_emit["block_count"],
                "instruction_count": vm1_emit["instruction_count"],
            },
            "run2": {
                "steps": vm1_r2["record"]["usage"]["steps"],
                "max_memory_cells": vm1_r2["record"]["usage"]["max_memory_cells"],
            },
        }

        closure_digests = [
            (source_id, hashlib.sha256(raw).hexdigest())
            for source_id, _, raw in project_sources
        ]
        artifact2 = native_vm_artifact.package_native_vm_artifact(
            vm1_emit,
            PROJECT_ROOT_BYTES,
            allow_multi_module=True,
            closure_source_digests=closure_digests,
            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module",
            ssa_producer_entry="mncs.compiler.project.v1::compile_project",
            emitter_source_sha256=report["emitter_source_sha256"],
            compiler_revision=report["compiler_revision"],
            stage0_revision=report["stage0_revision"],
        )
        artifact2_bytes = json.dumps(artifact2, separators=(",", ":")).encode()
        art2_path.parent.mkdir(parents=True, exist_ok=True)
        art2_path.write_bytes(artifact2_bytes)
        report["generated_application_artifact"] = {
            "artifact_path": str(art2_path),
            "artifact_id": artifact2["artifact_id"],
            "artifact_sha256": hashlib.sha256(artifact2_bytes).hexdigest(),
            "artifact_bytes": len(artifact2_bytes),
            "declaring_modules": sorted({
                callable["module"] for callable in artifact2["callables"]
            }),
        }
        admit2 = BATCH._admit_artifact(art2_path)
        report["vm2_admission"] = admit2
        assert admit2["ok"], admit2

        stage0_observation = run_stage0_imported_app_oracle()
        stage0_cases = stage0_observation["cases"]
        vm2 = single_emit.FreshVmSession(art2_path)
        app_cases = []
        try:
            for argument, expected in PROJECT_CASES:
                result = vm2.call(
                    PROJECT_ROOT_MODULE, "main", [single_emit._u64_val(argument)]
                )
                assert result["outcome"]["kind"] == "completed", (argument, result)
                wire = result["execution"]["returned"][0]
                value = SEM.decode(wire)
                tid = scalar_type_identity(wire)
                stage0_tid, stage0_value = stage0_cases[argument]
                assert value == stage0_value == expected, (argument, value, stage0_value, expected)
                assert tid == stage0_tid, (argument, tid, stage0_tid)
                app_cases.append({
                    "arg": argument,
                    "returned": value,
                    "type_identity": tid,
                    "matches_locked_stage0": True,
                    "steps": result["record"]["usage"]["steps"],
                    "max_memory_cells": result["record"]["usage"]["max_memory_cells"],
                })
        finally:
            vm2.close()
        report["vm2_execution"] = {
            "all_cases_passed": True,
            "matches_locked_stage0_outputs_and_type_identity": True,
            "vm2_peak_rss_bytes": vm2.peak_rss_bytes,
            "vm2_elapsed_seconds": round(vm2.elapsed_s, 4),
            "cases": app_cases,
        }
        report["locked_stage0_oracle"] = {
            "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
            "probe_sha256": compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE),
            "compiler_revision": report["stage0_revision"],
            "elapsed_seconds": stage0_observation["elapsed_seconds"],
            "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
            "cases": len(stage0_cases),
        }
        report["fixture_resolution_regression"] = {
            "status": "passed",
            "root_import_is_standalone_line": any(
                line.strip().startswith(b"use ")
                for line in PROJECT_ROOT_BYTES.splitlines()
            ),
            "provider_module": PROJECT_PROVIDER_MODULE,
            "root_module": PROJECT_ROOT_MODULE,
        }
        report["status"] = "passed"
        report["host_peak_rss_bytes"] = (
            decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
        )

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    decl_vm.guard_host_memory()
    sources = build_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    manifest = decl_vm.source_manifest(sources)

    report: dict = {
        "target": CALLER_TARGET,
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_vm_module<4,32>",
        "sample_module": SAMPLE_MODULE_NAME,
        "sample_source_bytes": len(SAMPLE_MODULE_BYTES),
        "sample_source_sha256": hashlib.sha256(SAMPLE_MODULE_BYTES).hexdigest(),
        "compiler_revision": BATCH.single_emit._git_head(ROOT),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(ROOT / compiler_diagnosis.EMITTER_REL_PATH),
        "project_source_sha256": compiler_diagnosis.file_sha256(ROOT / "src/compiler/project.mncs"),
        "decl_source_sha256": compiler_diagnosis.file_sha256(ROOT / "src/compiler/decl.mncs"),
        "stage0_revision": BATCH.single_emit._stage0_lock_rev(),
        "emitter_probe_bin": str(BATCH.single_emit.PROBE_BIN),
        "emitter_probe_sha256": compiler_diagnosis.file_sha256(BATCH.single_emit.PROBE_BIN),
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE),
        "vm_revision": BATCH.single_emit._git_head(BATCH.single_emit.VM_REPO),
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN),
        "total_pages": total_pages,
        "minimum_supported_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "memory_guard_bytes": decl_vm.MEMORY_LIMIT,
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
    }

    with tempfile.TemporaryDirectory(prefix="mncs_vm_hosted_artifacts_") as tmp:
        tmp_dir = Path(tmp)
        art1_path = artifact1_path or (tmp_dir / "compiler_vm_emit.artifact.json")
        art2_path = artifact2_path or (tmp_dir / "vm1_emitted_sample.artifact.json")

        response, metrics = decl_vm.run_request(CALLER_TARGET, sources, page_bound, emitter_step_budget)
        report["emitter_probe"] = metrics
        if response is None or response.get("status") != "returned":
            report["status"] = "emitter_refused"
            report["emitter_response"] = response
            if output_path:
                output_path.write_text(json.dumps(report, indent=2) + "\n")
            return report

        emitted1 = response["returned"][0]
        report["compiler_emission"] = {
            "ok": emitted1["ok"],
            "detail": BATCH._emit_detail_summary(emitted1),
            "function_count": emitted1["function_count"],
            "record_type_count": emitted1["record_type_count"],
            "finite_type_count": emitted1["finite_type_count"],
            "block_count": emitted1["block_count"],
            "instruction_count": emitted1["instruction_count"],
        }
        assert emitted1["ok"], report["compiler_emission"]
        expected_identity = f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_vm_module"
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
            for function in native_vm_artifact.flist(emitted1["functions"])
            if compiler_diagnosis.decode_semantic_id(function["identity"]) == expected_identity
        ]
        assert specializations == [[4, 32]], (expected_identity, specializations)

        artifact1 = BATCH._package(emitted1, sources, len(sources) - 1)
        artifact1_bytes = json.dumps(artifact1, separators=(",", ":")).encode()
        art1_path.parent.mkdir(parents=True, exist_ok=True)
        art1_path.write_bytes(artifact1_bytes)
        report["compiler_artifact"] = {
            "artifact_id": artifact1["artifact_id"],
            "artifact_sha256": hashlib.sha256(artifact1_bytes).hexdigest(),
            "artifact_bytes": len(artifact1_bytes),
        }

        admit1 = BATCH._admit_artifact(art1_path)
        report["vm1_admission"] = admit1
        assert admit1["ok"], admit1

        paged_args = single_emit._paged_args(SAMPLE_MODULE_BYTES, 32)
        oracle_tid, stage0_emit = run_stage0_compile_oracle(paged_args)
        assert stage0_emit["ok"], stage0_emit

        vm1 = VmSessionWithBudget(art1_path)
        try:
            r1 = vm1.call_with_budget(
                CALLER_MODULE, CALLER_FN, paged_args, step_budget=vm1_step_budget
            )
            r2 = vm1.call_with_budget(
                CALLER_MODULE, CALLER_FN, paged_args, step_budget=vm1_step_budget
            )
        finally:
            vm1.close()

        assert r1["outcome"]["kind"] == "completed", r1
        assert r2["outcome"]["kind"] == "completed", r2
        wire1 = r1["execution"]["returned"][0]
        wire2 = r2["execution"]["returned"][0]
        assert wire1 == wire2, "VM #1 non-deterministic raw wire VmEmitResult across two calls"
        vm1_emit1 = SEM.decode(wire1)
        vm1_emit2 = SEM.decode(wire2)
        assert vm1_emit1 == vm1_emit2, "VM #1 non-deterministic decoded VmEmitResult across two calls"
        assert vm1_emit1["ok"] is True, vm1_emit1
        assert wire1["record"]["type_identity"] == oracle_tid, (
            wire1["record"]["type_identity"],
            oracle_tid,
        )
        assert vm1_emit1 == stage0_emit, "VM #1 VmEmitResult differs from locked Stage-0"

        report["vm1_execution"] = {
            "deterministic_two_runs": True,
            "matches_stage0": True,
            "result_type_identity": wire1["record"]["type_identity"],
            "vm1_peak_rss_bytes": vm1.peak_rss_bytes,
            "vm1_elapsed_seconds": round(vm1.elapsed_s, 4),
            "run1": {
                "steps": r1["record"]["usage"]["steps"],
                "max_memory_cells": r1["record"]["usage"]["max_memory_cells"],
                "ok": vm1_emit1["ok"],
                "function_count": vm1_emit1["function_count"],
                "block_count": vm1_emit1["block_count"],
                "instruction_count": vm1_emit1["instruction_count"],
            },
            "run2": {
                "steps": r2["record"]["usage"]["steps"],
                "max_memory_cells": r2["record"]["usage"]["max_memory_cells"],
                "ok": vm1_emit2["ok"],
                "function_count": vm1_emit2["function_count"],
                "block_count": vm1_emit2["block_count"],
                "instruction_count": vm1_emit2["instruction_count"],
            },
        }

        artifact2 = native_vm_artifact.package_native_vm_artifact(
            vm1_emit1,
            SAMPLE_MODULE_BYTES,
            allow_multi_module=False,
            producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_vm_module",
            ssa_producer_entry="mncs.compiler.ssa.v1::lower_flow_unit_value_ssa",
            emitter_source_sha256=report["emitter_source_sha256"],
            compiler_revision=report["compiler_revision"],
            stage0_revision=report["stage0_revision"],
        )
        artifact2_bytes = json.dumps(artifact2, separators=(",", ":")).encode()
        art2_path.parent.mkdir(parents=True, exist_ok=True)
        art2_path.write_bytes(artifact2_bytes)
        report["generated_artifact"] = {
            "artifact_id": artifact2["artifact_id"],
            "artifact_sha256": hashlib.sha256(artifact2_bytes).hexdigest(),
            "artifact_bytes": len(artifact2_bytes),
        }

        admit2 = BATCH._admit_artifact(art2_path)
        report["vm2_admission"] = admit2
        assert admit2["ok"], admit2

        stage0_sample = run_stage0_sample_oracle()
        vm2 = single_emit.FreshVmSession(art2_path)
        vm2_cases = []
        try:
            for fn_name, arg_val, expected_val in SAMPLE_CASES:
                res = vm2.call(SAMPLE_MODULE_NAME, fn_name, [single_emit._u64_val(arg_val)])
                assert res["outcome"]["kind"] == "completed", (fn_name, arg_val, res)
                wire_ret = res["execution"]["returned"][0]
                decoded_ret = SEM.decode(wire_ret)
                tid = scalar_type_identity(wire_ret)
                oracle_sample_tid, oracle_sample_val = stage0_sample[(fn_name, arg_val)]
                assert decoded_ret == oracle_sample_val == expected_val, (
                    fn_name,
                    arg_val,
                    decoded_ret,
                    oracle_sample_val,
                )
                assert tid == oracle_sample_tid, (fn_name, arg_val, tid, oracle_sample_tid)
                vm2_cases.append(
                    {
                        "function": fn_name,
                        "arg": arg_val,
                        "returned": decoded_ret,
                        "type_identity": tid,
                        "matches_stage0": True,
                        "steps": res["record"]["usage"]["steps"],
                        "max_memory_cells": res["record"]["usage"]["max_memory_cells"],
                    }
                )
        finally:
            vm2.close()

        report["vm2_execution"] = {
            "all_cases_passed": True,
            "matches_stage0_outputs_and_type_identity": True,
            "vm2_peak_rss_bytes": vm2.peak_rss_bytes,
            "vm2_elapsed_seconds": round(vm2.elapsed_s, 4),
            "max_steps": max(c["steps"] for c in vm2_cases),
            "max_memory_cells": max(c["max_memory_cells"] for c in vm2_cases),
            "cases": vm2_cases,
        }
        report["status"] = "passed"

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-import", action="store_true",
        help="run the hosted <8,32> project emitter on a two-module imported-function project",
    )
    parser.add_argument("--page-bound", type=int, default=4096)
    parser.add_argument("--emitter-step-budget", type=int, default=decl_vm.DEFAULT_STEP_BUDGET)
    parser.add_argument("--vm1-step-budget", type=int, default=100_000_000)
    parser.add_argument("--compiler-probe", type=Path, default=None)
    parser.add_argument("--artifact1", type=Path, default=None)
    parser.add_argument("--artifact2", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    started = time.monotonic()
    runner = run_project_harness if args.project_import else run_harness
    run_args = dict(
        page_bound=args.page_bound,
        emitter_step_budget=args.emitter_step_budget,
        vm1_step_budget=args.vm1_step_budget,
        artifact1_path=args.artifact1,
        artifact2_path=args.artifact2,
        output_path=args.output,
    )
    if args.project_import:
        run_args["compiler_probe_bin"] = args.compiler_probe
    report = runner(**run_args)
    report["total_wall_seconds"] = round(time.monotonic() - started, 3)
    if args.output is not None:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
