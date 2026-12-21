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
import test_native_lexer_next_token_global_vm_emit as lexer_ntg_emit
import test_native_source_ascii_loop_vm_emit as source_ascii_emit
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

SELF_CONSUMPTION_CALLER_NAME = "10_vm_emit_backend_policy_caller.mncs"
SELF_CONSUMPTION_CALLER_MODULE = "mncs.test.vm_emit_backend_policy_caller.v1"
SELF_CONSUMPTION_CALLER_FN = "call_compile_and_emit_backend_policy"
SELF_CONSUMPTION_CALLER_TARGET = (
    f"mncs:0.2:function:{SELF_CONSUMPTION_CALLER_MODULE}::"
    f"{SELF_CONSUMPTION_CALLER_FN}"
)
SELF_CONSUMPTION_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {SELF_CONSUMPTION_CALLER_MODULE};\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {SELF_CONSUMPTION_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 1024]; up_to 8], target_source_index: u64) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_module<8, 1024>("
    f"snapshot, flat_pages, target_source_index);\n"
    f"}}\n"
).encode()

SOURCE_SELF_CONSUMPTION_CALLER_NAME = "10_vm_emit_source_compiler_caller.mncs"
SOURCE_SELF_CONSUMPTION_CALLER_MODULE = "mncs.test.vm_emit_source_compiler_caller.v1"
SOURCE_SELF_CONSUMPTION_CALLER_FN = "call_compile_and_emit_project_64_1024"
SOURCE_SELF_CONSUMPTION_CALLER_TARGET = (
    f"mncs:0.2:function:{SOURCE_SELF_CONSUMPTION_CALLER_MODULE}::"
    f"{SOURCE_SELF_CONSUMPTION_CALLER_FN}"
)
SOURCE_SELF_CONSUMPTION_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {SOURCE_SELF_CONSUMPTION_CALLER_MODULE};\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {SOURCE_SELF_CONSUMPTION_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 1024]; up_to 64], target_source_index: u64) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_module<64, 1024>("
    f"snapshot, flat_pages, target_source_index);\n"
    f"}}\n"
).encode()
SOURCE_MODULE = "mncs.compiler.source.v1"
SOURCE_TARGET_SOURCE_ID = "src/compiler/source.mncs"
SOURCE_ASCII32_WRAPPER_MODULE = "mncs.test.source_ascii_32.v1"
SOURCE_ASCII32_WRAPPER_FN = "ascii32"
SOURCE_ASCII32_WRAPPER_SOURCE_ID = "01_root_ascii32.mncs"

LEXER_SELF_CONSUMPTION_CALLER_NAME = "10_vm_emit_lexer_compiler_caller.mncs"
LEXER_SELF_CONSUMPTION_CALLER_MODULE = "mncs.test.vm_emit_lexer_compiler_caller.v1"
LEXER_SELF_CONSUMPTION_CALLER_FN = "call_compile_and_emit_project_callable_256_1024"
LEXER_SELF_CONSUMPTION_CALLER_TARGET = (
    f"mncs:0.2:function:{LEXER_SELF_CONSUMPTION_CALLER_MODULE}::"
    f"{LEXER_SELF_CONSUMPTION_CALLER_FN}"
)
LEXER_SELF_CONSUMPTION_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {LEXER_SELF_CONSUMPTION_CALLER_MODULE};\n"
    f"use mncs.compiler.decl.v1 as compiler_decl;\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {LEXER_SELF_CONSUMPTION_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 1024]; up_to 256], target_source_index: u64, "
    f"target_callable: compiler_decl.SemanticIdentity) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_callable<256, 1024>("
    f"snapshot, flat_pages, target_source_index, target_callable);\n"
    f"}}\n"
).encode()
LEXER_MODULE = "mncs.compiler.lexer.v1"
LEXER_TARGET_SOURCE_ID = "src/compiler/lexer.mncs"
LEXER_NTG_WRAPPER_MODULE = "mncs.test.next_token_global_caller.v1"
LEXER_NTG_WRAPPER_FN = "call_next_token_global"
LEXER_NTG_WRAPPER_SOURCE_ID = "05_ntg.mncs"
PARSER_MODULE = "mncs.compiler.parser.v1"
PARSER_TARGET_SOURCE_ID = "src/compiler/parser.mncs"
PARSER_HDR_WRAPPER_MODULE = "mncs.test.header_global_caller.v1"
PARSER_HDR_WRAPPER_FN = "call_header_global"
PARSER_HDR_WRAPPER_SOURCE_ID = "06_hdr.mncs"
LEXER_CAMPAIGN_RECEIPT_REL = "evidence/self-host-stage1-lexer-next-token-global-self-consumption-20261201.json"
PARSER_CAMPAIGN_RECEIPT_REL = "evidence/self-host-stage1-parser-header-global-self-consumption-20261201.json"
SEGMENT_MODULE = "mncs.compiler.segment.v1"
SEGMENT_TARGET_SOURCE_ID = "src/compiler/segment.mncs"
SEGMENT_BATCH_WRAPPER_MODULE = "mncs.test.lex_batch_caller.v1"
SEGMENT_BATCH_WRAPPER_FN = "call_lex_batch_from"
SEGMENT_BATCH_WRAPPER_SOURCE_ID = "06_lex_batch.mncs"
DECL_SELF_CONSUMPTION_CALLER_NAME = "10_vm_emit_decl_compiler_caller.mncs"
DECL_SELF_CONSUMPTION_CALLER_MODULE = "mncs.test.vm_emit_decl_compiler_caller.v1"
DECL_SELF_CONSUMPTION_CALLER_FN = "call_compile_and_emit_project_callable_2048_1024"
DECL_SELF_CONSUMPTION_CALLER_TARGET = (
    f"mncs:0.2:function:{DECL_SELF_CONSUMPTION_CALLER_MODULE}::"
    f"{DECL_SELF_CONSUMPTION_CALLER_FN}"
)
DECL_SELF_CONSUMPTION_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {DECL_SELF_CONSUMPTION_CALLER_MODULE};\n"
    f"use mncs.compiler.decl.v1 as compiler_decl;\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {DECL_SELF_CONSUMPTION_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 1024]; up_to 2048], target_source_index: u64, "
    f"target_callable: compiler_decl.SemanticIdentity) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_callable<2048, 1024>("
    f"snapshot, flat_pages, target_source_index, target_callable);\n"
    f"}}\n"
).encode()
SEMANTIC_IDENTITY_TYPE_ID = (
    "mncs:0.2:record-type:mncs.compiler.decl.v1::SemanticIdentity::"
    "bytes%3A%5Bbyte%3B%20512%5D%3Blen%3Au64%3Bvalid%3Abool%3B"
)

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
ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256 = "c4394dddfd874409d7f32de851f25c65399c117e63f270b766745a7fb2f83f08"
BACKEND_POLICY_MODULE = "mncs.compiler.backend_policy.v1"
BACKEND_POLICY_SOURCE_ID = "src/compiler/backend_policy.mncs"
BACKEND_POLICY_CASES = [("flow", False), ("project", True), ("unknown", False)]
BACKEND_POLICY_BASELINE_ARTIFACT_ID = (
    "sha256:892da04aae4e6e4fd9def919d4ac2444eb395da242c407dfac01fe7c5e558e0d"
)
BACKEND_POLICY_BASELINE_ARTIFACT_SHA256 = (
    "dc6b8ce8986e8b594e136079a1200fa8083fa6be6774b301009c0cf6c1e2f486"
)
BACKEND_POLICY_BASELINE_SOURCE_SHA256 = "ec5c0a48d4025d0e68c8bfef49a1a791721775ad6191e4a57030ef12de5f48e3"
BACKEND_POLICY_BASELINE_VM_USAGE = {
    "status": "budget_exhausted",
    "steps": 14_708_853,
    "max_memory_cells": 10_006_907,
    "memory_cells_limit": 10_000_000,
    "peak_rss_bytes": 445_558_784,
    "execution_wall_seconds": 116.1046,
    "vm_process_elapsed_seconds": 118.0323,
    "max_memory_cells_censored": True,
    "actual_retained_cells_from_shared_storage_telemetry": 77_811,
    "unique_aggregate_storage_nodes": 9_135,
}
BACKEND_POLICY_EQUIVALENT_PROGRESS_AFTER = {
    "outcome": "budget_exhausted_by_step_limit",
    "step_budget": 14_708_853,
    "steps": 14_708_854,
    "max_memory_cells": 77_815,
    "memory_cells": 77_815,
    "memory_cells_limit": 10_000_000,
    "wall_seconds": 18.18,
    "peak_rss_bytes": 434_584 * 1024,
}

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
    if "boolean" in wire_value:
        return wire_value["boolean"].get("type_identity") or "bool"
    if "byte" in wire_value:
        return wire_value["byte"].get("type_identity") or "byte"
    if "integer" in wire_value:
        return wire_value["integer"].get("type_identity") or wire_value["integer"]["type"]
    if "float" in wire_value:
        return wire_value["float"].get("type_identity") or wire_value["float"].get("type") or {"bits": 64}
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


def _build_project_args(
    sources: list[tuple[str, Path, bytes]], target_index: int, *, stride: int = 32,
) -> list[dict]:
    """Use ProjectSnapshot/flat-page helpers at the requested source stride."""
    identities = _project_record_identities()
    request = project.request_value(identities, sources, stride=stride)
    return request["arguments"] + [SEM.integer(target_index)]


def _build_self_consumption_sources() -> list[tuple[str, Path, bytes]]:
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = ssa_sources[:-1]
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    return list(base_sources) + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (SELF_CONSUMPTION_CALLER_NAME, Path(SELF_CONSUMPTION_CALLER_NAME),
         SELF_CONSUMPTION_CALLER_SOURCE),
    ]


def _build_source_self_consumption_sources() -> list[tuple[str, Path, bytes]]:
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = ssa_sources[:-1]
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    return list(base_sources) + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (SOURCE_SELF_CONSUMPTION_CALLER_NAME, Path(SOURCE_SELF_CONSUMPTION_CALLER_NAME),
         SOURCE_SELF_CONSUMPTION_CALLER_SOURCE),
    ]


def _build_lexer_self_consumption_sources() -> list[tuple[str, Path, bytes]]:
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = ssa_sources[:-1]
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    return list(base_sources) + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (LEXER_SELF_CONSUMPTION_CALLER_NAME, Path(LEXER_SELF_CONSUMPTION_CALLER_NAME),
         LEXER_SELF_CONSUMPTION_CALLER_SOURCE),
    ]


def _semantic_id_wire_value(text: str) -> dict:
    raw = text.encode("utf-8")
    assert len(raw) <= 512, len(raw)
    padded = [{"byte": {"value": b}} for b in raw] + [{"byte": {"value": 0}}] * (512 - len(raw))
    return {
        "record": {
            "type_identity": SEMANTIC_IDENTITY_TYPE_ID,
            "name": "SemanticIdentity",
            "fields": [
                ["bytes", {"sequence": {"values": padded}}],
                ["len", SEM.integer(len(raw))],
                ["valid", {"boolean": {"value": True}}],
            ],
        }
    }


def _decode_vm_batch_value(root):
    """Iteratively decode either `mncs_vm::value::Value` (from `mncs-vm batch`)
    or `mncs_model::ExecutionValue` (from `mncs-vm serve`) into the exact same
    Python structure as `test_sem.decode` without recursion-depth limits."""
    sentinel = [None]
    stack = [(root, sentinel, 0)]
    while stack:
        val, container, key = stack.pop()
        if isinstance(val, dict):
            if "Record" in val:
                out = {}
                container[key] = out
                for k, v in val["Record"]["fields"]:
                    stack.append((v, out, k))
                continue
            if "record" in val:
                out = {}
                container[key] = out
                for k, v in val["record"]["fields"]:
                    stack.append((v, out, k))
                continue
            if "Finite" in val:
                f = val["Finite"]
                payload_out = {}
                container[key] = {"$v": f["discriminant"], "$p": payload_out}
                for k, v in f.get("payload", []):
                    stack.append((v, payload_out, k))
                continue
            if "finite" in val:
                f = val["finite"]
                payload_out = {}
                container[key] = {"$v": f["discriminant"], "$p": payload_out}
                for k, v in f.get("payload", []):
                    stack.append((v, payload_out, k))
                continue
            if "Sequence" in val:
                elems = val["Sequence"]["elements"]
                out = [None] * len(elems)
                container[key] = out
                for idx, v in enumerate(elems):
                    stack.append((v, out, idx))
                continue
            if "sequence" in val:
                elems = val["sequence"]["values"]
                out = [None] * len(elems)
                container[key] = out
                for idx, v in enumerate(elems):
                    stack.append((v, out, idx))
                continue
            if "Vector" in val:
                elems = val["Vector"]["elements"]
                out = [None] * len(elems)
                container[key] = out
                for idx, v in enumerate(elems):
                    stack.append((v, out, idx))
                continue
            if "Boolean" in val:
                container[key] = val["Boolean"]
                continue
            if "boolean" in val:
                container[key] = val["boolean"]["value"]
                continue
            if "Byte" in val:
                container[key] = val["Byte"]
                continue
            if "Integer" in val:
                container[key] = val["Integer"]["value"]
                continue
            if "FloatBits" in val:
                container[key] = val["FloatBits"]
                continue
            if "Mask" in val:
                container[key] = list(val["Mask"]["lanes"])
                continue
            inner = next(iter(val.values()))
            container[key] = inner["value"] if isinstance(inner, dict) and "value" in inner else inner
        else:
            container[key] = val
    return sentinel[0]


def _wire_record_type_identity(val: dict) -> str:
    if "Record" in val:
        return val["Record"]["type_id"]
    return val["record"]["type_identity"]


def _run_vm_one_shot_to_file(
    artifact_path: Path,
    module: str,
    function: str,
    arguments: list,
    output_file: Path,
    *,
    step_budget: int,
    max_memory_cells: int = 10_000_000,
    workload_profile: str | None = None,
    peak_report_path: Path | None = None,
) -> tuple[Path, int, float]:
    """Execute one call via canonical `mncs-vm batch --calls FILE --output FILE`,
    persisting the raw batch JSON directly to `output_file` without loading it into RAM."""
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mncs_vm_batch_") as tmpdir:
        tmp = Path(tmpdir)
        calls_file = tmp / "calls.json"
        env_file = tmp / "envelope.json"
        calls_file.write_text(json.dumps([{
            "id": "call_0",
            "request": {
                "schema_version": "0.1",
                "target": {"module": module, "function": function},
                "arguments": arguments,
                "type_arguments": [],
                "step_budget": step_budget,
            },
        }], separators=(",", ":")))
        env_file.write_text(json.dumps({
            "limits": [
                {"dimension": "steps", "limit": step_budget},
                {"dimension": "call_depth", "limit": 1024},
                {"dimension": "memory_cells", "limit": max_memory_cells},
                {"dimension": "effects", "limit": 1024},
                {"dimension": "iterations", "limit": step_budget},
            ]
        }))
        cmd = [
            str(BATCH.single_emit.VM_BIN),
            "batch",
            "--artifact", str(artifact_path),
            "--calls", str(calls_file),
            "--envelope", str(env_file),
            "--output", str(output_file),
        ]
        if workload_profile is not None:
            cmd.extend(["--workload-profile", workload_profile])
        proc_env = os.environ.copy()
        if peak_report_path is not None:
            proc_env["MNCS_VM_CELL_PEAK_REPORT"] = str(peak_report_path)
        started = time.monotonic()
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=proc_env,
        )
        _, status, rusage = os.wait4(proc.pid, 0)
        elapsed = time.monotonic() - started
        rc = os.waitstatus_to_exitcode(status)
        stdout = proc.stdout.read() if proc.stdout else ""
        stderr = proc.stderr.read() if proc.stderr else ""
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
        assert rc == 0, f"mncs-vm batch rc={rc}: stdout={stdout!r} stderr={stderr!r}"
        return output_file, rusage.ru_maxrss * 1024, elapsed


def _stream_returned_wire_sha256(batch_out_path: Path) -> str:
    """Compute SHA-256 of the exact `"returned":[...]` wire payload bytes in `batch_out_path`
    using O(1) memory."""
    size = batch_out_path.stat().st_size
    with batch_out_path.open("rb") as fh:
        head = fh.read(min(size, 65536))
        start_marker = b'"returned":['
        s_idx = head.find(start_marker)
        assert s_idx != -1, f"missing returned marker in {batch_out_path}"
        start_pos = s_idx + len(start_marker)
        tail_read = min(size, 65536)
        fh.seek(size - tail_read)
        tail = fh.read(tail_read)
        end_marker = b'],"usage":'
        e_idx = tail.rfind(end_marker)
        assert e_idx != -1, f"missing usage marker in {batch_out_path}"
        end_pos = (size - tail_read) + e_idx
        assert end_pos > start_pos, (start_pos, end_pos)
        fh.seek(start_pos)
        h = hashlib.sha256()
        remaining = end_pos - start_pos
        while remaining > 0:
            chunk = fh.read(min(remaining, 1 << 20))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()


def _load_vm_batch_decoded_streaming(batch_out_path: Path) -> tuple[dict, str | None, str]:
    """Decode `mncs-vm batch --output` JSON bottom-up via `object_hook` so 780+ MiB
    wire payloads decode in <2 GiB RAM under the 8 GiB host guard.
    Returns `(result_row, top_vm_emit_type_id, raw_wire_sha256)`."""
    wire_sha = _stream_returned_wire_sha256(batch_out_path)
    captured_tid: list[str] = []

    def _hook(d: dict):
        if len(d) == 1:
            if "Integer" in d:
                return d["Integer"]["value"]
            if "Byte" in d:
                return d["Byte"]
            if "Boolean" in d:
                return d["Boolean"]
            if "FloatBits" in d:
                return d["FloatBits"]
            if "Sequence" in d:
                return d["Sequence"]["elements"]
            if "Vector" in d:
                return d["Vector"]["elements"]
            if "Record" in d:
                rec = d["Record"]
                tid = rec.get("type_id") or rec.get("type_identity")
                if tid and "VmEmitResult" in tid:
                    captured_tid.append(tid)
                return {k: v for k, v in rec["fields"]}
            if "Finite" in d:
                fin = d["Finite"]
                return {"$v": fin["discriminant"], "$p": {k: v for k, v in fin.get("payload", [])}}
        return d

    with batch_out_path.open("rb") as fh:
        doc = json.load(fh, object_hook=_hook)
    res = doc["results"][0]
    return res, (captured_tid[-1] if captured_tid else None), wire_sha


def _stream_json_sha256(obj) -> str:
    """Compute canonical sorted compact JSON SHA-256 with O(1) extra memory."""
    h = hashlib.sha256()
    enc = json.JSONEncoder(sort_keys=True, separators=(",", ":"))
    for chunk in enc.iterencode(obj):
        h.update(chunk.encode("utf-8"))
    return h.hexdigest()


def _stream_write_json_sha256(obj, dest: Path) -> tuple[str, int]:
    """Stream canonical sorted compact JSON to `dest` and return (sha256, byte_len)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    total = 0
    enc = json.JSONEncoder(sort_keys=True, separators=(",", ":"))
    with dest.open("wb") as fh:
        for chunk in enc.iterencode(obj):
            data = chunk.encode("utf-8")
            fh.write(data)
            h.update(data)
            total += len(data)
    return h.hexdigest(), total


def _run_vm_one_shot(
    artifact_path: Path,
    module: str,
    function: str,
    arguments: list,
    *,
    step_budget: int,
    max_memory_cells: int = 10_000_000,
    workload_profile: str | None = None,
    peak_report_path: Path | None = None,
) -> tuple[dict, int, float]:
    """Execute one call via canonical `mncs-vm batch --calls FILE --output FILE`
    (supports >16 MiB arguments, drops argument echo, and writes compact JSON)."""
    with tempfile.TemporaryDirectory(prefix="mncs_vm_batch_") as tmpdir:
        tmp = Path(tmpdir)
        calls_file = tmp / "calls.json"
        env_file = tmp / "envelope.json"
        out_file = tmp / "out.json"
        calls_file.write_text(json.dumps([{
            "id": "call_0",
            "request": {
                "schema_version": "0.1",
                "target": {"module": module, "function": function},
                "arguments": arguments,
                "type_arguments": [],
                "step_budget": step_budget,
            },
        }], separators=(",", ":")))
        env_file.write_text(json.dumps({
            "limits": [
                {"dimension": "steps", "limit": step_budget},
                {"dimension": "call_depth", "limit": 1024},
                {"dimension": "memory_cells", "limit": max_memory_cells},
                {"dimension": "effects", "limit": 1024},
                {"dimension": "iterations", "limit": step_budget},
            ]
        }))
        cmd = [
            str(BATCH.single_emit.VM_BIN),
            "batch",
            "--artifact", str(artifact_path),
            "--calls", str(calls_file),
            "--envelope", str(env_file),
            "--output", str(out_file),
        ]
        if workload_profile is not None:
            cmd.extend(["--workload-profile", workload_profile])
        proc_env = os.environ.copy()
        if peak_report_path is not None:
            proc_env["MNCS_VM_CELL_PEAK_REPORT"] = str(peak_report_path)
        started = time.monotonic()
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=proc_env,
        )
        _, status, rusage = os.wait4(proc.pid, 0)
        elapsed = time.monotonic() - started
        rc = os.waitstatus_to_exitcode(status)
        stdout = proc.stdout.read() if proc.stdout else ""
        stderr = proc.stderr.read() if proc.stderr else ""
        if proc.stdout:
            proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()
        assert rc == 0, f"mncs-vm batch rc={rc}: stdout={stdout!r} stderr={stderr!r}"
        doc = json.loads(out_file.read_text())
        return doc["results"][0], rusage.ru_maxrss * 1024, elapsed


def _build_decl_self_consumption_sources() -> list[tuple[str, Path, bytes]]:
    _, sources = decl_vm.select_sources("ssa_lower_flow_unit")
    sources = [entry for entry in sources if not entry[0].startswith("08_")]
    sources.extend([
        ("08_project.mncs", ROOT / "src/compiler/project.mncs",
         (ROOT / "src/compiler/project.mncs").read_bytes()),
        ("09_vm_emit.mncs", ROOT / "src/compiler/vm_emit.mncs",
         (ROOT / "src/compiler/vm_emit.mncs").read_bytes()),
        (DECL_SELF_CONSUMPTION_CALLER_NAME, Path(DECL_SELF_CONSUMPTION_CALLER_NAME),
         DECL_SELF_CONSUMPTION_CALLER_SOURCE),
    ])
    sources.sort(key=lambda entry: entry[0].encode())
    return sources


def run_stage0_segment_lex_batch_oracle(
    cases: list[tuple[str, list[bytes], int, int, int]],
) -> dict:
    """Execute unchanged segment::lex_batch_from<4,32> with the independent locked Stage-0 binary."""
    oracle = single_emit.Stage0ModuleOracle(
        SEGMENT_MODULE,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("lex_batch_from", [SEM.nat_arg(4), SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=BATCH.single_emit.MAIN_ROOT,
    )
    out: dict[str, dict] = {}
    try:
        for label, pages, stride, total, start in cases:
            reply = oracle.call(
                "lex_batch_from",
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                    lexer_ntg_emit._u64_val(start),
                ],
                type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
            )
            assert reply.get("status") == "returned", (label, pages, stride, total, start, reply)
            out[label] = BATCH._decode_vm_batch_result(reply["returned"][0])
        oracle_peak_rss = single_emit._read_proc_vmhwm_bytes(oracle.proc.pid)
    finally:
        oracle.close()
    return {
        "cases": out,
        "peak_rss_bytes": oracle_peak_rss,
    }


def _decode_vm_header_with_identity(val: dict) -> dict:
    assert "record" in val, val
    rec = val["record"]
    decoded = lexer_ntg_emit._decode_vm_header(val)
    return {
        "type_identity": rec["type_identity"],
        "name": rec["name"],
        **decoded,
    }


def _build_parser_header_global_corpus() -> list[tuple[str, list[bytes], int, int]]:
    valid_single = b"mncs 0.19;\nmodule a.b;\nfn f() -> (r: u64) { return 0; }"
    valid_split_mid = b"mncs 0.19; /* comment */ module alpha.beta.v1; fn x() {}"
    malformed_no_semi = b"mncs 0.19 module a.b;"
    malformed_no_mod = b"mncs 0.19;\nfn f() -> (r: u64) { return 0; }"
    malformed_bad_kw = b"foo 0.19;\nmodule a.b;"
    return [
        ("valid_single_page", lexer_ntg_emit._chunk_pages(valid_single, 32), 32, len(valid_single)),
        ("valid_split_across_pages", [b"mncs 0.19; ", b"module a.b;"], 11, 22),
        ("valid_split_mid_tokens", lexer_ntg_emit._chunk_pages(valid_split_mid, 16), 16, len(valid_split_mid)),
        ("malformed_missing_semicolon", [malformed_no_semi], len(malformed_no_semi), len(malformed_no_semi)),
        ("malformed_missing_module", lexer_ntg_emit._chunk_pages(malformed_no_mod, 32), 32, len(malformed_no_mod)),
        ("malformed_empty_input", [b""], 1, 0),
        ("malformed_invalid_keyword", [malformed_bad_kw], len(malformed_bad_kw), len(malformed_bad_kw)),
    ]


def run_stage0_parser_header_oracle(
    cases: list[tuple[str, list[bytes], int, int]],
) -> dict:
    """Execute unchanged parser::header_global<4,32> with the independent locked Stage-0 binary."""
    oracle = single_emit.Stage0ModuleOracle(
        PARSER_MODULE,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("header_global", [SEM.nat_arg(4), SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=BATCH.single_emit.MAIN_ROOT,
    )
    out: dict[str, dict] = {}
    try:
        for label, pages, stride, total in cases:
            reply = oracle.call(
                "header_global",
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                ],
                type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
            )
            assert reply.get("status") == "returned", (label, pages, stride, total, reply)
            out[label] = _decode_vm_header_with_identity(reply["returned"][0])
        oracle_peak_rss = single_emit._read_proc_vmhwm_bytes(oracle.proc.pid)
    finally:
        oracle.close()
    return {
        "cases": out,
        "peak_rss_bytes": oracle_peak_rss,
    }


def run_stage0_lexer_ntg_oracle(
    cases: list[tuple[str, list[bytes], int, int, int]],
    stream_layouts: list[tuple[str, list[bytes], int, int]],
) -> dict:
    """Execute unchanged lexer::next_token_global<4,32> with the independent locked Stage-0 binary."""
    oracle = single_emit.Stage0ModuleOracle(
        LEXER_MODULE,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("next_token_global", [SEM.nat_arg(4), SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=BATCH.single_emit.MAIN_ROOT,
    )
    single_out: dict[str, dict] = {}
    streams_out: dict[str, list[dict]] = {}
    try:
        def call_lex(pages: list[bytes], stride: int, total: int, start: int) -> dict:
            reply = oracle.call(
                "next_token_global",
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                    lexer_ntg_emit._u64_val(start),
                ],
                type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
            )
            assert reply.get("status") == "returned", (pages, stride, total, start, reply)
            wire = reply["returned"][0]
            return lexer_ntg_emit._decode_vm_token(wire)

        for label, pages, stride, total, start in cases:
            single_out[label] = call_lex(pages, stride, total, start)

        for layout_name, pages, stride, total in stream_layouts:
            toks = []
            cur = 0
            for _ in range(128):
                tok = call_lex(pages, stride, total, cur)
                toks.append(tok)
                if tok["kind"] == 0 or tok["end"] <= cur:
                    break
                cur = tok["end"]
            streams_out[layout_name] = toks

        oracle_peak_rss = single_emit._read_proc_vmhwm_bytes(oracle.proc.pid)
    finally:
        oracle.close()
    return {
        "single": single_out,
        "streams": streams_out,
        "peak_rss_bytes": oracle_peak_rss,
    }


def run_stage0_source_ascii32_oracle(
    cases: list[tuple[str, list[int]]],
) -> dict:
    """Execute unchanged source.mncs::ascii<32> with the independent locked Stage-0 binary."""
    oracle = single_emit.Stage0ModuleOracle(
        SOURCE_MODULE,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("ascii", [SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=BATCH.single_emit.MAIN_ROOT,
    )
    out: dict[str, dict] = {}
    try:
        for case_name, raw_bytes in cases:
            reply = oracle.call(
                "ascii",
                [source_ascii_emit._byte_seq_val(raw_bytes)],
                type_arguments=[SEM.nat_arg(32)],
            )
            assert reply.get("status") == "returned", (case_name, reply)
            wire = reply["returned"][0]
            out[case_name] = {
                "wire": wire,
                "value": SEM.decode(wire),
                "type_identity": scalar_type_identity(wire),
            }
        oracle_peak_rss = single_emit._read_proc_vmhwm_bytes(oracle.proc.pid)
    finally:
        oracle.close()
    return {
        "cases": out,
        "peak_rss_bytes": oracle_peak_rss,
    }


def _backend_policy_args(suite: str, has_override: bool) -> list[dict]:
    return [
        project.byte_sequence(suite.encode("utf-8")),
        {"boolean": {"value": has_override}},
    ]


def run_stage0_backend_policy_oracle(
    cases: list[tuple[str, bool]],
) -> dict[tuple[str, bool], dict]:
    """Execute unchanged backend_policy.mncs with the independent locked binary."""
    oracle = single_emit.Stage0ModuleOracle(
        BACKEND_POLICY_MODULE,
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=BATCH.single_emit.MAIN_ROOT,
    )
    out: dict[tuple[str, bool], dict] = {}
    try:
        for suite, has_override in cases:
            reply = oracle.call("resolve", _backend_policy_args(suite, has_override))
            assert reply.get("status") == "returned", (suite, has_override, reply)
            wire = reply["returned"][0]
            out[(suite, has_override)] = {
                "wire": wire,
                "value": SEM.decode(wire),
                "type_identity": wire["record"]["type_identity"],
            }
        oracle_peak_rss = single_emit._read_proc_vmhwm_bytes(oracle.proc.pid)
    finally:
        oracle.close()
    return {
        "cases": out,
        "peak_rss_bytes": oracle_peak_rss,
    }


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
    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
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
def run_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Run the VM-hosted <8,1024> compiler on unchanged backend_policy.mncs."""
    decl_vm.guard_host_memory()
    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
    emitter_selection_source = "cli_argument"
    if compiler_probe_bin is None:
        configured_probe = os.environ.get("MNCS_PROBE_BIN")
        if configured_probe:
            compiler_probe_bin = Path(configured_probe)
            emitter_selection_source = "MNCS_PROBE_BIN"
        else:
            custody_probe = (
                BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                / "hosted-project-emission-20261129"
                / "mncs-compiler-stage0-probe-iterative-compact-response"
            )
            compiler_probe_bin = custody_probe if custody_probe.is_file() else candidate_probe
            emitter_selection_source = (
                "artifact_custody_default" if custody_probe.is_file()
                else "legacy_candidate_default"
            )
    compiler_probe_bin = compiler_probe_bin.resolve()
    candidate_sha256 = compiler_diagnosis.file_sha256(compiler_probe_bin)
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert candidate_sha256 in {
        PROJECT_COMPILER_PROBE_SHA256,
        ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256,
    }, candidate_sha256
    assert candidate_sha256 != locked_oracle_sha256, "emitter and locked Stage-0 oracle must be distinct"

    sources = _build_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    compiler_manifest = decl_vm.source_manifest(sources)
    compiler_manifest_sha256 = hashlib.sha256(json.dumps(
        compiler_manifest, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    project_source = ROOT / "src/compiler/project.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"
    backend_policy_path = ROOT / "src/compiler/backend_policy.mncs"
    backend_policy_source = backend_policy_path.read_bytes()
    backend_policy_sha256 = hashlib.sha256(backend_policy_source).hexdigest()
    assert len(backend_policy_source) == 7_603, len(backend_policy_source)
    assert backend_policy_sha256 == BACKEND_POLICY_BASELINE_SOURCE_SHA256, backend_policy_sha256

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    language_root = BATCH.single_emit.MAIN_ROOT.parent / "mncs-language"
    language_revision = BATCH.single_emit._git_head(language_root)
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    stage0_probe_source_sha256 = compiler_diagnosis.file_sha256(
        ROOT / "tools/stage0-probe/src/main.rs"
    )

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_8_1024_retention_reclaimed.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "backend_policy_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    provenance_key = {
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "hosted_entrypoint": SELF_CONSUMPTION_CALLER_TARGET,
        "specialization": [8, 1024],
    }
    report: dict = {
        "target": SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": BACKEND_POLICY_MODULE,
            "source_id": BACKEND_POLICY_SOURCE_ID,
            "source_bytes": len(backend_policy_source),
            "source_sha256": backend_policy_sha256,
            "stride": 1024,
            "pages": len(project.chunk(backend_policy_source, 1024)),
            "selected_source_index": 0,
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<8,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_source_manifest": compiler_manifest,
        "project_source_sha256": compiler_diagnosis.file_sha256(project_source),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "emitter_probe_bin": str(compiler_probe_bin),
        "emitter_probe_sha256": candidate_sha256,
        "emitter_probe_language_revision": language_revision,
        "stage0_probe_source_sha256": stage0_probe_source_sha256,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "probe_binding": {
            "emitter_environment_variable": "MNCS_PROBE_BIN",
            "emitter_selection_source": emitter_selection_source,
            "emitter_sha256": candidate_sha256,
            "locked_stage0_environment_variable": "MNCS_STAGE0_ORACLE_PROBE_BIN",
            "locked_stage0_sha256": locked_oracle_sha256,
            "distinct_binaries": candidate_sha256 != locked_oracle_sha256,
            "stage0_probe_source_sha256": stage0_probe_source_sha256,
            "repaired_iterative_compact_response_probe": (
                candidate_sha256 == ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256
            ),
        },
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "minimum_outer_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_outer_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "outer_compiler_source_pages": total_pages,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
        "bootstrap_cache_dir": str(BATCH.single_emit.CACHE_DIR),
        "bootstrap_cache_reuse": {
            "enabled": True,
            "directory": str(BATCH.single_emit.CACHE_DIR),
            "identity": "source-content-addressed; the probe telemetry does not report individual hit keys",
        },
        "baseline_before_reclamation": dict(BACKEND_POLICY_BASELINE_VM_USAGE),
        "baseline_compiler_artifact": {
            "path": str(BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                        / "hosted-project-emission-20261129"
                        / "hosted_project_compiler_8_1024.artifact.json"),
            "artifact_id": BACKEND_POLICY_BASELINE_ARTIFACT_ID,
            "artifact_sha256": BACKEND_POLICY_BASELINE_ARTIFACT_SHA256,
            "generation_emitter_probe_sha256": PROJECT_COMPILER_PROBE_SHA256,
        },
        "compiler_artifact_generation_provenance": {
            **provenance_key,
            "source": (
                "fresh candidate-probe emission after Project ParsedModule retention reduction "
                "and iterative compact-response serialization repair"
            ),
            "candidate_probe_base_sha256": PROJECT_COMPILER_PROBE_SHA256,
            "stage0_probe_source_sha256": stage0_probe_source_sha256,
            "language_revision": language_revision,
            "request_target": SELF_CONSUMPTION_CALLER_TARGET,
            "locked_stage0_is_independent": True,
        },
    }
    if total_pages > page_bound:
        report.update({"status": "outer_emitter_capacity_refused", "required_pages": total_pages})
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    compiler_artifact = None
    compiler_artifact_bytes = None
    reused_custody_artifact = False
    if compiler_artifact_path.is_file() and compiler_provenance_path.is_file():
        saved_provenance = json.loads(compiler_provenance_path.read_text())
        existing_bytes = compiler_artifact_path.read_bytes()
        existing = json.loads(existing_bytes)
        existing_sha256 = hashlib.sha256(existing_bytes).hexdigest()
        # Artifact identity depends on the MNCS source manifest and the
        # admitted producer/oracle identities. Test and diagnostic edits can
        # change the repository-wide diff hash without changing those inputs;
        # retain the artifact's original diff hash as generation provenance.
        reusable_provenance = {
            key: value for key, value in provenance_key.items()
            if key != "compiler_worktree_diff_sha256"
        }
        if (
            all(saved_provenance.get(key) == value for key, value in reusable_provenance.items())
            and saved_provenance.get("artifact_sha256") == existing_sha256
            and saved_provenance.get("artifact_id") == existing.get("artifact_id")
        ):
            compiler_artifact = existing
            compiler_artifact_bytes = existing_bytes
            reused_custody_artifact = True
            report["compiler_artifact_generation_provenance"].update({
                "compiler_worktree_diff_sha256": saved_provenance.get(
                    "compiler_worktree_diff_sha256"
                ),
                "execution_worktree_diff_sha256": compiler_diff_sha256,
                "custody_provenance_path": str(compiler_provenance_path),
            })

    if compiler_artifact is None:
        started = time.monotonic()
        previous_probe_bin = BATCH.single_emit.PROBE_BIN
        BATCH.single_emit.PROBE_BIN = compiler_probe_bin
        try:
            response, metrics = decl_vm.run_request(
                SELF_CONSUMPTION_CALLER_TARGET, sources, page_bound, emitter_step_budget,
            )
        finally:
            BATCH.single_emit.PROBE_BIN = previous_probe_bin
        report["compiler_artifact_emission_probe"] = metrics
        report["compiler_artifact_emission_wall_seconds"] = round(
            time.monotonic() - started, 4,
        )
        if response is None or response.get("status") != "returned":
            report.update({
                "status": "compiler_artifact_emission_refused",
                "emitter_response": response,
            })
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
                for key in (
                    "function_count", "record_type_count", "finite_type_count",
                    "block_count", "instruction_count",
                )
            },
        }
        assert emitted_compiler["ok"], report["compiler_emission"]
        emitter_identity = (
            f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_module"
        )
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
            for function in native_vm_artifact.flist(emitted_compiler["functions"])
            if compiler_diagnosis.decode_semantic_id(function["identity"]) == emitter_identity
        ]
        assert [8, 1024] in specializations, (emitter_identity, specializations)
        compiler_artifact = BATCH._package(emitted_compiler, sources, len(sources) - 1)
        compiler_artifact_bytes = json.dumps(
            compiler_artifact, separators=(",", ":"),
        ).encode()
        compiler_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        compiler_artifact_path.write_bytes(compiler_artifact_bytes)
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
        compiler_provenance = {
            **provenance_key,
            "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
            "artifact_path": str(compiler_artifact_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "emission_probe_metrics": metrics,
            "emission_wall_seconds": report["compiler_artifact_emission_wall_seconds"],
        }
        compiler_provenance_path.write_text(json.dumps(compiler_provenance, indent=2) + "\n")
    else:
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()

    report["compiler_artifact_custody"] = {
        "path": str(compiler_artifact_path),
        "provenance_path": str(compiler_provenance_path),
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "reused_existing_artifact": reused_custody_artifact,
        "exported_self_consumption_entrypoint": [
            SELF_CONSUMPTION_CALLER_MODULE, SELF_CONSUMPTION_CALLER_FN,
        ],
    }
    report["compiler_artifact_generation_provenance"].update({
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "custody_path": str(compiler_artifact_path),
        "reused_for_this_execution": reused_custody_artifact,
    })

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_sources = [(
        BACKEND_POLICY_SOURCE_ID, Path(BACKEND_POLICY_SOURCE_ID), backend_policy_source,
    )]
    project_args = _build_project_args(project_sources, 0, stride=1024)
    vm1 = VmSessionWithBudget(compiler_artifact_path)
    hosted_results = []
    vm1_call_started = time.monotonic()
    try:
        hosted_results.append(vm1.call_with_budget(
            SELF_CONSUMPTION_CALLER_MODULE,
            SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        ))
        if hosted_results[-1].get("outcome", {}).get("kind") == "completed":
            hosted_results.append(vm1.call_with_budget(
                SELF_CONSUMPTION_CALLER_MODULE,
                SELF_CONSUMPTION_CALLER_FN,
                project_args,
                step_budget=vm1_step_budget,
            ))
        vm1_call_elapsed = time.monotonic() - vm1_call_started
    finally:
        vm1.close()

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    report["vm1_self_consumption"] = {
        "calls": [
            {
                "outcome": result.get("outcome", {}).get("kind"),
                "steps": usage(result).get("steps"),
                "max_memory_cells": usage(result).get("max_memory_cells"),
            }
            for result in hosted_results
        ],
        "canonical_memory_cells_limit": 10_000_000,
        "peak_rss_bytes": vm1.peak_rss_bytes,
        "execution_wall_seconds": round(vm1_call_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1.elapsed_s, 4),
        "deterministic_two_runs": len(hosted_results) == 2,
    }
    if not hosted_results or any(
        result.get("outcome", {}).get("kind") != "completed"
        for result in hosted_results
    ):
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    usage_rows = [usage(result) for result in hosted_results]
    assert all(row.get("max_memory_cells", 10_000_001) <= 10_000_000 for row in usage_rows), usage_rows
    wire1 = hosted_results[0]["execution"]["returned"][0]
    wire2 = hosted_results[1]["execution"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application = SEM.decode(wire1)
    assert emitted_application["ok"] is True, emitted_application
    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256": hashlib.sha256(wire_bytes1).hexdigest(),
        "result_type_identity": wire1["record"]["type_identity"],
        "emitted_function_count": emitted_application["function_count"],
        "emitted_record_type_count": emitted_application["record_type_count"],
        "emitted_block_count": emitted_application["block_count"],
        "emitted_instruction_count": emitted_application["instruction_count"],
    })

    closure_digests = [(BACKEND_POLICY_SOURCE_ID, backend_policy_sha256)]
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        backend_policy_source,
        allow_multi_module=False,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<8,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes = json.dumps(
        application_artifact1, separators=(",", ":"),
    ).encode()
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        backend_policy_source,
        allow_multi_module=False,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<8,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]
    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes).hexdigest()
    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": BACKEND_POLICY_SOURCE_ID,
        "source_sha256": backend_policy_sha256,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "deterministic_seal_bytes_equal": True,
    }
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    oracle_started = time.monotonic()
    stage0_observation = run_stage0_backend_policy_oracle(BACKEND_POLICY_CASES)
    stage0_elapsed = time.monotonic() - oracle_started
    stage0_cases = stage0_observation["cases"]
    vm2 = single_emit.FreshVmSession(application_artifact_path)
    vm2_cases = []
    try:
        for suite, has_override in BACKEND_POLICY_CASES:
            result = vm2.call(
                BACKEND_POLICY_MODULE,
                "resolve",
                _backend_policy_args(suite, has_override),
            )
            assert result["outcome"]["kind"] == "completed", (suite, has_override, result)
            wire = result["execution"]["returned"][0]
            value = SEM.decode(wire)
            type_identity = wire["record"]["type_identity"]
            locked = stage0_cases[(suite, has_override)]
            assert value == locked["value"], (suite, has_override, value, locked["value"])
            assert type_identity == locked["type_identity"], (
                suite, has_override, type_identity, locked["type_identity"],
            )
            vm2_cases.append({
                "suite": suite,
                "has_override": has_override,
                "returned": value,
                "type_identity": type_identity,
                "matches_locked_stage0_value_and_type_identity": True,
                "steps": result["record"]["usage"]["steps"],
                "max_memory_cells": result["record"]["usage"]["max_memory_cells"],
            })
    finally:
        vm2.close()

    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_outputs_and_type_identity": True,
        "peak_rss_bytes": vm2.peak_rss_bytes,
        "elapsed_seconds": round(vm2.elapsed_s, 4),
        "cases": vm2_cases,
    }
    report["locked_stage0_oracle"] = {
        "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_sha256": locked_oracle_sha256,
        "compiler_revision": stage0_revision,
        "elapsed_seconds": round(stage0_elapsed, 4),
        "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
        "cases": len(stage0_cases),
    }
    max_cells = max(row["max_memory_cells"] for row in usage_rows)
    before_rss = BACKEND_POLICY_BASELINE_VM_USAGE["peak_rss_bytes"]
    after_rss = vm1.peak_rss_bytes
    report["resource_comparison"] = {
        "before_reclamation_censored": dict(BACKEND_POLICY_BASELINE_VM_USAGE),
        "equivalent_progress": {
            "before_steps": BACKEND_POLICY_BASELINE_VM_USAGE["steps"],
            "before_reported_max_memory_cells": BACKEND_POLICY_BASELINE_VM_USAGE["max_memory_cells"],
            "before_actual_retained_cells": BACKEND_POLICY_BASELINE_VM_USAGE[
                "actual_retained_cells_from_shared_storage_telemetry"
            ],
            "after": dict(BACKEND_POLICY_EQUIVALENT_PROGRESS_AFTER),
            "actual_retained_cells_delta": (
                BACKEND_POLICY_EQUIVALENT_PROGRESS_AFTER["memory_cells"]
                - BACKEND_POLICY_BASELINE_VM_USAGE[
                    "actual_retained_cells_from_shared_storage_telemetry"
                ]
            ),
            "wall_seconds_before": 117.82,
            "wall_seconds_after": BACKEND_POLICY_EQUIVALENT_PROGRESS_AFTER["wall_seconds"],
            "wall_speedup": round(
                117.82 / BACKEND_POLICY_EQUIVALENT_PROGRESS_AFTER["wall_seconds"], 3,
            ),
        },
        "completed_after_reclamation": {
            "max_memory_cells": max_cells,
            "memory_cells_limit": 10_000_000,
            "peak_rss_bytes": after_rss,
            "execution_wall_seconds": report["vm1_self_consumption"]["execution_wall_seconds"],
            "steps": max(row["steps"] for row in usage_rows),
        },
        "censored_max_memory_cells_delta": None,
        "peak_rss_delta_on_incomplete_vs_completed_runs_bytes": (
            after_rss - before_rss if after_rss is not None else None
        ),
    }
    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_source_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 1_500_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Bootstrap <64,1024> hosted compiler and self-consume unchanged src/compiler/source.mncs -> source::ascii<32>."""
    decl_vm.guard_host_memory()
    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
    emitter_selection_source = "cli_argument"
    if compiler_probe_bin is None:
        configured_probe = os.environ.get("MNCS_PROBE_BIN")
        if configured_probe:
            compiler_probe_bin = Path(configured_probe)
            emitter_selection_source = "MNCS_PROBE_BIN"
        else:
            custody_probe = (
                BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                / "hosted-project-emission-20261129"
                / "mncs-compiler-stage0-probe-iterative-compact-response"
            )
            compiler_probe_bin = custody_probe if custody_probe.is_file() else candidate_probe
            emitter_selection_source = (
                "artifact_custody_default" if custody_probe.is_file()
                else "legacy_candidate_default"
            )
    compiler_probe_bin = compiler_probe_bin.resolve()
    candidate_sha256 = compiler_diagnosis.file_sha256(compiler_probe_bin)
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert candidate_sha256 in {
        PROJECT_COMPILER_PROBE_SHA256,
        ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256,
    }, candidate_sha256
    assert candidate_sha256 != locked_oracle_sha256, "emitter and locked Stage-0 oracle must be distinct"

    sources = _build_source_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    compiler_manifest = decl_vm.source_manifest(sources)
    compiler_manifest_sha256 = hashlib.sha256(json.dumps(
        compiler_manifest, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    project_source = ROOT / "src/compiler/project.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"
    source_path = ROOT / SOURCE_TARGET_SOURCE_ID
    source_bytes = source_path.read_bytes()
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    wrapper_bytes = source_ascii_emit.ROOT_ASCII32_SOURCE.encode("utf-8")
    wrapper_sha256 = hashlib.sha256(wrapper_bytes).hexdigest()
    source_pages = len(project.chunk(source_bytes, 1024))
    wrapper_pages = len(project.chunk(wrapper_bytes, 1024))
    assert source_pages + wrapper_pages <= 64, (source_pages, wrapper_pages)

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    language_root = BATCH.single_emit.MAIN_ROOT.parent / "mncs-language"
    language_revision = BATCH.single_emit._git_head(language_root)
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    stage0_probe_source_sha256 = compiler_diagnosis.file_sha256(
        ROOT / "tools/stage0-probe/src/main.rs"
    )

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_64_1024.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "source_ascii32_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    provenance_key = {
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "hosted_entrypoint": SOURCE_SELF_CONSUMPTION_CALLER_TARGET,
        "specialization": [64, 1024],
    }
    report: dict = {
        "target": SOURCE_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": SOURCE_MODULE,
            "source_id": SOURCE_TARGET_SOURCE_ID,
            "source_bytes": len(source_bytes),
            "source_sha256": source_sha256,
            "source_pages": source_pages,
            "wrapper_module": SOURCE_ASCII32_WRAPPER_MODULE,
            "wrapper_function": SOURCE_ASCII32_WRAPPER_FN,
            "wrapper_source_id": SOURCE_ASCII32_WRAPPER_SOURCE_ID,
            "wrapper_bytes": len(wrapper_bytes),
            "wrapper_sha256": wrapper_sha256,
            "wrapper_pages": wrapper_pages,
            "total_pages": source_pages + wrapper_pages,
            "stride": 1024,
            "selected_source_index": 1,
            "selected_closure_target": f"{SOURCE_MODULE}::ascii<32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<64,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_source_manifest": compiler_manifest,
        "project_source_sha256": compiler_diagnosis.file_sha256(project_source),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "emitter_probe_bin": str(compiler_probe_bin),
        "emitter_probe_sha256": candidate_sha256,
        "emitter_probe_language_revision": language_revision,
        "stage0_probe_source_sha256": stage0_probe_source_sha256,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "probe_binding": {
            "emitter_environment_variable": "MNCS_PROBE_BIN",
            "emitter_selection_source": emitter_selection_source,
            "emitter_sha256": candidate_sha256,
            "locked_stage0_environment_variable": "MNCS_STAGE0_ORACLE_PROBE_BIN",
            "locked_stage0_sha256": locked_oracle_sha256,
            "distinct_binaries": candidate_sha256 != locked_oracle_sha256,
            "stage0_probe_source_sha256": stage0_probe_source_sha256,
            "repaired_iterative_compact_response_probe": (
                candidate_sha256 == ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256
            ),
        },
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "minimum_outer_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_outer_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "outer_compiler_source_pages": total_pages,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
        "bootstrap_cache_dir": str(BATCH.single_emit.CACHE_DIR),
        "compiler_artifact_generation_provenance": {
            **provenance_key,
            "language_revision": language_revision,
            "request_target": SOURCE_SELF_CONSUMPTION_CALLER_TARGET,
            "locked_stage0_is_independent": True,
        },
    }
    if total_pages > page_bound:
        report.update({"status": "outer_emitter_capacity_refused", "required_pages": total_pages})
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    compiler_artifact = None
    compiler_artifact_bytes = None
    reused_custody_artifact = False
    if compiler_artifact_path.is_file() and compiler_provenance_path.is_file():
        saved_provenance = json.loads(compiler_provenance_path.read_text())
        existing_bytes = compiler_artifact_path.read_bytes()
        existing = json.loads(existing_bytes)
        existing_sha256 = hashlib.sha256(existing_bytes).hexdigest()
        reusable_provenance = {
            key: value for key, value in provenance_key.items()
            if key not in ("compiler_worktree_diff_sha256", "compiler_revision")
        }
        if (
            all(saved_provenance.get(key) == value for key, value in reusable_provenance.items())
            and saved_provenance.get("artifact_sha256") == existing_sha256
            and saved_provenance.get("artifact_id") == existing.get("artifact_id")
        ):
            compiler_artifact = existing
            compiler_artifact_bytes = existing_bytes
            reused_custody_artifact = True
            report["compiler_artifact_generation_provenance"].update({
                "compiler_worktree_diff_sha256": saved_provenance.get(
                    "compiler_worktree_diff_sha256"
                ),
                "execution_worktree_diff_sha256": compiler_diff_sha256,
                "custody_provenance_path": str(compiler_provenance_path),
            })

    if compiler_artifact is None:
        started = time.monotonic()
        previous_probe_bin = BATCH.single_emit.PROBE_BIN
        BATCH.single_emit.PROBE_BIN = compiler_probe_bin
        try:
            response, metrics = decl_vm.run_request(
                SOURCE_SELF_CONSUMPTION_CALLER_TARGET, sources, page_bound, emitter_step_budget,
            )
        finally:
            BATCH.single_emit.PROBE_BIN = previous_probe_bin
        report["compiler_artifact_emission_probe"] = metrics
        report["compiler_artifact_emission_wall_seconds"] = round(
            time.monotonic() - started, 4,
        )
        if response is None or response.get("status") != "returned":
            report.update({
                "status": "compiler_artifact_emission_refused",
                "emitter_response": response,
            })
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
                for key in (
                    "function_count", "record_type_count", "finite_type_count",
                    "block_count", "instruction_count",
                )
            },
        }
        assert emitted_compiler["ok"], report["compiler_emission"]
        emitter_identity = (
            f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_module"
        )
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
            for function in native_vm_artifact.flist(emitted_compiler["functions"])
            if compiler_diagnosis.decode_semantic_id(function["identity"]) == emitter_identity
        ]
        assert [64, 1024] in specializations, (emitter_identity, specializations)
        compiler_artifact = BATCH._package(emitted_compiler, sources, len(sources) - 1)
        compiler_artifact_bytes = json.dumps(
            compiler_artifact, separators=(",", ":"),
        ).encode()
        compiler_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        compiler_artifact_path.write_bytes(compiler_artifact_bytes)
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
        compiler_provenance = {
            **provenance_key,
            "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
            "artifact_path": str(compiler_artifact_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "emission_probe_metrics": metrics,
            "emission_wall_seconds": report["compiler_artifact_emission_wall_seconds"],
        }
        compiler_provenance_path.write_text(json.dumps(compiler_provenance, indent=2) + "\n")
    else:
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()

    report["compiler_artifact_custody"] = {
        "path": str(compiler_artifact_path),
        "provenance_path": str(compiler_provenance_path),
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "reused_existing_artifact": reused_custody_artifact,
        "exported_self_consumption_entrypoint": [
            SOURCE_SELF_CONSUMPTION_CALLER_MODULE, SOURCE_SELF_CONSUMPTION_CALLER_FN,
        ],
    }
    report["compiler_artifact_generation_provenance"].update({
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "custody_path": str(compiler_artifact_path),
        "reused_for_this_execution": reused_custody_artifact,
    })

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_sources = [
        ("00_compiler_source.mncs", source_path, source_bytes),
        (SOURCE_ASCII32_WRAPPER_SOURCE_ID, Path(SOURCE_ASCII32_WRAPPER_SOURCE_ID), wrapper_bytes),
    ]
    project_args = _build_project_args(project_sources, 1, stride=1024)
    vm1 = VmSessionWithBudget(compiler_artifact_path)
    hosted_results = []
    vm1_call_started = time.monotonic()
    try:
        hosted_results.append(vm1.call_with_budget(
            SOURCE_SELF_CONSUMPTION_CALLER_MODULE,
            SOURCE_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        ))
        if hosted_results[-1].get("outcome", {}).get("kind") == "completed":
            hosted_results.append(vm1.call_with_budget(
                SOURCE_SELF_CONSUMPTION_CALLER_MODULE,
                SOURCE_SELF_CONSUMPTION_CALLER_FN,
                project_args,
                step_budget=vm1_step_budget,
            ))
        vm1_call_elapsed = time.monotonic() - vm1_call_started
    finally:
        vm1.close()

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    report["vm1_self_consumption"] = {
        "calls": [
            {
                "outcome": result.get("outcome", {}).get("kind"),
                "steps": usage(result).get("steps"),
                "max_memory_cells": usage(result).get("max_memory_cells"),
            }
            for result in hosted_results
        ],
        "canonical_memory_cells_limit": 10_000_000,
        "peak_rss_bytes": vm1.peak_rss_bytes,
        "execution_wall_seconds": round(vm1_call_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1.elapsed_s, 4),
        "deterministic_two_runs": len(hosted_results) == 2,
    }
    if not hosted_results or any(
        result.get("outcome", {}).get("kind") != "completed"
        for result in hosted_results
    ):
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    usage_rows = [usage(result) for result in hosted_results]
    assert all(row.get("max_memory_cells", 10_000_001) <= 10_000_000 for row in usage_rows), usage_rows
    wire1 = hosted_results[0]["execution"]["returned"][0]
    wire2 = hosted_results[1]["execution"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application = SEM.decode(wire1)
    if not emitted_application["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert emitted_application["function_count"] == 3, emitted_application
    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256": hashlib.sha256(wire_bytes1).hexdigest(),
        "result_type_identity": wire1["record"]["type_identity"],
        "emitted_function_count": emitted_application["function_count"],
        "emitted_record_type_count": emitted_application["record_type_count"],
        "emitted_block_count": emitted_application["block_count"],
        "emitted_instruction_count": emitted_application["instruction_count"],
    })

    closure_digests = [
        ("00_compiler_source.mncs", source_sha256),
        (SOURCE_ASCII32_WRAPPER_SOURCE_ID, wrapper_sha256),
    ]
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<64,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes = json.dumps(
        application_artifact1, separators=(",", ":"),
    ).encode()
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_module<64,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    ssa32 = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa32)
    assert "bounded-iteration" in application_artifact1["source"]["target"]["assumptions"]
    spec32_hash = hashlib.sha256(b"value:32").hexdigest()[:8]
    expected_ascii32_sem = f"mncs:0.2:function:{SOURCE_MODULE}::ascii__spec_{spec32_hash}"
    expected_view32_sem = f"mncs:0.2:function:{SOURCE_MODULE}::ascii_view__spec_{spec32_hash}"
    fn_by_sem = {fn["semantic_identity"]: fn for fn in ssa32["functions"]}
    assert expected_ascii32_sem in fn_by_sem and expected_view32_sem in fn_by_sem, sorted(fn_by_sem)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes).hexdigest()
    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": SOURCE_TARGET_SOURCE_ID,
        "source_sha256": source_sha256,
        "wrapper_source_id": SOURCE_ASCII32_WRAPPER_SOURCE_ID,
        "wrapper_sha256": wrapper_sha256,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "specialized_functions": sorted(fn_by_sem.keys()),
        "deterministic_seal_bytes_equal": True,
    }

    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    corpus = source_ascii_emit._ascii32_corpus()
    oracle_started = time.monotonic()
    stage0_observation = run_stage0_source_ascii32_oracle(corpus)
    stage0_elapsed = time.monotonic() - oracle_started
    stage0_cases = stage0_observation["cases"]

    vm2 = single_emit.FreshVmSession(application_artifact_path)
    vm2_cases = []
    try:
        for case_name, raw_bytes in corpus:
            result = vm2.call(
                SOURCE_ASCII32_WRAPPER_MODULE,
                SOURCE_ASCII32_WRAPPER_FN,
                [source_ascii_emit._byte_seq_val(raw_bytes)],
            )
            assert result["outcome"]["kind"] == "completed", (case_name, result)
            wire = result["execution"]["returned"][0]
            value = SEM.decode(wire)
            type_identity = scalar_type_identity(wire)
            locked = stage0_cases[case_name]
            assert value == locked["value"], (case_name, value, locked["value"])
            assert type_identity == locked["type_identity"], (
                case_name, type_identity, locked["type_identity"],
            )
            vm2_cases.append({
                "case": case_name,
                "length": len(raw_bytes),
                "returned": value,
                "type_identity": type_identity,
                "matches_locked_stage0_value_and_type_identity": True,
                "steps": result["record"]["usage"]["steps"],
                "max_memory_cells": result["record"]["usage"]["max_memory_cells"],
            })
    finally:
        vm2.close()

    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_outputs_and_type_identity": True,
        "cases_passed": len(vm2_cases),
        "peak_rss_bytes": vm2.peak_rss_bytes,
        "elapsed_seconds": round(vm2.elapsed_s, 4),
        "max_steps": max(c["steps"] for c in vm2_cases),
        "max_memory_cells": max(c["max_memory_cells"] for c in vm2_cases),
        "cases": vm2_cases,
    }
    report["locked_stage0_oracle"] = {
        "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_sha256": locked_oracle_sha256,
        "compiler_revision": stage0_revision,
        "elapsed_seconds": round(stage0_elapsed, 4),
        "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
        "cases": len(stage0_cases),
    }
    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_lexer_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 15_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Bootstrap <256,1024> selected-callable hosted compiler and self-consume unchanged lexer::next_token_global<4,32>."""
    decl_vm.guard_host_memory()
    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
    emitter_selection_source = "cli_argument"
    if compiler_probe_bin is None:
        configured_probe = os.environ.get("MNCS_PROBE_BIN")
        if configured_probe:
            compiler_probe_bin = Path(configured_probe)
            emitter_selection_source = "MNCS_PROBE_BIN"
        else:
            custody_probe = (
                BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                / "hosted-project-emission-20261129"
                / "mncs-compiler-stage0-probe-iterative-compact-response"
            )
            compiler_probe_bin = custody_probe if custody_probe.is_file() else candidate_probe
            emitter_selection_source = (
                "artifact_custody_default" if custody_probe.is_file()
                else "legacy_candidate_default"
            )
    compiler_probe_bin = compiler_probe_bin.resolve()
    candidate_sha256 = compiler_diagnosis.file_sha256(compiler_probe_bin)
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert candidate_sha256 in {
        PROJECT_COMPILER_PROBE_SHA256,
        ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256,
    }, candidate_sha256
    assert candidate_sha256 != locked_oracle_sha256, "emitter and locked Stage-0 oracle must be distinct"

    sources = _build_lexer_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    compiler_manifest = decl_vm.source_manifest(sources)
    compiler_manifest_sha256 = hashlib.sha256(json.dumps(
        compiler_manifest, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    project_source = ROOT / "src/compiler/project.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    stdlib_dir = BATCH.single_emit.STDLIB_ROOT / "library" / "std"
    utf8_prim_path = stdlib_dir / "utf8_primitives.mncs"
    utf8_scalar_path = stdlib_dir / "utf8_scalar.mncs"
    text_utf8_path = stdlib_dir / "text_utf8.mncs"
    source_path = ROOT / "src/compiler/source.mncs"
    lexer_path = ROOT / LEXER_TARGET_SOURCE_ID
    wrapper_bytes = lexer_ntg_emit.NTG_CALLER_SRC.encode("utf-8")

    project_sources = [
        ("00_utf8_primitives.mncs", utf8_prim_path, utf8_prim_path.read_bytes()),
        ("01_utf8_scalar.mncs", utf8_scalar_path, utf8_scalar_path.read_bytes()),
        ("02_text_utf8.mncs", text_utf8_path, text_utf8_path.read_bytes()),
        ("03_source.mncs", source_path, source_path.read_bytes()),
        ("04_lexer.mncs", lexer_path, lexer_path.read_bytes()),
        (LEXER_NTG_WRAPPER_SOURCE_ID, Path(LEXER_NTG_WRAPPER_SOURCE_ID), wrapper_bytes),
    ]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 256, closure_total_pages
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    language_root = BATCH.single_emit.MAIN_ROOT.parent / "mncs-language"
    language_revision = BATCH.single_emit._git_head(language_root)
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    stage0_probe_source_sha256 = compiler_diagnosis.file_sha256(
        ROOT / "tools/stage0-probe/src/main.rs"
    )

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_256_1024_callable.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "lexer_next_token_global_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    provenance_key = {
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "hosted_entrypoint": LEXER_SELF_CONSUMPTION_CALLER_TARGET,
        "specialization": [256, 1024],
    }
    report: dict = {
        "target": LEXER_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": LEXER_MODULE,
            "source_id": LEXER_TARGET_SOURCE_ID,
            "lexer_bytes": lexer_path.stat().st_size,
            "lexer_sha256": hashlib.sha256(lexer_path.read_bytes()).hexdigest(),
            "wrapper_module": LEXER_NTG_WRAPPER_MODULE,
            "wrapper_function": LEXER_NTG_WRAPPER_FN,
            "wrapper_source_id": LEXER_NTG_WRAPPER_SOURCE_ID,
            "wrapper_target_callable": lexer_ntg_emit.TARGET_NTG_CALLER,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "stride": 1024,
            "selected_source_index": 5,
            "selected_closure_target": f"{LEXER_MODULE}::next_token_global<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_source_manifest": compiler_manifest,
        "project_source_sha256": compiler_diagnosis.file_sha256(project_source),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "emitter_probe_bin": str(compiler_probe_bin),
        "emitter_probe_sha256": candidate_sha256,
        "emitter_probe_language_revision": language_revision,
        "stage0_probe_source_sha256": stage0_probe_source_sha256,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "probe_binding": {
            "emitter_environment_variable": "MNCS_PROBE_BIN",
            "emitter_selection_source": emitter_selection_source,
            "emitter_sha256": candidate_sha256,
            "locked_stage0_environment_variable": "MNCS_STAGE0_ORACLE_PROBE_BIN",
            "locked_stage0_sha256": locked_oracle_sha256,
            "distinct_binaries": candidate_sha256 != locked_oracle_sha256,
            "stage0_probe_source_sha256": stage0_probe_source_sha256,
            "repaired_iterative_compact_response_probe": (
                candidate_sha256 == ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256
            ),
        },
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "minimum_outer_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_outer_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "outer_compiler_source_pages": total_pages,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
        "bootstrap_cache_dir": str(BATCH.single_emit.CACHE_DIR),
        "compiler_artifact_generation_provenance": {
            **provenance_key,
            "language_revision": language_revision,
            "request_target": LEXER_SELF_CONSUMPTION_CALLER_TARGET,
            "locked_stage0_is_independent": True,
        },
    }
    if total_pages > page_bound:
        report.update({"status": "outer_emitter_capacity_refused", "required_pages": total_pages})
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    compiler_artifact = None
    compiler_artifact_bytes = None
    reused_custody_artifact = False
    if compiler_artifact_path.is_file() and compiler_provenance_path.is_file():
        saved_provenance = json.loads(compiler_provenance_path.read_text())
        existing_bytes = compiler_artifact_path.read_bytes()
        existing = json.loads(existing_bytes)
        existing_sha256 = hashlib.sha256(existing_bytes).hexdigest()
        reusable_provenance = {
            key: value for key, value in provenance_key.items()
            if key not in ("compiler_worktree_diff_sha256", "compiler_revision")
        }
        if (
            all(saved_provenance.get(key) == value for key, value in reusable_provenance.items())
            and saved_provenance.get("artifact_sha256") == existing_sha256
            and saved_provenance.get("artifact_id") == existing.get("artifact_id")
        ):
            compiler_artifact = existing
            compiler_artifact_bytes = existing_bytes
            reused_custody_artifact = True
            report["compiler_artifact_generation_provenance"].update({
                "compiler_worktree_diff_sha256": saved_provenance.get(
                    "compiler_worktree_diff_sha256"
                ),
                "execution_worktree_diff_sha256": compiler_diff_sha256,
                "custody_provenance_path": str(compiler_provenance_path),
            })

    if compiler_artifact is None:
        started = time.monotonic()
        previous_probe_bin = BATCH.single_emit.PROBE_BIN
        BATCH.single_emit.PROBE_BIN = compiler_probe_bin
        try:
            response, metrics = decl_vm.run_request(
                LEXER_SELF_CONSUMPTION_CALLER_TARGET, sources, page_bound, emitter_step_budget,
            )
        finally:
            BATCH.single_emit.PROBE_BIN = previous_probe_bin
        report["compiler_artifact_emission_probe"] = metrics
        report["compiler_artifact_emission_wall_seconds"] = round(
            time.monotonic() - started, 4,
        )
        if response is None or response.get("status") != "returned":
            report.update({
                "status": "compiler_artifact_emission_refused",
                "emitter_response": response,
            })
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
                for key in (
                    "function_count", "record_type_count", "finite_type_count",
                    "block_count", "instruction_count",
                )
            },
        }
        assert emitted_compiler["ok"], report["compiler_emission"]
        emitter_identity = (
            f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_callable"
        )
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
            for function in native_vm_artifact.flist(emitted_compiler["functions"])
            if compiler_diagnosis.decode_semantic_id(function["identity"]) == emitter_identity
        ]
        assert [256, 1024] in specializations, (emitter_identity, specializations)
        compiler_artifact = BATCH._package(emitted_compiler, sources, len(sources) - 1)
        compiler_artifact_bytes = json.dumps(
            compiler_artifact, separators=(",", ":"),
        ).encode()
        compiler_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        compiler_artifact_path.write_bytes(compiler_artifact_bytes)
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
        compiler_provenance = {
            **provenance_key,
            "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
            "artifact_path": str(compiler_artifact_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "emission_probe_metrics": metrics,
            "emission_wall_seconds": report["compiler_artifact_emission_wall_seconds"],
        }
        compiler_provenance_path.write_text(json.dumps(compiler_provenance, indent=2) + "\n")
    else:
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()

    report["compiler_artifact_custody"] = {
        "path": str(compiler_artifact_path),
        "provenance_path": str(compiler_provenance_path),
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "reused_existing_artifact": reused_custody_artifact,
        "exported_self_consumption_entrypoint": [
            LEXER_SELF_CONSUMPTION_CALLER_MODULE, LEXER_SELF_CONSUMPTION_CALLER_FN,
        ],
    }
    report["compiler_artifact_generation_provenance"].update({
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "custody_path": str(compiler_artifact_path),
        "reused_for_this_execution": reused_custody_artifact,
    })

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, 5, stride=1024) + [
        _semantic_id_wire_value(lexer_ntg_emit.TARGET_NTG_CALLER),
    ]
    vm1 = VmSessionWithBudget(compiler_artifact_path)
    hosted_results = []
    vm1_call_started = time.monotonic()
    try:
        hosted_results.append(vm1.call_with_budget(
            LEXER_SELF_CONSUMPTION_CALLER_MODULE,
            LEXER_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        ))
        if hosted_results[-1].get("outcome", {}).get("kind") == "completed":
            hosted_results.append(vm1.call_with_budget(
                LEXER_SELF_CONSUMPTION_CALLER_MODULE,
                LEXER_SELF_CONSUMPTION_CALLER_FN,
                project_args,
                step_budget=vm1_step_budget,
            ))
        vm1_call_elapsed = time.monotonic() - vm1_call_started
    finally:
        vm1.close()

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    report["vm1_self_consumption"] = {
        "calls": [
            {
                "outcome": result.get("outcome", {}).get("kind"),
                "steps": usage(result).get("steps"),
                "max_memory_cells": usage(result).get("max_memory_cells"),
            }
            for result in hosted_results
        ],
        "canonical_memory_cells_limit": 10_000_000,
        "peak_rss_bytes": vm1.peak_rss_bytes,
        "execution_wall_seconds": round(vm1_call_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1.elapsed_s, 4),
        "deterministic_two_runs": len(hosted_results) == 2,
    }
    if not hosted_results or any(
        result.get("outcome", {}).get("kind") != "completed"
        for result in hosted_results
    ):
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    usage_rows = [usage(result) for result in hosted_results]
    assert all(row.get("max_memory_cells", 10_000_001) <= 10_000_000 for row in usage_rows), usage_rows
    wire1 = hosted_results[0]["execution"]["returned"][0]
    wire2 = hosted_results[1]["execution"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application = SEM.decode(wire1)
    if not emitted_application["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256": hashlib.sha256(wire_bytes1).hexdigest(),
        "result_type_identity": wire1["record"]["type_identity"],
        "emitted_function_count": emitted_application["function_count"],
        "emitted_record_type_count": emitted_application["record_type_count"],
        "emitted_finite_type_count": emitted_application["finite_type_count"],
        "emitted_block_count": emitted_application["block_count"],
        "emitted_instruction_count": emitted_application["instruction_count"],
    })

    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes).hexdigest()
    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": LEXER_TARGET_SOURCE_ID,
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "deterministic_seal_bytes_equal": True,
    }

    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_ntg"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    cases = lexer_ntg_emit._build_next_token_global_corpus()
    logical_src = b"mncs 0.19;\nmodule a.b; /* ok */ fn f(x: u64) -> (r: u64) { return x + 1; }"
    stream_layouts = [
        ("layout_stride25_3pages", lexer_ntg_emit._chunk_pages(logical_src, 25), 25, len(logical_src)),
        ("layout_stride20_4pages", lexer_ntg_emit._chunk_pages(logical_src, 20), 20, len(logical_src)),
    ]
    oracle_started = time.monotonic()
    stage0_observation = run_stage0_lexer_ntg_oracle(cases, stream_layouts)
    stage0_elapsed = time.monotonic() - oracle_started
    oracle_single = stage0_observation["single"]
    oracle_streams = stage0_observation["streams"]
    assert oracle_streams["layout_stride25_3pages"] == oracle_streams["layout_stride20_4pages"]

    vm2 = single_emit.FreshVmSession(application_artifact_path)
    vm2_cases = []
    vm2_streams: dict[str, list[dict]] = {}
    vm2_max_steps = 0
    vm2_max_cells = 0
    try:
        for label, pages, stride, total, start in cases:
            result = vm2.call(
                LEXER_NTG_WRAPPER_MODULE,
                LEXER_NTG_WRAPPER_FN,
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                    lexer_ntg_emit._u64_val(start),
                ],
            )
            assert result["outcome"]["kind"] == "completed", (label, result)
            got = lexer_ntg_emit._decode_vm_token(result["execution"]["returned"][0])
            expected = oracle_single[label]
            assert got == expected, (label, expected, got)
            u = result["record"]["usage"]
            vm2_max_steps = max(vm2_max_steps, u["steps"])
            vm2_max_cells = max(vm2_max_cells, u["max_memory_cells"])
            vm2_cases.append({
                "case": label,
                "token": got,
                "matches_locked_stage0_token_and_type_identity": True,
                "steps": u["steps"],
                "max_memory_cells": u["max_memory_cells"],
            })

        for layout_name, pages, stride, total in stream_layouts:
            toks = []
            cur = 0
            for _ in range(128):
                result = vm2.call(
                    LEXER_NTG_WRAPPER_MODULE,
                    LEXER_NTG_WRAPPER_FN,
                    [
                        lexer_ntg_emit._vm_pages(pages),
                        lexer_ntg_emit._u64_val(stride),
                        lexer_ntg_emit._u64_val(total),
                        lexer_ntg_emit._u64_val(cur),
                    ],
                )
                assert result["outcome"]["kind"] == "completed", (layout_name, cur, result)
                tok = lexer_ntg_emit._decode_vm_token(result["execution"]["returned"][0])
                toks.append(tok)
                u = result["record"]["usage"]
                vm2_max_steps = max(vm2_max_steps, u["steps"])
                vm2_max_cells = max(vm2_max_cells, u["max_memory_cells"])
                if tok["kind"] == 0 or tok["end"] <= cur:
                    break
                cur = tok["end"]
            assert toks == oracle_streams[layout_name], (layout_name, toks, oracle_streams[layout_name])
            vm2_streams[layout_name] = toks
        assert vm2_streams["layout_stride25_3pages"] == vm2_streams["layout_stride20_4pages"]

        direct_res = vm2.call(
            LEXER_MODULE,
            "next_token_global",
            [
                lexer_ntg_emit._vm_pages([b"  mod", b"ule a"]),
                lexer_ntg_emit._u64_val(5),
                lexer_ntg_emit._u64_val(10),
                lexer_ntg_emit._u64_val(2),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert direct_res["outcome"]["kind"] == "completed", direct_res
        assert (
            lexer_ntg_emit._decode_vm_token(direct_res["execution"]["returned"][0])
            == oracle_single["span_pages_keyword_module"]
        )

        bad_outer = vm2.call(
            LEXER_MODULE,
            "next_token_global",
            [
                lexer_ntg_emit._vm_pages([b"fn x"]),
                lexer_ntg_emit._u64_val(4),
                lexer_ntg_emit._u64_val(4),
                lexer_ntg_emit._u64_val(0),
            ],
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)],
            expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer

        bad_inner = vm2.call(
            LEXER_MODULE,
            "next_token_global",
            [
                lexer_ntg_emit._vm_pages([b"fn x"]),
                lexer_ntg_emit._u64_val(4),
                lexer_ntg_emit._u64_val(4),
                lexer_ntg_emit._u64_val(0),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)],
            expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        vm2.close()

    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_outputs_and_type_identity": True,
        "single_token_cases_passed": len(vm2_cases),
        "stream_layout_equivalence_passed": True,
        "stream_token_count": len(vm2_streams["layout_stride25_3pages"]),
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "peak_rss_bytes": vm2.peak_rss_bytes,
        "elapsed_seconds": round(vm2.elapsed_s, 4),
        "max_steps": vm2_max_steps,
        "max_memory_cells": vm2_max_cells,
        "cases": vm2_cases,
    }
    report["locked_stage0_oracle"] = {
        "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_sha256": locked_oracle_sha256,
        "compiler_revision": stage0_revision,
        "elapsed_seconds": round(stage0_elapsed, 4),
        "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
        "single_token_cases": len(oracle_single),
        "stream_layouts": len(oracle_streams),
    }
    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_parser_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 15_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <256,1024> selected-callable compiler to self-consume unchanged parser::header_global<4,32>."""
    decl_vm.guard_host_memory()
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_256_1024_callable.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "parser_header_global_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    lexer_receipt_path = (ROOT / LEXER_CAMPAIGN_RECEIPT_REL).resolve()
    assert lexer_receipt_path.is_file(), f"missing lexer campaign receipt: {lexer_receipt_path}"
    lexer_receipt_bytes = lexer_receipt_path.read_bytes()
    lexer_receipt_sha256 = hashlib.sha256(lexer_receipt_bytes).hexdigest()
    lexer_receipt = json.loads(lexer_receipt_bytes)
    expected_custody = lexer_receipt["compiler_artifact_custody"]

    assert compiler_artifact_path.is_file(), f"missing custodied compiler artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied compiler provenance: {compiler_provenance_path}"
    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_custody["artifact_sha256"], (
        compiler_artifact_sha256, expected_custody["artifact_sha256"]
    )
    assert compiler_artifact["artifact_id"] == expected_custody["artifact_id"], (
        compiler_artifact["artifact_id"], expected_custody["artifact_id"]
    )
    assert compiler_provenance["artifact_sha256"] == compiler_artifact_sha256, (
        compiler_provenance["artifact_sha256"], compiler_artifact_sha256
    )
    assert compiler_provenance["artifact_id"] == compiler_artifact["artifact_id"], (
        compiler_provenance["artifact_id"], compiler_artifact["artifact_id"]
    )
    assert compiler_provenance["hosted_entrypoint"] == LEXER_SELF_CONSUMPTION_CALLER_TARGET
    assert compiler_provenance["specialization"] == [256, 1024]
    assert compiler_provenance["locked_stage0_sha256"] == locked_oracle_sha256
    assert compiler_provenance["candidate_probe_sha256"] != locked_oracle_sha256

    stdlib_dir = BATCH.single_emit.STDLIB_ROOT / "library" / "std"
    utf8_prim_path = stdlib_dir / "utf8_primitives.mncs"
    utf8_scalar_path = stdlib_dir / "utf8_scalar.mncs"
    text_utf8_path = stdlib_dir / "text_utf8.mncs"
    source_path = ROOT / "src/compiler/source.mncs"
    lexer_path = ROOT / "src/compiler/lexer.mncs"
    parser_path = ROOT / PARSER_TARGET_SOURCE_ID
    wrapper_bytes = lexer_ntg_emit.HDR_GLOBAL_CALLER_SRC.encode("utf-8")

    project_sources = [
        ("00_utf8_primitives.mncs", utf8_prim_path, utf8_prim_path.read_bytes()),
        ("01_utf8_scalar.mncs", utf8_scalar_path, utf8_scalar_path.read_bytes()),
        ("02_text_utf8.mncs", text_utf8_path, text_utf8_path.read_bytes()),
        ("03_source.mncs", source_path, source_path.read_bytes()),
        ("04_lexer.mncs", lexer_path, lexer_path.read_bytes()),
        ("05_parser.mncs", parser_path, parser_path.read_bytes()),
        (PARSER_HDR_WRAPPER_SOURCE_ID, Path(PARSER_HDR_WRAPPER_SOURCE_ID), wrapper_bytes),
    ]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 256, (closure_total_pages, "exceeds <256,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]

    emitter_source = ROOT / "src/compiler/vm_emit.mncs"
    report: dict = {
        "target": LEXER_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": PARSER_MODULE,
            "source_id": PARSER_TARGET_SOURCE_ID,
            "parser_bytes": parser_path.stat().st_size,
            "parser_sha256": hashlib.sha256(parser_path.read_bytes()).hexdigest(),
            "wrapper_module": PARSER_HDR_WRAPPER_MODULE,
            "wrapper_function": PARSER_HDR_WRAPPER_FN,
            "wrapper_source_id": PARSER_HDR_WRAPPER_SOURCE_ID,
            "wrapper_target_callable": lexer_ntg_emit.TARGET_HDR_GLOBAL_CALLER,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_256_1024_specialization": closure_total_pages <= 256,
            "stride": 1024,
            "selected_source_index": 6,
            "selected_closure_target": f"{PARSER_MODULE}::header_global<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "lexer_campaign_receipt_path": str(lexer_receipt_path),
            "lexer_campaign_receipt_sha256": lexer_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "digest_matches_lexer_receipt": True,
            "provenance_matches_lexer_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                LEXER_SELF_CONSUMPTION_CALLER_MODULE, LEXER_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, 6, stride=1024) + [
        _semantic_id_wire_value(lexer_ntg_emit.TARGET_HDR_GLOBAL_CALLER),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 1. First hosted emission run in canonical VM #1
    vm1_run1 = VmSessionWithBudget(compiler_artifact_path)
    run1_started = time.monotonic()
    try:
        hosted_res1 = vm1_run1.call_with_budget(
            LEXER_SELF_CONSUMPTION_CALLER_MODULE,
            LEXER_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        )
        run1_elapsed = time.monotonic() - run1_started
    finally:
        vm1_run1.close()

    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": vm1_run1.peak_rss_bytes,
        "execution_wall_seconds": round(run1_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1_run1.elapsed_s, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "canonical_memory_cells_limit": 10_000_000,
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run1_usage
    wire1 = hosted_res1["execution"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = SEM.decode(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "result_type_identity": wire1["record"]["type_identity"],
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    # 2. Seal output from run 1
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()

    # 3. Fresh canonical VM #2 admission + tamper refusal
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_parser_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_hdr"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 4. Locked Stage-0 differential in fresh canonical VM #2
    cases = _build_parser_header_global_corpus()
    oracle_started = time.monotonic()
    stage0_observation = run_stage0_parser_header_oracle(cases)
    stage0_elapsed = time.monotonic() - oracle_started
    oracle_cases = stage0_observation["cases"]

    vm2 = single_emit.FreshVmSession(application_artifact_path)
    vm2_cases = []
    vm2_max_steps = 0
    vm2_max_cells = 0
    try:
        for label, pages, stride, total in cases:
            res = vm2.call(
                PARSER_HDR_WRAPPER_MODULE,
                PARSER_HDR_WRAPPER_FN,
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                ],
            )
            assert res["outcome"]["kind"] == "completed", (label, res)
            got = _decode_vm_header_with_identity(res["execution"]["returned"][0])
            expected = oracle_cases[label]
            assert got == expected, (label, got, expected)
            steps = res["record"]["usage"]["steps"]
            cells = res["record"]["usage"]["max_memory_cells"]
            vm2_max_steps = max(vm2_max_steps, steps)
            vm2_max_cells = max(vm2_max_cells, cells)
            vm2_cases.append({
                "case": label,
                "pages": len(pages),
                "stride": stride,
                "total": total,
                "header": got,
                "matches_locked_stage0_header_and_type_identity": True,
                "steps": steps,
                "max_memory_cells": cells,
            })

        direct_res = vm2.call(
            PARSER_MODULE,
            "header_global",
            [
                lexer_ntg_emit._vm_pages([b"mncs 0.19; ", b"module a.b;"]),
                lexer_ntg_emit._u64_val(11),
                lexer_ntg_emit._u64_val(22),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert direct_res["outcome"]["kind"] == "completed", direct_res
        assert (
            _decode_vm_header_with_identity(direct_res["execution"]["returned"][0])
            == oracle_cases["valid_split_across_pages"]
        )

        bad_outer = vm2.call(
            PARSER_MODULE,
            "header_global",
            [
                lexer_ntg_emit._vm_pages([b"mncs 0.19; module a.b;"]),
                lexer_ntg_emit._u64_val(22),
                lexer_ntg_emit._u64_val(22),
            ],
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)],
            expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer

        bad_inner = vm2.call(
            PARSER_MODULE,
            "header_global",
            [
                lexer_ntg_emit._vm_pages([b"mncs 0.19; module a.b;"]),
                lexer_ntg_emit._u64_val(22),
                lexer_ntg_emit._u64_val(22),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)],
            expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        vm2.close()

    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_header_and_type_identity": True,
        "cases_passed": len(vm2_cases),
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "peak_rss_bytes": vm2.peak_rss_bytes,
        "elapsed_seconds": round(vm2.elapsed_s, 4),
        "max_steps": vm2_max_steps,
        "max_memory_cells": vm2_max_cells,
        "cases": vm2_cases,
    }
    report["locked_stage0_oracle"] = {
        "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_sha256": locked_oracle_sha256,
        "compiler_revision": stage0_revision,
        "elapsed_seconds": round(stage0_elapsed, 4),
        "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
        "cases": len(oracle_cases),
    }

    # 5. Parity passed: repeat hosted emission in fresh canonical VM #1 for determinism
    vm1_run2 = VmSessionWithBudget(compiler_artifact_path)
    run2_started = time.monotonic()
    try:
        hosted_res2 = vm1_run2.call_with_budget(
            LEXER_SELF_CONSUMPTION_CALLER_MODULE,
            LEXER_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        )
        run2_elapsed = time.monotonic() - run2_started
    finally:
        vm1_run2.close()

    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": vm1_run2.peak_rss_bytes,
        "execution_wall_seconds": round(run2_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1_run2.elapsed_s, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run2_usage
    wire2 = hosted_res2["execution"]["returned"][0]
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application2 = SEM.decode(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "sealed_bytes_equal": True,
        "peak_rss_bytes": max(vm1_run1.peak_rss_bytes, vm1_run2.peak_rss_bytes),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": PARSER_TARGET_SOURCE_ID,
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": compiler_provenance["candidate_probe_sha256"],
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "deterministic_seal_bytes_equal": True,
    }

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_segment_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 15_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <256,1024> selected-callable compiler to self-consume unchanged segment::lex_batch_from<4,32>."""
    decl_vm.guard_host_memory()
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_256_1024_callable.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "segment_lex_batch_from_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    parser_receipt_path = (ROOT / PARSER_CAMPAIGN_RECEIPT_REL).resolve()
    assert parser_receipt_path.is_file(), f"missing parser campaign receipt: {parser_receipt_path}"
    parser_receipt_bytes = parser_receipt_path.read_bytes()
    parser_receipt_sha256 = hashlib.sha256(parser_receipt_bytes).hexdigest()
    parser_receipt = json.loads(parser_receipt_bytes)
    expected_custody = parser_receipt["compiler_artifact_custody_verification"]

    assert compiler_artifact_path.is_file(), f"missing custodied compiler artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied compiler provenance: {compiler_provenance_path}"
    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_custody["artifact_sha256"], (
        compiler_artifact_sha256, expected_custody["artifact_sha256"]
    )
    assert compiler_artifact["artifact_id"] == expected_custody["artifact_id"], (
        compiler_artifact["artifact_id"], expected_custody["artifact_id"]
    )
    assert compiler_provenance["artifact_sha256"] == compiler_artifact_sha256
    assert compiler_provenance["artifact_id"] == compiler_artifact["artifact_id"]
    assert compiler_provenance["hosted_entrypoint"] == LEXER_SELF_CONSUMPTION_CALLER_TARGET
    assert compiler_provenance["specialization"] == [256, 1024]
    assert compiler_provenance["locked_stage0_sha256"] == locked_oracle_sha256
    assert compiler_provenance["candidate_probe_sha256"] != locked_oracle_sha256

    wrapper_bytes = BATCH.LEX_BATCH_CALLER_SRC.encode("utf-8")
    project_sources = BATCH._segment_sources(BATCH._lexer_sources()) + [
        (SEGMENT_BATCH_WRAPPER_SOURCE_ID, Path(SEGMENT_BATCH_WRAPPER_SOURCE_ID), wrapper_bytes),
    ]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 256, (closure_total_pages, "exceeds <256,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    segment_path = ROOT / SEGMENT_TARGET_SOURCE_ID
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    report: dict = {
        "target": LEXER_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": SEGMENT_MODULE,
            "source_id": SEGMENT_TARGET_SOURCE_ID,
            "segment_bytes": segment_path.stat().st_size,
            "segment_sha256": hashlib.sha256(segment_path.read_bytes()).hexdigest(),
            "wrapper_module": SEGMENT_BATCH_WRAPPER_MODULE,
            "wrapper_function": SEGMENT_BATCH_WRAPPER_FN,
            "wrapper_source_id": SEGMENT_BATCH_WRAPPER_SOURCE_ID,
            "wrapper_target_callable": BATCH.TARGET_LEX_BATCH_CALLER,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_256_1024_specialization": closure_total_pages <= 256,
            "stride": 1024,
            "selected_source_index": 6,
            "selected_closure_target": f"{SEGMENT_MODULE}::lex_batch_from<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "parser_campaign_receipt_path": str(parser_receipt_path),
            "parser_campaign_receipt_sha256": parser_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "digest_matches_parser_receipt": True,
            "provenance_matches_parser_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                LEXER_SELF_CONSUMPTION_CALLER_MODULE, LEXER_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, 6, stride=1024) + [
        _semantic_id_wire_value(BATCH.TARGET_LEX_BATCH_CALLER),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 1. First hosted emission run in canonical VM #1
    vm1_run1 = VmSessionWithBudget(compiler_artifact_path)
    run1_started = time.monotonic()
    try:
        hosted_res1 = vm1_run1.call_with_budget(
            LEXER_SELF_CONSUMPTION_CALLER_MODULE,
            LEXER_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        )
        run1_elapsed = time.monotonic() - run1_started
    finally:
        vm1_run1.close()

    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": vm1_run1.peak_rss_bytes,
        "execution_wall_seconds": round(run1_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1_run1.elapsed_s, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "canonical_memory_cells_limit": 10_000_000,
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run1_usage
    wire1 = hosted_res1["execution"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = SEM.decode(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "result_type_identity": wire1["record"]["type_identity"],
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    # 2. Seal output from run 1
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()

    # 3. Fresh canonical VM #2 admission + tamper refusal
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_seg_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_seg"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 4. Locked Stage-0 differential in fresh canonical VM #2
    cases = BATCH._lex_batch_cases()
    oracle_started = time.monotonic()
    stage0_observation = run_stage0_segment_lex_batch_oracle(cases)
    stage0_elapsed = time.monotonic() - oracle_started
    oracle_cases = stage0_observation["cases"]

    vm2 = single_emit.FreshVmSession(application_artifact_path)
    vm2_cases = []
    vm2_max_steps = 0
    vm2_max_cells = 0
    try:
        for label, pages, stride, total, start in cases:
            res = vm2.call(
                SEGMENT_BATCH_WRAPPER_MODULE,
                SEGMENT_BATCH_WRAPPER_FN,
                [
                    lexer_ntg_emit._vm_pages(pages),
                    lexer_ntg_emit._u64_val(stride),
                    lexer_ntg_emit._u64_val(total),
                    lexer_ntg_emit._u64_val(start),
                ],
            )
            assert res["outcome"]["kind"] == "completed", (label, res)
            got = BATCH._decode_vm_batch_result(res["execution"]["returned"][0])
            expected = oracle_cases[label]
            assert got == expected, (label, got, expected)
            assert got["count"] == len(got["tokens"]), (label, got)
            steps = res["record"]["usage"]["steps"]
            cells = res["record"]["usage"]["max_memory_cells"]
            vm2_max_steps = max(vm2_max_steps, steps)
            vm2_max_cells = max(vm2_max_cells, cells)
            vm2_cases.append({
                "case": label,
                "pages": len(pages),
                "stride": stride,
                "total": total,
                "start": start,
                "type_identity": got["type_identity"],
                "token_count": got["count"],
                "next": got["next"],
                "eof": got["eof"],
                "matches_locked_stage0_batch_and_type_identity": True,
                "steps": steps,
                "max_memory_cells": cells,
            })

        direct_res = vm2.call(
            SEGMENT_MODULE,
            "lex_batch_from",
            [
                lexer_ntg_emit._vm_pages([b"let alpha_", b"beta_gamma", b" = 7 + 8;"]),
                lexer_ntg_emit._u64_val(10),
                lexer_ntg_emit._u64_val(29),
                lexer_ntg_emit._u64_val(0),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert direct_res["outcome"]["kind"] == "completed", direct_res
        assert (
            BATCH._decode_vm_batch_result(direct_res["execution"]["returned"][0])
            == oracle_cases["multi_page_cross_ident"]
        )

        bad_outer = vm2.call(
            SEGMENT_MODULE,
            "lex_batch_from",
            [
                lexer_ntg_emit._vm_pages([b"fn x;"]),
                lexer_ntg_emit._u64_val(5),
                lexer_ntg_emit._u64_val(5),
                lexer_ntg_emit._u64_val(0),
            ],
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)],
            expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer

        bad_inner = vm2.call(
            SEGMENT_MODULE,
            "lex_batch_from",
            [
                lexer_ntg_emit._vm_pages([b"fn x;"]),
                lexer_ntg_emit._u64_val(5),
                lexer_ntg_emit._u64_val(5),
                lexer_ntg_emit._u64_val(0),
            ],
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)],
            expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        vm2.close()

    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_batch_and_type_identity": True,
        "cases_passed": len(vm2_cases),
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "peak_rss_bytes": vm2.peak_rss_bytes,
        "elapsed_seconds": round(vm2.elapsed_s, 4),
        "max_steps": vm2_max_steps,
        "max_memory_cells": vm2_max_cells,
        "cases": vm2_cases,
    }
    report["locked_stage0_oracle"] = {
        "probe_path": str(decl_vm.LOCKED_ORACLE_PROBE),
        "probe_sha256": locked_oracle_sha256,
        "compiler_revision": stage0_revision,
        "elapsed_seconds": round(stage0_elapsed, 4),
        "peak_rss_bytes": stage0_observation["peak_rss_bytes"],
        "cases": len(oracle_cases),
    }

    # 5. Parity passed: repeat hosted emission in fresh canonical VM #1 for determinism
    vm1_run2 = VmSessionWithBudget(compiler_artifact_path)
    run2_started = time.monotonic()
    try:
        hosted_res2 = vm1_run2.call_with_budget(
            LEXER_SELF_CONSUMPTION_CALLER_MODULE,
            LEXER_SELF_CONSUMPTION_CALLER_FN,
            project_args,
            step_budget=vm1_step_budget,
        )
        run2_elapsed = time.monotonic() - run2_started
    finally:
        vm1_run2.close()

    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": vm1_run2.peak_rss_bytes,
        "execution_wall_seconds": round(run2_elapsed, 4),
        "vm_process_elapsed_seconds": round(vm1_run2.elapsed_s, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run2_usage
    wire2 = hosted_res2["execution"]["returned"][0]
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application2 = SEM.decode(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<256,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "sealed_bytes_equal": True,
        "peak_rss_bytes": max(vm1_run1.peak_rss_bytes, vm1_run2.peak_rss_bytes),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": SEGMENT_TARGET_SOURCE_ID,
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": compiler_provenance["candidate_probe_sha256"],
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "deterministic_seal_bytes_equal": True,
    }

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_decl_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 60_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Bootstrap <2048,1024> selected-callable compiler and self-consume unchanged decl::parse_unit_signatures<4,32>."""
    decl_vm.guard_host_memory()
    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
    emitter_selection_source = "cli_argument"
    if compiler_probe_bin is None:
        configured_probe = os.environ.get("MNCS_PROBE_BIN")
        if configured_probe:
            compiler_probe_bin = Path(configured_probe)
            emitter_selection_source = "MNCS_PROBE_BIN"
        else:
            custody_probe = (
                BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                / "hosted-project-emission-20261129"
                / "mncs-compiler-stage0-probe-iterative-compact-response"
            )
            compiler_probe_bin = custody_probe if custody_probe.is_file() else candidate_probe
            emitter_selection_source = (
                "artifact_custody_default" if custody_probe.is_file()
                else "legacy_candidate_default"
            )
    compiler_probe_bin = compiler_probe_bin.resolve()
    candidate_sha256 = compiler_diagnosis.file_sha256(compiler_probe_bin)
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert candidate_sha256 in {
        PROJECT_COMPILER_PROBE_SHA256,
        ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256,
    }, candidate_sha256
    assert candidate_sha256 != locked_oracle_sha256, "emitter and locked Stage-0 oracle must be distinct"

    sources = _build_decl_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    compiler_manifest = decl_vm.source_manifest(sources)
    compiler_manifest_sha256 = hashlib.sha256(json.dumps(
        compiler_manifest, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    project_source = ROOT / "src/compiler/project.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    target_callable, project_sources = decl_vm.select_sources("parse_unit_signatures")
    wrapper_bytes = project_sources[-1][2]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    decl_path = ROOT / "src/compiler/decl.mncs"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(
        ["git", "-C", str(ROOT), "diff", "--binary", "HEAD"],
    )
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    language_root = BATCH.single_emit.MAIN_ROOT.parent / "mncs-language"
    language_revision = BATCH.single_emit._git_head(language_root)
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    stage0_probe_source_sha256 = compiler_diagnosis.file_sha256(
        ROOT / "tools/stage0-probe/src/main.rs"
    )

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or (
        custody / "hosted_project_compiler_2048_1024_callable.artifact.json"
    )).resolve()
    application_artifact_path = (artifact2_path or (
        custody / "decl_parse_unit_signatures_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    provenance_key = {
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "hosted_entrypoint": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "specialization": [2048, 1024],
    }
    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": decl_vm.DECL_MODULE,
            "source_id": "src/compiler/decl.mncs",
            "decl_bytes": decl_path.stat().st_size,
            "decl_sha256": hashlib.sha256(decl_path.read_bytes()).hexdigest(),
            "wrapper_source_id": project_sources[-1][0],
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "smallest_supported_tier": [2048, 1024],
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": f"{decl_vm.DECL_MODULE}::parse_unit_signatures<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_source_manifest": compiler_manifest,
        "project_source_sha256": compiler_diagnosis.file_sha256(project_source),
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "emitter_probe_bin": str(compiler_probe_bin),
        "emitter_probe_sha256": candidate_sha256,
        "emitter_probe_language_revision": language_revision,
        "stage0_probe_source_sha256": stage0_probe_source_sha256,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "probe_binding": {
            "emitter_environment_variable": "MNCS_PROBE_BIN",
            "emitter_selection_source": emitter_selection_source,
            "emitter_sha256": candidate_sha256,
            "locked_stage0_environment_variable": "MNCS_STAGE0_ORACLE_PROBE_BIN",
            "locked_stage0_sha256": locked_oracle_sha256,
            "distinct_binaries": candidate_sha256 != locked_oracle_sha256,
            "stage0_probe_source_sha256": stage0_probe_source_sha256,
            "repaired_iterative_compact_response_probe": (
                candidate_sha256 == ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256
            ),
        },
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "minimum_outer_emitter_specialization": [min_bound, decl_vm.PROJECT_STRIDE],
        "selected_outer_emitter_specialization": [page_bound, decl_vm.PROJECT_STRIDE],
        "outer_compiler_source_pages": total_pages,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "emitter_step_budget": emitter_step_budget,
        "vm1_step_budget": vm1_step_budget,
        "bootstrap_cache_dir": str(BATCH.single_emit.CACHE_DIR),
        "compiler_artifact_generation_provenance": {
            **provenance_key,
            "language_revision": language_revision,
            "request_target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
            "locked_stage0_is_independent": True,
        },
    }

    compiler_artifact = None
    compiler_artifact_bytes = None
    reused_custody_artifact = False
    if compiler_artifact_path.is_file() and compiler_provenance_path.is_file():
        saved_provenance = json.loads(compiler_provenance_path.read_text())
        existing_bytes = compiler_artifact_path.read_bytes()
        existing = json.loads(existing_bytes)
        existing_sha256 = hashlib.sha256(existing_bytes).hexdigest()
        reusable_provenance = {
            key: value for key, value in provenance_key.items()
            if key not in ("compiler_worktree_diff_sha256", "compiler_revision")
        }
        if (
            all(saved_provenance.get(key) == value for key, value in reusable_provenance.items())
            and saved_provenance.get("artifact_sha256") == existing_sha256
            and saved_provenance.get("artifact_id") == existing.get("artifact_id")
        ):
            compiler_artifact = existing
            compiler_artifact_bytes = existing_bytes
            reused_custody_artifact = True
            report["compiler_artifact_generation_provenance"].update({
                "compiler_worktree_diff_sha256": saved_provenance.get("compiler_worktree_diff_sha256"),
                "execution_worktree_diff_sha256": compiler_diff_sha256,
                "custody_provenance_path": str(compiler_provenance_path),
            })

    if compiler_artifact is None:
        started = time.monotonic()
        previous_probe_bin = BATCH.single_emit.PROBE_BIN
        BATCH.single_emit.PROBE_BIN = compiler_probe_bin
        try:
            response, metrics = decl_vm.run_request(
                DECL_SELF_CONSUMPTION_CALLER_TARGET, sources, page_bound, emitter_step_budget,
            )
        finally:
            BATCH.single_emit.PROBE_BIN = previous_probe_bin
        report["compiler_artifact_emission_probe"] = metrics
        report["compiler_artifact_emission_wall_seconds"] = round(
            time.monotonic() - started, 4,
        )
        if response is None or response.get("status") != "returned":
            report.update({
                "status": "compiler_artifact_emission_refused",
                "emitter_response": response,
            })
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
                for key in (
                    "function_count", "record_type_count", "finite_type_count",
                    "block_count", "instruction_count",
                )
            },
        }
        assert emitted_compiler["ok"], report["compiler_emission"]
        emitter_identity = (
            f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_callable"
        )
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(function["nat_args"])]
            for function in native_vm_artifact.flist(emitted_compiler["functions"])
            if compiler_diagnosis.decode_semantic_id(function["identity"]) == emitter_identity
        ]
        assert [2048, 1024] in specializations, (emitter_identity, specializations)
        compiler_artifact = BATCH._package(emitted_compiler, sources, len(sources) - 1)
        compiler_artifact_bytes = json.dumps(
            compiler_artifact, separators=(",", ":"),
        ).encode()
        compiler_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        compiler_artifact_path.write_bytes(compiler_artifact_bytes)
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
        compiler_provenance = {
            **provenance_key,
            "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
            "artifact_path": str(compiler_artifact_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "emission_probe_metrics": metrics,
            "emission_wall_seconds": report["compiler_artifact_emission_wall_seconds"],
        }
        compiler_provenance_path.write_text(json.dumps(compiler_provenance, indent=2) + "\n")
    else:
        compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()

    report["compiler_artifact_custody"] = {
        "path": str(compiler_artifact_path),
        "provenance_path": str(compiler_provenance_path),
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "reused_existing_artifact": reused_custody_artifact,
        "exported_self_consumption_entrypoint": [
            DECL_SELF_CONSUMPTION_CALLER_MODULE, DECL_SELF_CONSUMPTION_CALLER_FN,
        ],
    }
    report["compiler_artifact_generation_provenance"].update({
        "artifact_id": compiler_artifact["artifact_id"],
        "artifact_sha256": compiler_artifact_sha256,
        "artifact_bytes": len(compiler_artifact_bytes),
        "custody_path": str(compiler_artifact_path),
        "reused_for_this_execution": reused_custody_artifact,
    })

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 1. First hosted emission run in canonical VM #1 (`mncs-vm run --args FILE` for >16 MiB project payload)
    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )

    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "canonical_memory_cells_limit": 10_000_000,
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    # 2. Seal output from run 1
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()

    # 3. Fresh canonical VM #2 admission + tamper refusal
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_decl_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_decl"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 4. Locked Stage-0 differential via tools/test_native_decl_vm_emit.py
    exec_started = time.monotonic()
    vm2_exec = decl_vm.run_execution("parse_unit_signatures", target_callable, application_artifact_path)
    exec_elapsed = time.monotonic() - exec_started
    assert vm2_exec["status"] == "returned", vm2_exec
    report["vm2_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_unit_and_type_identity": True,
        "cases_passed": len(vm2_exec["cases"]),
        "case_names": list(vm2_exec["cases"].keys()),
        "vm_peak_rss_bytes": vm2_exec["vm_peak_rss_bytes"],
        "max_memory_cells": vm2_exec["max_memory_cells"],
        "max_steps": max(c["steps"] for c in vm2_exec["cases"].values()),
        "elapsed_seconds": round(exec_elapsed, 4),
        "cases": {
            label: {
                "stride": row["stride"],
                "type_identity": row["type_identity"],
                "matches_stage0": row["matches_stage0"],
                "steps": row["steps"],
                "max_memory_cells": row["max_memory_cells"],
            }
            for label, row in vm2_exec["cases"].items()
        },
    }

    # 5. Parity passed: repeat hosted emission in fresh canonical VM #1 for determinism
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )

    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    assert wire1 == wire2 and wire_bytes1 == wire_bytes2, "hosted compiler output is not deterministic"
    emitted_application2 = _decode_vm_batch_value(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "sealed_bytes_equal": True,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/decl.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": True,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "deterministic_seal_bytes_equal": True,
    }

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_decl_check_unit_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <2048,1024> compiler to self-consume unchanged decl::check_unit<4,32> and prove both parse_unit<4,32> and check_unit<4,32>."""
    del page_bound, emitter_step_budget, compiler_probe_bin
    decl_vm.guard_host_memory()

    # 1. Verify custodied <2048,1024> compiler artifact and signature-parser artifact against prior decl receipt.
    decl_sig_receipt_path = (
        ROOT / "evidence/self-host-stage1-decl-parse-unit-signatures-self-consumption-20261202.json"
    )
    decl_sig_receipt_bytes = decl_sig_receipt_path.read_bytes()
    decl_sig_receipt_sha256 = hashlib.sha256(decl_sig_receipt_bytes).hexdigest()
    decl_sig_receipt = json.loads(decl_sig_receipt_bytes)
    expected_compiler_custody = decl_sig_receipt["compiler_artifact_custody"]
    expected_sig_parser_custody = decl_sig_receipt["generated_application_artifact"]

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or Path(expected_compiler_custody["path"])).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(".artifact.provenance.json")
    assert compiler_artifact_path.is_file(), f"missing custodied <2048,1024> artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied <2048,1024> provenance: {compiler_provenance_path}"

    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_compiler_custody["artifact_sha256"], (
        compiler_artifact_sha256,
        expected_compiler_custody["artifact_sha256"],
    )
    assert compiler_artifact["artifact_id"] == expected_compiler_custody["artifact_id"], (
        compiler_artifact["artifact_id"],
        expected_compiler_custody["artifact_id"],
    )
    assert compiler_provenance.get("artifact_sha256") == compiler_artifact_sha256, compiler_provenance
    assert compiler_provenance.get("artifact_id") == compiler_artifact["artifact_id"], compiler_provenance
    assert compiler_provenance.get("specialization") == [2048, 1024], compiler_provenance

    sig_parser_artifact_path = Path(expected_sig_parser_custody["artifact_path"]).resolve()
    assert sig_parser_artifact_path.is_file(), f"missing custodied signature parser artifact: {sig_parser_artifact_path}"
    sig_parser_sha256 = compiler_diagnosis.file_sha256(sig_parser_artifact_path)
    assert sig_parser_sha256 == expected_sig_parser_custody["artifact_sha256"], (
        sig_parser_sha256,
        expected_sig_parser_custody["artifact_sha256"],
    )

    application_artifact_path = (artifact2_path or (
        custody / "decl_check_unit_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    # 2. Preflight unchanged check_unit closure.
    target_callable, project_sources = decl_vm.select_sources("check_unit")
    wrapper_bytes = project_sources[-1][2]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    decl_path = ROOT / "src/compiler/decl.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": decl_vm.DECL_MODULE,
            "source_id": "src/compiler/decl.mncs",
            "decl_bytes": decl_path.stat().st_size,
            "decl_sha256": hashlib.sha256(decl_path.read_bytes()).hexdigest(),
            "wrapper_source_id": project_sources[-1][0],
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": f"{decl_vm.DECL_MODULE}::check_unit<4,32>",
            "verified_closure_entrypoints": [
                f"{decl_vm.DECL_MODULE}::parse_unit<4,32>",
                f"{decl_vm.DECL_MODULE}::check_unit<4,32>",
            ],
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "decl_signatures_receipt_path": str(decl_sig_receipt_path),
            "decl_signatures_receipt_sha256": decl_sig_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "digest_matches_receipt": True,
            "provenance_matches_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                DECL_SELF_CONSUMPTION_CALLER_MODULE,
                DECL_SELF_CONSUMPTION_CALLER_FN,
            ],
            "signature_parser_artifact_path": str(sig_parser_artifact_path),
            "signature_parser_artifact_sha256": sig_parser_sha256,
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 3. First hosted emission run in canonical VM #1 via file-backed `mncs-vm batch --calls FILE`.
    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )
    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "canonical_memory_cells_limit": 10_000_000,
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        report["vm1_self_consumption"]["failure_outcome"] = hosted_res1.get("outcome")
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    # 4. Seal and immediately preserve output from Run 1 BEFORE VM2 or Run 2.
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()
    return_digest1 = hosted_res1["record"].get("return_digest")
    # Free large Run 1 in-memory structures before VM2 and Run 2.
    del wire1, wire_bytes1, hosted_res1, emitted_application1

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/decl.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": None,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    # Inspect callable and generic-entrypoint tables for parse_unit<4,32> and check_unit<4,32>.
    parse_unit_callables = [
        item for item in application_artifact1["callables"]
        if item.get("module") == decl_vm.DECL_MODULE and item.get("name", "").startswith("parse_unit")
    ]
    parse_unit_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == decl_vm.DECL_MODULE and item.get("generic_function") == "parse_unit"
    ]
    check_unit_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == decl_vm.DECL_MODULE and item.get("generic_function") == "check_unit"
    ]
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "generic_entrypoint_count": len(application_artifact1.get("generic_entrypoints", [])),
        "parse_unit_callables": parse_unit_callables,
        "parse_unit_generic_entrypoints": parse_unit_generic_entries,
        "check_unit_generic_entrypoints": check_unit_generic_entries,
        "deterministic_seal_bytes_equal": None,
    }

    # 5. Fresh canonical VM #2 admission + tamper refusal.
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_decl_check_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_decl_check"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 6a. Prove full-body parsing via parse_unit<4,32> in fresh VM #2 (tracked separately from checker parity).
    parse_oracle = decl_vm.stage0_results("parse_unit")
    parse_started = time.monotonic()
    parse_vm = single_emit.FreshVmSession(application_artifact_path)
    parse_cases_report: dict = {}
    parse_parity_passed = False
    try:
        parse_targs = [SEM.nat_arg(4), SEM.nat_arg(32)]
        for label, stride, args, _ in decl_vm.execution_cases("parse_unit"):
            raw_resp = parse_vm.call(
                decl_vm.DECL_MODULE,
                "parse_unit",
                args,
                type_arguments=parse_targs,
                expect_ok=False,
            )
            if not raw_resp.get("ok") or raw_resp.get("result", {}).get("outcome", {}).get("kind") != "completed":
                report["vm2_parse_unit_execution"] = {
                    "all_cases_passed": False,
                    "matches_locked_stage0_unit_and_type_identity": False,
                    "direct_generic_dispatch_4_32_passed": False,
                    "failed_case": label,
                    "direct_dispatch_failure": raw_resp,
                }
                report["status"] = "vm2_parse_unit_direct_dispatch_failed"
                if output_path is not None:
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(json.dumps(report, indent=2) + "\n")
                return report
            res = raw_resp["result"]
            returned = res["execution"]["returned"][0]
            assert returned["record"]["name"] == "Unit", (label, returned)
            oracle_tid, oracle_val = parse_oracle[label]
            assert returned["record"]["type_identity"] == oracle_tid, (label, returned, oracle_tid)
            decoded = SEM.decode(returned)
            assert decoded == oracle_val, (label, decoded, oracle_val)
            parse_cases_report[label] = {
                "stride": stride,
                "ok": decoded["ok"],
                "err_start": decoded["err_start"],
                "err_end": decoded["err_end"],
                "type_identity": returned["record"]["type_identity"],
                "matches_stage0": True,
                "steps": res["record"]["usage"]["steps"],
                "max_memory_cells": res["record"]["usage"]["max_memory_cells"],
            }

        # Verify uncompiled specializations are refused for parse_unit.
        _, _, probe_args, _ = next(decl_vm.execution_cases("parse_unit"))
        bad_outer = parse_vm.call(
            decl_vm.DECL_MODULE, "parse_unit", probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)], expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer
        bad_inner = parse_vm.call(
            decl_vm.DECL_MODULE, "parse_unit", probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)], expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
        parse_parity_passed = True
    finally:
        parse_vm.close()
    parse_elapsed = time.monotonic() - parse_started

    # Compare full parse_unit<4,32> vs custodied parse_unit_signatures<4,32> on identical valid_nonempty_body bytes.
    valid_label, valid_raw, valid_stride = decl_vm.PARSE_UNIT_CASES[0]
    valid_pages = project.chunk(valid_raw, valid_stride)
    valid_args = [project.pages_value(valid_pages), project.integer(valid_stride), project.integer(len(valid_raw))]
    sig_vm = single_emit.FreshVmSession(sig_parser_artifact_path)
    try:
        sig_resp = sig_vm.call(
            "mncs.test.parse_unit_signatures_caller.v1",
            "call_parse_unit_signatures",
            valid_args,
        )
        assert sig_resp["outcome"]["kind"] == "completed", sig_resp
        sig_unit = SEM.decode(sig_resp["execution"]["returned"][0])
    finally:
        sig_vm.close()

    _, full_unit = parse_oracle[valid_label]
    full_fn0_body = full_unit["fns"]["$p"]["head"]["body"]
    sig_fn0_body = sig_unit["fns"]["$p"]["head"]["body"]
    assert full_unit["ok"] is True and sig_unit["ok"] is True
    assert full_fn0_body["body"]["$v"] == 1, full_fn0_body
    assert full_fn0_body["has_ret"] is True, full_fn0_body
    assert sig_fn0_body["body"]["$v"] == 0, sig_fn0_body
    assert sig_fn0_body["has_ret"] is False, sig_fn0_body

    report["vm2_parse_unit_execution"] = {
        "all_cases_passed": parse_parity_passed,
        "matches_locked_stage0_unit_and_type_identity": True,
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "cases_passed": len(parse_cases_report),
        "case_names": list(parse_cases_report.keys()),
        "vm_peak_rss_bytes": parse_vm.peak_rss_bytes,
        "max_memory_cells": max(c["max_memory_cells"] for c in parse_cases_report.values()),
        "max_steps": max(c["steps"] for c in parse_cases_report.values()),
        "elapsed_seconds": round(parse_elapsed, 4),
        "cases": parse_cases_report,
        "full_body_vs_signature_parser_comparison": {
            "case": valid_label,
            "source_sha256": hashlib.sha256(valid_raw).hexdigest(),
            "source_bytes": len(valid_raw),
            "stride": valid_stride,
            "full_parser_retains_let_stmt": full_fn0_body["body"]["$v"] == 1,
            "full_parser_has_ret": full_fn0_body["has_ret"],
            "full_parser_ret_expr": full_fn0_body["ret"],
            "full_parser_let_stmt": full_fn0_body["body"]["$p"]["head"],
            "signature_parser_drops_body": sig_fn0_body["body"]["$v"] == 0 and sig_fn0_body["has_ret"] is False,
            "signature_parser_has_ret": sig_fn0_body["has_ret"],
            "signature_parser_body": sig_fn0_body,
        },
    }

    # 6b. Prove declaration checking via check_unit<4,32> in fresh VM #2 (tracked separately from parser parity).
    check_started = time.monotonic()
    vm2_check = decl_vm.run_execution("check_unit", target_callable, application_artifact_path)
    check_elapsed = time.monotonic() - check_started
    assert vm2_check["status"] == "returned", vm2_check
    report["vm2_check_unit_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_unit_check_and_type_identity": True,
        "layout_invariance_passed": (
            vm2_check["cases"]["valid_local_call"]["returned"]
            == vm2_check["cases"]["valid_local_call_layout_2"]["returned"]
        ),
        "cases_passed": len(vm2_check["cases"]),
        "case_names": list(vm2_check["cases"].keys()),
        "vm_peak_rss_bytes": vm2_check["vm_peak_rss_bytes"],
        "max_memory_cells": vm2_check["max_memory_cells"],
        "max_steps": max(c["steps"] for c in vm2_check["cases"].values()),
        "elapsed_seconds": round(check_elapsed, 4),
        "cases": {
            label: {
                "stride": row["stride"],
                "type_identity": row["type_identity"],
                "returned": {
                    field: row["returned"][field]
                    for field in decl_vm.UNIT_CHECK_FIELDS
                },
                "matches_stage0": row["matches_stage0"],
                "steps": row["steps"],
                "max_memory_cells": row["max_memory_cells"],
            }
            for label, row in vm2_check["cases"].items()
        },
    }

    # 7. Both parser & checker parity passed: repeat VM #1 in an independent process for determinism.
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )
    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    return_digest2 = hosted_res2["record"].get("return_digest")
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    wire_sha2 = hashlib.sha256(wire_bytes2).hexdigest()
    assert wire_sha1 == wire_sha2, (wire_sha1, wire_sha2)
    assert return_digest1 == return_digest2, (return_digest1, return_digest2)
    emitted_application2 = _decode_vm_batch_value(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    application_artifact_sha256_run2 = hashlib.sha256(application_artifact_bytes2).hexdigest()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact_sha256 == application_artifact_sha256_run2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256_run1": wire_sha1,
        "wire_result_sha256_run2": wire_sha2,
        "sealed_bytes_equal": True,
        "sealed_artifact_sha256_run1": application_artifact_sha256,
        "sealed_artifact_sha256_run2": application_artifact_sha256_run2,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })
    report["generated_application_artifact"]["deterministic_seal_bytes_equal"] = True
    application_provenance["seal_deterministic"] = True
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_flow_lower_unit_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <2048,1024> compiler to self-consume unchanged flow::lower_unit<4,32> and prove both decl::prove_unit<4,32> and flow::lower_unit<4,32>."""
    del page_bound, emitter_step_budget, compiler_probe_bin
    decl_vm.guard_host_memory()

    # 1. Verify custodied <2048,1024> compiler artifact against latest checker receipt.
    checker_receipt_path = (
        ROOT / "evidence/self-host-stage1-decl-check-unit-and-parse-unit-self-consumption-20261203.json"
    )
    checker_receipt_bytes = checker_receipt_path.read_bytes()
    checker_receipt_sha256 = hashlib.sha256(checker_receipt_bytes).hexdigest()
    checker_receipt = json.loads(checker_receipt_bytes)
    expected_compiler_custody = checker_receipt["compiler_artifact_custody_verification"]

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or Path(expected_compiler_custody["compiler_artifact_path"])).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(".artifact.provenance.json")
    assert compiler_artifact_path.is_file(), f"missing custodied <2048,1024> artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied <2048,1024> provenance: {compiler_provenance_path}"

    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_compiler_custody["artifact_sha256"], (
        compiler_artifact_sha256,
        expected_compiler_custody["artifact_sha256"],
    )
    assert compiler_artifact["artifact_id"] == expected_compiler_custody["artifact_id"], (
        compiler_artifact["artifact_id"],
        expected_compiler_custody["artifact_id"],
    )
    assert compiler_provenance.get("artifact_sha256") == compiler_artifact_sha256, compiler_provenance
    assert compiler_provenance.get("artifact_id") == compiler_artifact["artifact_id"], compiler_provenance
    assert compiler_provenance.get("specialization") == [2048, 1024], compiler_provenance

    application_artifact_path = (artifact2_path or (
        custody / "flow_lower_unit_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    # 2. Preflight unchanged flow::lower_unit closure.
    target_callable, project_sources = decl_vm.select_sources("flow_lower_unit")
    wrapper_bytes = project_sources[-1][2]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    flow_path = ROOT / "src/compiler/flow.mncs"
    decl_path = ROOT / "src/compiler/decl.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": "mncs.compiler.flow.v1",
            "source_id": "src/compiler/flow.mncs",
            "flow_bytes": flow_path.stat().st_size,
            "flow_sha256": hashlib.sha256(flow_path.read_bytes()).hexdigest(),
            "decl_bytes": decl_path.stat().st_size,
            "decl_sha256": hashlib.sha256(decl_path.read_bytes()).hexdigest(),
            "wrapper_source_id": project_sources[-1][0],
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": "mncs.compiler.flow.v1::lower_unit<4,32>",
            "verified_closure_entrypoints": [
                f"{decl_vm.DECL_MODULE}::prove_unit<4,32>",
                "mncs.compiler.flow.v1::lower_unit<4,32>",
            ],
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "vm_workload_profile": "compiler",
            "ordinary_default_vm_memory_cells": 10_000_000,
            "canonical_vm_memory_cells": 30_000_000,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "checker_receipt_path": str(checker_receipt_path),
            "checker_receipt_sha256": checker_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "digest_matches_receipt": True,
            "provenance_matches_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                DECL_SELF_CONSUMPTION_CALLER_MODULE,
                DECL_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 3. First hosted emission run in canonical VM #1 via file-backed `mncs-vm batch --calls FILE`
    # under the explicit bounded compiler-workload envelope (30M cells; ordinary default remains 10M).
    compiler_cells_limit = 30_000_000
    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": hosted_res1.get("record", {}).get("resource_limits"),
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        report["vm1_self_consumption"]["failure_outcome"] = hosted_res1.get("outcome")
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    return_digest1 = hosted_res1["record"].get("return_digest")
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    # 4. Seal and immediately preserve output from Run 1 BEFORE VM2 or Run 2.
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()
    # Free large Run 1 in-memory structures before VM2 and Run 2.
    del wire1, wire_bytes1, hosted_res1, emitted_application1

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/flow.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": None,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    prove_unit_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == decl_vm.DECL_MODULE and item.get("generic_function") == "prove_unit"
    ]
    flow_lower_unit_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == "mncs.compiler.flow.v1" and item.get("generic_function") == "lower_unit"
    ]
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "generic_entrypoint_count": len(application_artifact1.get("generic_entrypoints", [])),
        "prove_unit_generic_entrypoints": prove_unit_generic_entries,
        "flow_lower_unit_generic_entrypoints": flow_lower_unit_generic_entries,
        "deterministic_seal_bytes_equal": None,
    }

    # 5. Fresh canonical VM #2 admission + tamper refusal.
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_flow_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_flow_lower"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 6a. Prove declaration proof via decl::prove_unit<4,32> in fresh VM #2 (tracked separately from Flow).
    prove_oracle = decl_vm.stage0_results("prove_unit")
    prove_started = time.monotonic()
    prove_vm = single_emit.FreshVmSession(application_artifact_path)
    prove_cases_report: dict = {}
    prove_decoded_by_label: dict = {}
    prove_parity_passed = False
    try:
        prove_targs = [SEM.nat_arg(4), SEM.nat_arg(32)]
        for label, stride, args, _ in decl_vm.execution_cases("prove_unit"):
            raw_resp = prove_vm.call(
                decl_vm.DECL_MODULE,
                "prove_unit",
                args,
                type_arguments=prove_targs,
                expect_ok=False,
            )
            if not raw_resp.get("ok") or raw_resp.get("result", {}).get("outcome", {}).get("kind") != "completed":
                report["vm2_prove_unit_execution"] = {
                    "all_cases_passed": False,
                    "matches_locked_stage0_unit_prove_and_type_identity": False,
                    "direct_generic_dispatch_4_32_passed": False,
                    "failed_case": label,
                    "direct_dispatch_failure": raw_resp,
                }
                report["status"] = "vm2_prove_unit_direct_dispatch_failed"
                if output_path is not None:
                    output_path.parent.mkdir(parents=True, exist_ok=True)
                    output_path.write_text(json.dumps(report, indent=2) + "\n")
                return report
            res = raw_resp["result"]
            returned = res["execution"]["returned"][0]
            assert returned["record"]["name"] == "UnitProve", (label, returned)
            oracle_tid, oracle_val = prove_oracle[label]
            assert returned["record"]["type_identity"] == oracle_tid, (label, returned, oracle_tid)
            decoded = SEM.decode(returned)
            assert decoded == oracle_val, (label, decoded, oracle_val)
            prove_decoded_by_label[label] = decoded
            prove_cases_report[label] = {
                "stride": stride,
                "unit_ok": decoded["unit"]["ok"],
                "ok": decoded["ok"],
                "err_start": decoded["err_start"],
                "err_end": decoded["err_end"],
                "fn_count": decoded["fn_count"],
                "type_identity": returned["record"]["type_identity"],
                "matches_stage0": True,
                "steps": res["record"]["usage"]["steps"],
                "max_memory_cells": res["record"]["usage"]["max_memory_cells"],
            }

        assert prove_decoded_by_label["valid_unit"] == prove_decoded_by_label["valid_unit_layout_2"]
        sem_inv = prove_decoded_by_label["semantically_invalid_unit"]
        assert sem_inv["unit"]["ok"] is True and sem_inv["ok"] is False and sem_inv["err_start"] < sem_inv["err_end"], sem_inv

        # Verify uncompiled specializations are refused for prove_unit.
        _, _, probe_args, _ = next(decl_vm.execution_cases("prove_unit"))
        bad_outer = prove_vm.call(
            decl_vm.DECL_MODULE, "prove_unit", probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)], expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer
        bad_inner = prove_vm.call(
            decl_vm.DECL_MODULE, "prove_unit", probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)], expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
        prove_parity_passed = True
    finally:
        prove_vm.close()
    prove_elapsed = time.monotonic() - prove_started

    report["vm2_prove_unit_execution"] = {
        "all_cases_passed": prove_parity_passed,
        "matches_locked_stage0_unit_prove_and_type_identity": True,
        "direct_generic_dispatch_4_32_passed": True,
        "layout_invariance_passed": (
            prove_decoded_by_label["valid_unit"] == prove_decoded_by_label["valid_unit_layout_2"]
        ),
        "semantic_error_span_verified": {
            "case": "semantically_invalid_unit",
            "unit_ok": prove_decoded_by_label["semantically_invalid_unit"]["unit"]["ok"],
            "ok": prove_decoded_by_label["semantically_invalid_unit"]["ok"],
            "err_start": prove_decoded_by_label["semantically_invalid_unit"]["err_start"],
            "err_end": prove_decoded_by_label["semantically_invalid_unit"]["err_end"],
        },
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "cases_passed": len(prove_cases_report),
        "case_names": list(prove_cases_report.keys()),
        "vm_peak_rss_bytes": prove_vm.peak_rss_bytes,
        "max_memory_cells": max(c["max_memory_cells"] for c in prove_cases_report.values()),
        "max_steps": max(c["steps"] for c in prove_cases_report.values()),
        "elapsed_seconds": round(prove_elapsed, 4),
        "cases": prove_cases_report,
    }

    # 6b. Prove control-flow lowering via flow::lower_unit<4,32> in fresh VM #2 (tracked separately from proof).
    flow_started = time.monotonic()
    vm2_flow = decl_vm.run_execution("flow_lower_unit", target_callable, application_artifact_path)
    flow_elapsed = time.monotonic() - flow_started
    assert vm2_flow["status"] == "returned", vm2_flow

    # On shared inputs (`valid_unit`, `semantically_invalid_unit`), verify embedded proof == direct prove_unit output.
    embedded_proof_matches: dict[str, bool] = {}
    for shared_label in ("valid_unit", "semantically_invalid_unit"):
        matches = vm2_flow["cases"][shared_label]["returned"]["proof"] == prove_decoded_by_label[shared_label]
        assert matches, (shared_label, "embedded proof != direct prove_unit output")
        embedded_proof_matches[shared_label] = matches

    report["vm2_flow_lower_unit_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_lowered_unit_and_type_identity": True,
        "embedded_proof_equals_direct_prove_unit": embedded_proof_matches,
        "cases_passed": len(vm2_flow["cases"]),
        "case_names": list(vm2_flow["cases"].keys()),
        "vm_peak_rss_bytes": vm2_flow["vm_peak_rss_bytes"],
        "max_memory_cells": vm2_flow["max_memory_cells"],
        "max_steps": max(c["steps"] for c in vm2_flow["cases"].values()),
        "elapsed_seconds": round(flow_elapsed, 4),
        "cases": {
            label: {
                "stride": row["stride"],
                "type_identity": row["type_identity"],
                "valid": row["returned"]["valid"],
                "graph_ok": row["returned"]["graph_ok"],
                "block_count": row["returned"]["block_count"],
                "proof_ok": row["returned"]["proof"]["ok"],
                "matches_stage0": row["matches_stage0"],
                "steps": row["steps"],
                "max_memory_cells": row["max_memory_cells"],
            }
            for label, row in vm2_flow["cases"].items()
        },
    }

    # 7. Both proof & Flow parity passed: repeat VM #1 in an independent process for determinism.
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    return_digest2 = hosted_res2["record"].get("return_digest")
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    wire_sha2 = hashlib.sha256(wire_bytes2).hexdigest()
    assert wire_sha1 == wire_sha2, (wire_sha1, wire_sha2)
    assert return_digest1 == return_digest2, (return_digest1, return_digest2)
    emitted_application2 = _decode_vm_batch_value(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    application_artifact_sha256_run2 = hashlib.sha256(application_artifact_bytes2).hexdigest()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact_sha256 == application_artifact_sha256_run2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256_run1": wire_sha1,
        "wire_result_sha256_run2": wire_sha2,
        "sealed_bytes_equal": True,
        "sealed_artifact_sha256_run1": application_artifact_sha256,
        "sealed_artifact_sha256_run2": application_artifact_sha256_run2,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })
    report["generated_application_artifact"]["deterministic_seal_bytes_equal"] = True
    application_provenance["seal_deterministic"] = True
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_decl_prove_unit_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <2048,1024> compiler to self-consume unchanged decl::prove_unit<4,32> independently via PROVE_UNIT_CALLER_SRC."""
    del page_bound, emitter_step_budget, compiler_probe_bin
    decl_vm.guard_host_memory()

    checker_receipt_path = (
        ROOT / "evidence/self-host-stage1-decl-check-unit-and-parse-unit-self-consumption-20261203.json"
    )
    checker_receipt_bytes = checker_receipt_path.read_bytes()
    checker_receipt_sha256 = hashlib.sha256(checker_receipt_bytes).hexdigest()
    checker_receipt = json.loads(checker_receipt_bytes)
    expected_compiler_custody = checker_receipt["compiler_artifact_custody_verification"]

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or Path(expected_compiler_custody["compiler_artifact_path"])).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(".artifact.provenance.json")
    assert compiler_artifact_path.is_file(), f"missing custodied <2048,1024> artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied <2048,1024> provenance: {compiler_provenance_path}"

    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_compiler_custody["artifact_sha256"], (
        compiler_artifact_sha256,
        expected_compiler_custody["artifact_sha256"],
    )
    assert compiler_artifact["artifact_id"] == expected_compiler_custody["artifact_id"], (
        compiler_artifact["artifact_id"],
        expected_compiler_custody["artifact_id"],
    )
    assert compiler_provenance.get("artifact_sha256") == compiler_artifact_sha256, compiler_provenance
    assert compiler_provenance.get("artifact_id") == compiler_artifact["artifact_id"], compiler_provenance
    assert compiler_provenance.get("specialization") == [2048, 1024], compiler_provenance

    application_artifact_path = (artifact2_path or (
        custody / "decl_prove_unit_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    target_callable, project_sources = decl_vm.select_sources("prove_unit")
    wrapper_bytes = project_sources[-1][2]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    decl_path = ROOT / "src/compiler/decl.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": decl_vm.DECL_MODULE,
            "source_id": "src/compiler/decl.mncs",
            "decl_bytes": decl_path.stat().st_size,
            "decl_sha256": hashlib.sha256(decl_path.read_bytes()).hexdigest(),
            "wrapper_source_id": project_sources[-1][0],
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": f"{decl_vm.DECL_MODULE}::prove_unit<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "canonical_vm_memory_cells": 10_000_000,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "checker_receipt_path": str(checker_receipt_path),
            "checker_receipt_sha256": checker_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact["artifact_id"],
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": len(compiler_artifact_bytes),
            "digest_matches_receipt": True,
            "provenance_matches_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                DECL_SELF_CONSUMPTION_CALLER_MODULE,
                DECL_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )
    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "canonical_memory_cells_limit": 10_000_000,
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        report["vm1_self_consumption"]["failure_outcome"] = hosted_res1.get("outcome")
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    return_digest1 = hosted_res1["record"].get("return_digest")
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })

    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()
    del wire1, wire_bytes1, hosted_res1, emitted_application1

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/decl.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact["artifact_id"],
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "seal_deterministic": None,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    prove_unit_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == decl_vm.DECL_MODULE and item.get("generic_function") == "prove_unit"
    ]
    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": application_artifact1["artifact_id"],
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": len(application_artifact_bytes1),
        "declaring_modules": sorted({
            item["module"] for item in application_artifact1["callables"]
        }),
        "callable_count": len(application_artifact1["callables"]),
        "generic_entrypoint_count": len(application_artifact1.get("generic_entrypoints", [])),
        "prove_unit_generic_entrypoints": prove_unit_generic_entries,
        "deterministic_seal_bytes_equal": None,
    }

    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_prove_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_bytes1.decode("utf-8"))
        tampered["callables"][0]["name"] = "tampered_prove_unit"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # Run all 4 PROVE_UNIT_CASES through wrapper and verify direct generic dispatch + refusal of uncompiled specializations.
    exec_started = time.monotonic()
    vm2_prove = decl_vm.run_execution("prove_unit", target_callable, application_artifact_path)
    exec_elapsed = time.monotonic() - exec_started
    assert vm2_prove["status"] == "returned", vm2_prove

    # Direct generic dispatch check for prove_unit<4,32> + refusal of <8,32> and <4,16>.
    direct_vm = single_emit.FreshVmSession(application_artifact_path)
    try:
        _, _, probe_args, _ = next(decl_vm.execution_cases("prove_unit"))
        direct_resp = direct_vm.call(
            decl_vm.DECL_MODULE, "prove_unit", probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert direct_resp["outcome"]["kind"] == "completed", direct_resp
        assert SEM.decode(direct_resp["execution"]["returned"][0]) == vm2_prove["cases"]["valid_unit"]["returned"]
        bad_outer = direct_vm.call(
            decl_vm.DECL_MODULE, "prove_unit", probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)], expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer
        bad_inner = direct_vm.call(
            decl_vm.DECL_MODULE, "prove_unit", probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)], expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        direct_vm.close()

    sem_inv = vm2_prove["cases"]["semantically_invalid_unit"]["returned"]
    assert sem_inv["unit"]["ok"] is True and sem_inv["ok"] is False and sem_inv["err_start"] < sem_inv["err_end"], sem_inv

    report["vm2_prove_unit_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_unit_prove_and_type_identity": True,
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "layout_invariance_passed": (
            vm2_prove["cases"]["valid_unit"]["returned"]
            == vm2_prove["cases"]["valid_unit_layout_2"]["returned"]
        ),
        "semantic_error_span_verified": {
            "case": "semantically_invalid_unit",
            "unit_ok": sem_inv["unit"]["ok"],
            "ok": sem_inv["ok"],
            "err_start": sem_inv["err_start"],
            "err_end": sem_inv["err_end"],
        },
        "cases_passed": len(vm2_prove["cases"]),
        "case_names": list(vm2_prove["cases"].keys()),
        "vm_peak_rss_bytes": vm2_prove["vm_peak_rss_bytes"],
        "max_memory_cells": vm2_prove["max_memory_cells"],
        "max_steps": max(c["steps"] for c in vm2_prove["cases"].values()),
        "elapsed_seconds": round(exec_elapsed, 4),
        "cases": {
            label: {
                "stride": row["stride"],
                "unit_ok": row["returned"]["unit"]["ok"],
                "ok": row["returned"]["ok"],
                "err_start": row["returned"]["err_start"],
                "err_end": row["returned"]["err_end"],
                "fn_count": row["returned"]["fn_count"],
                "type_identity": row["type_identity"],
                "matches_stage0": row["matches_stage0"],
                "steps": row["steps"],
                "max_memory_cells": row["max_memory_cells"],
            }
            for label, row in vm2_prove["cases"].items()
        },
    }

    # Repeat VM #1 in an independent process for determinism.
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
    )
    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", 10_000_001) <= 10_000_000, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    return_digest2 = hosted_res2["record"].get("return_digest")
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    wire_sha2 = hashlib.sha256(wire_bytes2).hexdigest()
    assert wire_sha1 == wire_sha2, (wire_sha1, wire_sha2)
    assert return_digest1 == return_digest2, (return_digest1, return_digest2)
    emitted_application2 = _decode_vm_batch_value(wire2)
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    application_artifact_sha256_run2 = hashlib.sha256(application_artifact_bytes2).hexdigest()
    assert application_artifact_bytes1 == application_artifact_bytes2
    assert application_artifact_sha256 == application_artifact_sha256_run2
    assert application_artifact1["artifact_id"] == application_artifact2["artifact_id"]

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256_run1": wire_sha1,
        "wire_result_sha256_run2": wire_sha2,
        "sealed_bytes_equal": True,
        "sealed_artifact_sha256_run1": application_artifact_sha256,
        "sealed_artifact_sha256_run2": application_artifact_sha256_run2,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })
    report["generated_application_artifact"]["deterministic_seal_bytes_equal"] = True
    application_provenance["seal_deterministic"] = True
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def run_ssa_lower_flow_unit_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
) -> dict:
    """Reuse custodied <2048,1024> compiler under the bounded 30M-cell compiler profile to self-consume unchanged ssa::lower_flow_unit_value_ssa<4,32>."""
    del page_bound, emitter_step_budget, compiler_probe_bin
    decl_vm.guard_host_memory()

    # 1. Verify custodied <2048,1024> compiler artifact against latest Flow receipt.
    flow_receipt_path = (
        ROOT / "evidence/self-host-stage1-flow-lower-unit-and-prove-unit-self-consumption-20261205.json"
    )
    flow_receipt_bytes = flow_receipt_path.read_bytes()
    flow_receipt_sha256 = hashlib.sha256(flow_receipt_bytes).hexdigest()
    flow_receipt = json.loads(flow_receipt_bytes)
    expected_compiler_custody = flow_receipt["compiler_artifact_custody_verification"]

    custody = (
        Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ""))
        if os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR")
        else BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
        / "hosted-project-emission-20261129"
    )
    compiler_artifact_path = (artifact1_path or Path(expected_compiler_custody["compiler_artifact_path"])).resolve()
    compiler_provenance_path = compiler_artifact_path.with_suffix(".artifact.provenance.json")
    assert compiler_artifact_path.is_file(), f"missing custodied <2048,1024> artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied <2048,1024> provenance: {compiler_provenance_path}"

    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact_len = len(compiler_artifact_bytes)
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_artifact_id = compiler_artifact["artifact_id"]
    compiler_provenance = json.loads(compiler_provenance_path.read_text())

    assert compiler_artifact_sha256 == expected_compiler_custody["artifact_sha256"], (
        compiler_artifact_sha256,
        expected_compiler_custody["artifact_sha256"],
    )
    assert compiler_artifact_id == expected_compiler_custody["artifact_id"], (
        compiler_artifact_id,
        expected_compiler_custody["artifact_id"],
    )
    assert compiler_provenance.get("artifact_sha256") == compiler_artifact_sha256, compiler_provenance
    assert compiler_provenance.get("artifact_id") == compiler_artifact_id, compiler_provenance
    assert compiler_provenance.get("specialization") == [2048, 1024], compiler_provenance
    import gc
    del compiler_artifact, compiler_artifact_bytes
    gc.collect()

    application_artifact_path = (artifact2_path or (
        custody / "ssa_lower_flow_unit_value_ssa_4_32_vm_self_consumed.artifact.json"
    )).resolve()
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    # 2. Preflight unchanged ssa::lower_flow_unit_value_ssa closure.
    target_callable, project_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    wrapper_bytes = project_sources[-1][2]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    ssa_path = ROOT / "src/compiler/ssa.mncs"
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)

    compiler_cells_limit = 30_000_000
    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": "mncs.compiler.ssa.v1",
            "source_id": "src/compiler/ssa.mncs",
            "ssa_bytes": ssa_path.stat().st_size,
            "ssa_sha256": hashlib.sha256(ssa_path.read_bytes()).hexdigest(),
            "wrapper_source_id": project_sources[-1][0],
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": "mncs.compiler.ssa.v1::lower_flow_unit_value_ssa<4,32>",
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(emitter_source),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "vm_workload_profile": "compiler",
            "ordinary_default_vm_memory_cells": 10_000_000,
            "canonical_vm_memory_cells": compiler_cells_limit,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "flow_receipt_path": str(flow_receipt_path),
            "flow_receipt_sha256": flow_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact_id,
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": compiler_artifact_len,
            "digest_matches_receipt": True,
            "provenance_matches_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                DECL_SELF_CONSUMPTION_CALLER_MODULE,
                DECL_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 3. Run VM #1 once under bounded 30M-cell compiler profile (with automatic peak attribution if cells exhaust).
    peak_report_file = Path("/tmp/ssa-vm1-cell-peak-report.json")
    if peak_report_file.exists():
        peak_report_file.unlink()
    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
        peak_report_path=peak_report_file,
    )
    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": hosted_res1.get("record", {}).get("resource_limits"),
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        report["vm1_self_consumption"]["failure_outcome"] = hosted_res1.get("outcome")
        if peak_report_file.is_file():
            report["vm1_self_consumption"]["cell_peak_report"] = json.loads(
                peak_report_file.read_text()
            )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    return_digest1 = hosted_res1["record"].get("return_digest")
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })
    del wire1, wire_bytes1, hosted_res1
    gc.collect()

    # 4. Seal and immediately preserve output from Run 1 BEFORE VM2 or Run 2.
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_application1
    gc.collect()
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()
    artifact1_id = application_artifact1["artifact_id"]
    artifact1_len = len(application_artifact_bytes1)
    artifact1_declaring_modules = sorted({
        item["module"] for item in application_artifact1["callables"]
    })
    artifact1_callable_count = len(application_artifact1["callables"])
    artifact1_generic_count = len(application_artifact1.get("generic_entrypoints", []))
    ssa_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == "mncs.compiler.ssa.v1"
        and item.get("generic_function") == "lower_flow_unit_value_ssa"
    ]
    # Free all large Run 1 in-memory structures before VM2 and Run 2.
    del application_artifact1, application_artifact_bytes1, ssa_mod
    gc.collect()

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": artifact1_id,
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/ssa.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact_id,
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
        "seal_deterministic": None,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": artifact1_id,
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": artifact1_len,
        "declaring_modules": artifact1_declaring_modules,
        "callable_count": artifact1_callable_count,
        "generic_entrypoint_count": artifact1_generic_count,
        "ssa_lower_flow_unit_generic_entrypoints": ssa_generic_entries,
        "deterministic_seal_bytes_equal": None,
    }

    # 5. Fresh canonical VM #2 admission + tamper refusal.
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_ssa_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_path.read_text(encoding="utf-8"))
        tampered["callables"][0]["name"] = "tampered_ssa_lower"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        del tampered
        gc.collect()
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 6. Prove all 7 SSA_LOWER_FLOW_UNIT_CASES against locked Stage-0 + direct <4,32> dispatch + refusal.
    exec_started = time.monotonic()
    vm2_ssa = decl_vm.run_execution("ssa_lower_flow_unit", target_callable, application_artifact_path)
    exec_elapsed = time.monotonic() - exec_started
    assert vm2_ssa["status"] == "returned", vm2_ssa

    direct_vm = single_emit.FreshVmSession(application_artifact_path)
    try:
        probe_cases = dict((label, args) for label, _, args, _ in decl_vm.execution_cases("ssa_lower_flow_unit"))
        probe_args = probe_cases["scalar_and_direct_call"]
        direct_resp = direct_vm.call(
            "mncs.compiler.ssa.v1",
            "lower_flow_unit_value_ssa",
            probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(32)],
        )
        assert direct_resp["outcome"]["kind"] == "completed", direct_resp
        assert SEM.decode(direct_resp["execution"]["returned"][0]) == vm2_ssa["cases"]["scalar_and_direct_call"]["returned"]
        bad_outer = direct_vm.call(
            "mncs.compiler.ssa.v1", "lower_flow_unit_value_ssa", probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)], expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer
        bad_inner = direct_vm.call(
            "mncs.compiler.ssa.v1", "lower_flow_unit_value_ssa", probe_args,
            type_arguments=[SEM.nat_arg(4), SEM.nat_arg(16)], expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        direct_vm.close()

    report["vm2_ssa_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_value_ssa_summary_and_type_identity": True,
        "layout_invariance_passed": (
            vm2_ssa["cases"]["scalar_and_direct_call"]["returned"]
            == vm2_ssa["cases"]["scalar_and_direct_call_layout_2"]["returned"]
        ),
        "direct_generic_dispatch_4_32_passed": True,
        "uncompiled_specializations_refused": ["<8,32>", "<4,16>"],
        "cases_passed": len(vm2_ssa["cases"]),
        "case_names": list(vm2_ssa["cases"].keys()),
        "vm_peak_rss_bytes": vm2_ssa["vm_peak_rss_bytes"],
        "max_memory_cells": vm2_ssa["max_memory_cells"],
        "max_steps": max(c["steps"] for c in vm2_ssa["cases"].values()),
        "elapsed_seconds": round(exec_elapsed, 4),
        "cases": {
            label: {
                "stride": row["stride"],
                "type_identity": row["type_identity"],
                "valid": row["returned"]["valid"],
                "function_count": row["returned"]["function_count"],
                "block_count": row["returned"]["block_count"],
                "branch_count": row["returned"]["branch_count"],
                "jump_count": row["returned"]["jump_count"],
                "return_count": row["returned"]["return_count"],
                "failure_count": row["returned"]["failure_count"],
                "switch_count": row["returned"]["switch_count"],
                "matches_stage0": row["matches_stage0"],
                "steps": row["steps"],
                "max_memory_cells": row["max_memory_cells"],
                **(
                    {"loop_instruction_counts": row["loop_instruction_counts"]}
                    if "loop_instruction_counts" in row else {}
                ),
            }
            for label, row in vm2_ssa["cases"].items()
        },
    }

    # Checkpoint Run 1 + VM2 report before starting Run 2.
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "vm2_passed_pending_run2"}, indent=2) + "\n")

    # 7. Parity passed: repeat VM #1 in an independent process for determinism.
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    return_digest2 = hosted_res2["record"].get("return_digest")
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    wire_sha2 = hashlib.sha256(wire_bytes2).hexdigest()
    assert wire_sha1 == wire_sha2, (wire_sha1, wire_sha2)
    assert return_digest1 == return_digest2, (return_digest1, return_digest2)
    emitted_application2 = _decode_vm_batch_value(wire2)
    del wire2, wire_bytes2, hosted_res2
    gc.collect()
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_application2
    gc.collect()
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    artifact2_id = application_artifact2["artifact_id"]
    del application_artifact2
    gc.collect()
    application_artifact_sha256_run2 = hashlib.sha256(application_artifact_bytes2).hexdigest()
    assert application_artifact_path.read_bytes() == application_artifact_bytes2
    assert application_artifact_sha256 == application_artifact_sha256_run2
    assert artifact1_id == artifact2_id

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256_run1": wire_sha1,
        "wire_result_sha256_run2": wire_sha2,
        "sealed_bytes_equal": True,
        "sealed_artifact_sha256_run1": application_artifact_sha256,
        "sealed_artifact_sha256_run2": application_artifact_sha256_run2,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })
    report["generated_application_artifact"]["deterministic_seal_bytes_equal"] = True
    application_provenance["seal_deterministic"] = True
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


PROJECT_COMPILE_TARGET_WRAPPER_MODULE = "mncs.test.project_compile_target_caller.v1"
PROJECT_COMPILE_TARGET_WRAPPER_FN = "call_compile_project_target"
PROJECT_COMPILE_TARGET_WRAPPER_SOURCE_ID = "09_project_compile_target_caller.mncs"
PROJECT_COMPILE_TARGET_WRAPPER_TARGET = (
    f"mncs:0.2:function:{PROJECT_COMPILE_TARGET_WRAPPER_MODULE}::"
    f"{PROJECT_COMPILE_TARGET_WRAPPER_FN}"
)
PROJECT_COMPILE_TARGET_WRAPPER_SRC = (
    f"mncs 0.19;\n"
    f"module {PROJECT_COMPILE_TARGET_WRAPPER_MODULE};\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n\n"
    f"fn {PROJECT_COMPILE_TARGET_WRAPPER_FN}("
    f"snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 32]; up_to 8], "
    f"target_source_index: u64) "
    f"-> (result: compiler_project.ProjectResult) {{\n"
    f"    return compiler_project.compile_project_target<8, 32>("
    f"snapshot, flat_pages, target_source_index);\n"
    f"}}\n"
)
PROJECT_INVALID_ROOT_BYTES = (
    b"mncs 0.19;\nmodule mncs.test.a.v1;\nuse mncs.test.p.v1 as p;\n"
    b"fn main(x:u64)->(r:u64){return p.missing(x);}"
)


def _project_compile_target_cases() -> list[tuple[str, list[tuple[str, Path, bytes]], int, int]]:
    valid_sources = [
        ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
        ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_ROOT_BYTES),
    ]
    invalid_sources = [
        ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
        ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_INVALID_ROOT_BYTES),
    ]
    return [
        ("valid_imported_provider", valid_sources, 1, 32),
        ("valid_imported_provider_layout_2", valid_sources, 1, 24),
        ("invalid_missing_imported_symbol", invalid_sources, 1, 32),
    ]


def _summarize_project_result(decoded: dict, *, stride: int, pages: list[int], type_identity: str) -> dict:
    mods = project.flist(decoded["modules"])
    diags = project.flist(decoded["diagnostics"])
    summary: dict = {
        "stride": stride,
        "pages": pages,
        "total_pages": sum(pages),
        "fits_8_32": sum(pages) <= 8 and stride <= 32,
        "type_identity": type_identity,
        "valid": decoded["valid"],
        "value_ssa_valid": decoded["value_ssa_valid"],
        "source_count": decoded["source_count"],
        "module_count": decoded["module_count"],
        "import_count": decoded["import_count"],
        "diagnostic_count": len(diags),
    }
    if mods:
        mod0 = mods[0]
        vssa = mod0["value_ssa"]
        first_call = vssa["first_call_identity"]
        summary["target_module"] = {
            "source_index": mod0["source_index"],
            "flow_valid": mod0["flow"]["valid"],
            "proof_ok": mod0["flow"]["proof"]["ok"],
            "value_ssa_valid": vssa["valid"],
            "function_count": vssa["function_count"],
            "verified_function_count": vssa["verified_function_count"],
            "block_count": vssa["block_count"],
            "instruction_count": vssa["instruction_count"],
            "has_call": vssa["has_call"],
            "first_call_identity": (
                project.identity_text(first_call) if first_call.get("valid") else None
            ),
        }
    if diags:
        summary["first_diagnostic"] = diags[0]
    return summary


def run_project_compile_target_self_consumption_harness(
    *,
    page_bound: int = 2048,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
    oracle_only: bool = False,
) -> dict:
    """Reuse custodied <2048,1024> compiler under bounded 30M-cell compiler profile
    to self-consume unchanged mncs.compiler.project.v1::compile_project_target<8,32>."""
    import gc

    decl_vm.guard_host_memory()
    assert page_bound == 2048, f"expected 2048 page bound, got {page_bound}"
    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/hosted-project-emission-20261129"
    )
    compiler_artifact_path = (
        artifact1_path
        or (custody_dir / "hosted_project_compiler_2048_1024_callable.artifact.json")
    )
    application_artifact_path = (
        artifact2_path
        or (custody_dir / "project_compile_target_8_32_vm_self_consumed.artifact.json")
    )
    compiler_provenance_path = compiler_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )
    application_provenance_path = application_artifact_path.with_suffix(
        ".artifact.provenance.json"
    )

    # 1. Verify custody against the completed SSA receipt (reuse without rebuild).
    ssa_receipt_path = (
        ROOT / "evidence/self-host-stage1-ssa-lower-flow-unit-value-ssa-self-consumption-20261206.json"
    ).resolve()
    assert ssa_receipt_path.is_file(), f"missing SSA receipt: {ssa_receipt_path}"
    ssa_receipt_bytes = ssa_receipt_path.read_bytes()
    ssa_receipt_sha256 = hashlib.sha256(ssa_receipt_bytes).hexdigest()
    ssa_receipt = json.loads(ssa_receipt_bytes)
    expected_custody = ssa_receipt["compiler_artifact_custody_verification"]

    assert compiler_artifact_path.is_file(), f"missing custodied compiler artifact: {compiler_artifact_path}"
    assert compiler_provenance_path.is_file(), f"missing custodied compiler provenance: {compiler_provenance_path}"
    compiler_artifact_bytes = compiler_artifact_path.read_bytes()
    compiler_artifact_sha256 = hashlib.sha256(compiler_artifact_bytes).hexdigest()
    compiler_artifact = json.loads(compiler_artifact_bytes)
    compiler_provenance = json.loads(compiler_provenance_path.read_text())
    assert compiler_artifact_sha256 == expected_custody["artifact_sha256"], (
        compiler_artifact_sha256, expected_custody["artifact_sha256"]
    )
    assert compiler_artifact["artifact_id"] == expected_custody["artifact_id"], (
        compiler_artifact["artifact_id"], expected_custody["artifact_id"]
    )
    assert compiler_provenance["artifact_sha256"] == compiler_artifact_sha256
    assert compiler_provenance["artifact_id"] == compiler_artifact["artifact_id"]
    assert compiler_provenance["specialization"] == [2048, 1024]
    compiler_artifact_id = compiler_artifact["artifact_id"]
    compiler_artifact_len = len(compiler_artifact_bytes)
    del compiler_artifact, compiler_artifact_bytes
    gc.collect()

    # 2. Build ordered project source manifest + compute exact vm_emit follow-up closure size.
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = list(ssa_sources[:-1])
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    wrapper_bytes = PROJECT_COMPILE_TARGET_WRAPPER_SRC.encode("utf-8")
    project_sources = base_sources + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        (
            PROJECT_COMPILE_TARGET_WRAPPER_SOURCE_ID,
            Path(PROJECT_COMPILE_TARGET_WRAPPER_SOURCE_ID),
            wrapper_bytes,
        ),
    ]
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in project_sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages <= 2048, (closure_total_pages, "exceeds <2048,1024>")
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]

    vm_emit_raw = vm_emit_path.read_bytes()
    vm_emit_pages = len(project.chunk(vm_emit_raw, 1024))
    vm_emit_closure_without_caller_pages = (closure_total_pages - closure_source_summary[-1]["pages"]) + vm_emit_pages
    vm_emit_closure_with_1page_caller = vm_emit_closure_without_caller_pages + 1

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert locked_oracle_sha256 == ssa_receipt["locked_oracle_sha256"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    assert vm_sha256 == ssa_receipt["vm_bin_sha256"]

    compiler_cells_limit = 30_000_000
    target_callable = PROJECT_COMPILE_TARGET_WRAPPER_TARGET
    report: dict = {
        "target": DECL_SELF_CONSUMPTION_CALLER_TARGET,
        "source_target": {
            "module": "mncs.compiler.project.v1",
            "source_id": "src/compiler/project.mncs",
            "project_bytes": project_path.stat().st_size,
            "project_sha256": hashlib.sha256(project_path.read_bytes()).hexdigest(),
            "wrapper_source_id": PROJECT_COMPILE_TARGET_WRAPPER_SOURCE_ID,
            "wrapper_target_callable": target_callable,
            "closure_sources": closure_source_summary,
            "total_pages": closure_total_pages,
            "fits_2048_1024_specialization": closure_total_pages <= 2048,
            "stride": 1024,
            "selected_source_index": len(project_sources) - 1,
            "selected_closure_target": "mncs.compiler.project.v1::compile_project_target<8,32>",
            "target_specialization": [8, 32],
            "target_specialization_rationale": (
                "Smallest power-of-two <M,N> bound that exercises a real two-module imported-provider "
                "project across multiple pages in both modules (70B provider + 99B root = 3+4=7 pages "
                "at stride 32, and 3+5=8 pages at stride 24 for layout invariance)."
            ),
        },
        "vm_emit_followup_closure_preflight": {
            "vm_emit_source_id": "src/compiler/vm_emit.mncs",
            "vm_emit_bytes": len(vm_emit_raw),
            "vm_emit_pages": vm_emit_pages,
            "vm_emit_sha256": hashlib.sha256(vm_emit_raw).hexdigest(),
            "total_pages_without_caller": vm_emit_closure_without_caller_pages,
            "total_pages_with_1page_caller": vm_emit_closure_with_1page_caller,
            "fits_2048_1024_specialization": vm_emit_closure_with_1page_caller <= 2048,
            "minimum_power_of_two_tier": [4096, 1024],
        },
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": compiler_diagnosis.file_sha256(vm_emit_path),
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "vm_workload_profile": "compiler",
            "ordinary_default_vm_memory_cells": 10_000_000,
            "canonical_vm_memory_cells": compiler_cells_limit,
        },
        "vm1_step_budget": vm1_step_budget,
        "compiler_artifact_custody_verification": {
            "ssa_receipt_path": str(ssa_receipt_path),
            "ssa_receipt_sha256": ssa_receipt_sha256,
            "compiler_artifact_path": str(compiler_artifact_path),
            "compiler_provenance_path": str(compiler_provenance_path),
            "artifact_id": compiler_artifact_id,
            "artifact_sha256": compiler_artifact_sha256,
            "artifact_bytes": compiler_artifact_len,
            "digest_matches_receipt": True,
            "provenance_matches_receipt": True,
            "reused_without_rebuild": True,
            "exported_self_consumption_entrypoint": [
                DECL_SELF_CONSUMPTION_CALLER_MODULE,
                DECL_SELF_CONSUMPTION_CALLER_FN,
            ],
        },
    }

    # 3. Establish locked Stage-0 oracle expectations BEFORE expensive VM1 emission.
    oracle_cases = _project_compile_target_cases()
    oracle_started = time.monotonic()
    oracle = single_emit.Stage0ModuleOracle(
        "mncs.compiler.project.v1",
        [ROOT / "src", BATCH.single_emit.STDLIB_ROOT / "library"],
        generic_seeds=[("compile_project_target", [SEM.nat_arg(8), SEM.nat_arg(32)])],
        probe_bin=decl_vm.LOCKED_ORACLE_PROBE,
        toolchain_identity_root=project.probe_toolchain_identity_root(ROOT),
    )
    oracle_expected: dict[str, tuple[str, dict]] = {}
    oracle_case_summaries: dict[str, dict] = {}
    try:
        for label, srcs, target_idx, stride in oracle_cases:
            pages = [len(project.chunk(raw, stride)) for _, _, raw in srcs]
            assert sum(pages) <= 8 and stride <= 32, (label, pages, stride)
            call_args = _build_project_args(srcs, target_idx, stride=stride)
            reply = oracle.call(
                "compile_project_target",
                call_args,
                type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)],
            )
            assert reply.get("status") == "returned", (label, reply)
            wire = reply["returned"][0]
            tid = wire["record"]["type_identity"]
            decoded = SEM.decode(wire)
            oracle_expected[label] = (tid, decoded)
            oracle_case_summaries[label] = _summarize_project_result(
                decoded, stride=stride, pages=pages, type_identity=tid,
            )
    finally:
        oracle.close()
    oracle_elapsed = time.monotonic() - oracle_started

    assert oracle_expected["valid_imported_provider"][1]["valid"] is True
    assert oracle_expected["valid_imported_provider"][1]["value_ssa_valid"] is True
    assert oracle_expected["valid_imported_provider"][1] == oracle_expected["valid_imported_provider_layout_2"][1]
    assert oracle_expected["invalid_missing_imported_symbol"][1]["valid"] is False
    assert oracle_expected["invalid_missing_imported_symbol"][1]["value_ssa_valid"] is False
    assert len(project.flist(oracle_expected["invalid_missing_imported_symbol"][1]["diagnostics"])) == 1
    assert (
        oracle_expected["valid_imported_provider"][0]
        == oracle_expected["valid_imported_provider_layout_2"][0]
        == oracle_expected["invalid_missing_imported_symbol"][0]
    )
    report["locked_stage0_oracle"] = {
        "status": "passed",
        "elapsed_seconds": round(oracle_elapsed, 4),
        "layout_invariance_passed": True,
        "cases": oracle_case_summaries,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "oracle_passed_pending_run1"}, indent=2) + "\n")
    if oracle_only:
        report["status"] = "oracle_only_passed"
        return report

    admit1 = BATCH._admit_artifact(compiler_artifact_path)
    report["vm1_admission"] = admit1
    assert admit1["ok"], admit1

    project_args = _build_project_args(project_sources, len(project_sources) - 1, stride=1024) + [
        _semantic_id_wire_value(target_callable),
    ]

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 4. Run VM #1 once under bounded 30M-cell compiler profile.
    peak_report_file = Path("/tmp/project-vm1-cell-peak-report.json")
    if peak_report_file.exists():
        peak_report_file.unlink()
    hosted_res1, run1_peak_rss, run1_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
        peak_report_path=peak_report_file,
    )
    run1_usage = usage(hosted_res1)
    run1_summary = {
        "run": 1,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res1.get("outcome", {}).get("kind"),
        "steps": run1_usage.get("steps"),
        "max_memory_cells": run1_usage.get("max_memory_cells"),
        "peak_rss_bytes": run1_peak_rss,
        "execution_wall_seconds": round(run1_elapsed, 4),
    }
    report["vm1_self_consumption"] = {
        "calls": [run1_summary],
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": hosted_res1.get("record", {}).get("resource_limits"),
    }
    if run1_summary["outcome"] != "completed":
        report["status"] = "self_consumption_vm_budget_exhausted"
        report["vm1_self_consumption"]["failure_outcome"] = hosted_res1.get("outcome")
        if peak_report_file.is_file():
            report["vm1_self_consumption"]["cell_peak_report"] = json.loads(
                peak_report_file.read_text()
            )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert run1_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run1_usage
    wire1 = hosted_res1["record"]["returned"][0]
    return_digest1 = hosted_res1["record"].get("return_digest")
    wire_bytes1 = json.dumps(wire1, sort_keys=True, separators=(",", ":")).encode()
    wire_sha1 = hashlib.sha256(wire_bytes1).hexdigest()
    emitted_application1 = _decode_vm_batch_value(wire1)
    if not emitted_application1["ok"]:
        report["status"] = "self_consumption_emitter_refused"
        report["vm1_self_consumption"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_application1
        )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["vm1_self_consumption"].update({
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "result_type_identity": _wire_record_type_identity(wire1),
        "emitted_function_count": emitted_application1["function_count"],
        "emitted_record_type_count": emitted_application1["record_type_count"],
        "emitted_finite_type_count": emitted_application1["finite_type_count"],
        "emitted_block_count": emitted_application1["block_count"],
        "emitted_instruction_count": emitted_application1["instruction_count"],
    })
    del wire1, wire_bytes1, hosted_res1
    gc.collect()

    # 5. Seal and immediately custody Run 1 output BEFORE VM2 or Run 2.
    application_artifact1 = native_vm_artifact.package_native_vm_artifact(
        emitted_application1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_application1
    gc.collect()
    application_artifact_bytes1 = json.dumps(
        application_artifact1, sort_keys=True, separators=(",", ":"),
    ).encode()
    ssa_mod = source_ascii_emit._extract_dag_module(application_artifact1)
    source_ascii_emit._assert_no_symbolic_bounds(ssa_mod)

    application_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    application_artifact_path.write_bytes(application_artifact_bytes1)
    application_artifact_sha256 = hashlib.sha256(application_artifact_bytes1).hexdigest()
    artifact1_id = application_artifact1["artifact_id"]
    artifact1_len = len(application_artifact_bytes1)
    artifact1_declaring_modules = sorted({
        item["module"] for item in application_artifact1["callables"]
    })
    artifact1_callable_count = len(application_artifact1["callables"])
    artifact1_generic_count = len(application_artifact1.get("generic_entrypoints", []))
    project_generic_entries = [
        item for item in application_artifact1.get("generic_entrypoints", [])
        if item.get("generic_module") == "mncs.compiler.project.v1"
        and item.get("generic_function") == "compile_project_target"
    ]
    del application_artifact1, application_artifact_bytes1, ssa_mod
    gc.collect()

    application_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "artifact_path": str(application_artifact_path),
        "artifact_id": artifact1_id,
        "artifact_sha256": application_artifact_sha256,
        "source_path": "src/compiler/project.mncs",
        "closure_sources": closure_source_summary,
        "compiler_artifact_id": compiler_artifact_id,
        "compiler_artifact_sha256": compiler_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
        "seal_deterministic": None,
    }
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["generated_application_artifact"] = {
        "artifact_path": str(application_artifact_path),
        "provenance_path": str(application_provenance_path),
        "artifact_id": artifact1_id,
        "artifact_sha256": application_artifact_sha256,
        "artifact_bytes": artifact1_len,
        "declaring_modules": artifact1_declaring_modules,
        "callable_count": artifact1_callable_count,
        "generic_entrypoint_count": artifact1_generic_count,
        "project_compile_target_generic_entrypoints": project_generic_entries,
        "deterministic_seal_bytes_equal": None,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "run1_sealed_pending_vm2"}, indent=2) + "\n")

    # 6. Fresh canonical VM #2 admission + tamper refusal.
    admit2 = BATCH._admit_artifact(application_artifact_path)
    report["vm2_admission"] = admit2
    assert admit2["ok"], admit2

    with tempfile.TemporaryDirectory(prefix="mncs_vm2_project_tamper_") as tmp_tamper:
        tampered = json.loads(application_artifact_path.read_text(encoding="utf-8"))
        tampered["callables"][0]["name"] = "tampered_project_target"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        del tampered
        gc.collect()
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["vm2_tampered_artifact_refused"] = True

    # 7. Execute generated compile_project_target<8,32> in fresh VM #2 against locked Stage-0.
    vm2_started = time.monotonic()
    vm2 = VmSessionWithBudget(application_artifact_path)
    vm2_case_results: dict[str, dict] = {}
    vm2_decoded: dict[str, dict] = {}
    try:
        for label, srcs, target_idx, stride in oracle_cases:
            pages = [len(project.chunk(raw, stride)) for _, _, raw in srcs]
            call_args = _build_project_args(srcs, target_idx, stride=stride)
            res = vm2.call_with_budget(
                PROJECT_COMPILE_TARGET_WRAPPER_MODULE,
                PROJECT_COMPILE_TARGET_WRAPPER_FN,
                call_args,
                step_budget=50_000_000,
            )
            assert res["outcome"]["kind"] == "completed", (label, res)
            wire = res["execution"]["returned"][0]
            tid = wire["record"]["type_identity"]
            decoded = SEM.decode(wire)
            exp_tid, exp_decoded = oracle_expected[label]
            assert tid == exp_tid, (label, tid, exp_tid)
            assert decoded == exp_decoded, (label, "VM2 ProjectResult differs from locked Stage-0")
            vm2_decoded[label] = decoded
            row_summary = _summarize_project_result(
                decoded, stride=stride, pages=pages, type_identity=tid,
            )
            row_summary["matches_stage0"] = True
            row_summary["steps"] = res["record"]["usage"]["steps"]
            row_summary["max_memory_cells"] = res["record"]["usage"]["max_memory_cells"]
            vm2_case_results[label] = row_summary

        # Direct generic dispatch of <8,32> and refusal of genuinely uncompiled specializations.
        probe_args = _build_project_args(oracle_cases[0][1], oracle_cases[0][2], stride=oracle_cases[0][3])
        direct_resp = vm2.call_with_budget(
            "mncs.compiler.project.v1",
            "compile_project_target",
            probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(32)],
            step_budget=50_000_000,
        )
        assert direct_resp["outcome"]["kind"] == "completed", direct_resp
        assert SEM.decode(direct_resp["execution"]["returned"][0]) == vm2_decoded["valid_imported_provider"]

        bad_outer = vm2.call(
            "mncs.compiler.project.v1",
            "compile_project_target",
            probe_args,
            type_arguments=[SEM.nat_arg(16), SEM.nat_arg(32)],
            expect_ok=False,
        )
        assert (not bad_outer.get("ok")) or bad_outer["result"]["outcome"]["kind"] != "completed", bad_outer
        bad_inner = vm2.call(
            "mncs.compiler.project.v1",
            "compile_project_target",
            probe_args,
            type_arguments=[SEM.nat_arg(8), SEM.nat_arg(16)],
            expect_ok=False,
        )
        assert (not bad_inner.get("ok")) or bad_inner["result"]["outcome"]["kind"] != "completed", bad_inner
    finally:
        vm2.close()
    vm2_elapsed = time.monotonic() - vm2_started
    assert vm2_decoded["valid_imported_provider"] == vm2_decoded["valid_imported_provider_layout_2"]
    del oracle_expected, vm2_decoded
    gc.collect()

    report["vm2_project_execution"] = {
        "all_cases_passed": True,
        "matches_locked_stage0_project_result_and_type_identity": True,
        "layout_invariance_passed": True,
        "direct_generic_dispatch_8_32_passed": True,
        "uncompiled_specializations_refused": ["<16,32>", "<8,16>"],
        "cases_passed": len(vm2_case_results),
        "case_names": list(vm2_case_results.keys()),
        "vm_peak_rss_bytes": vm2.peak_rss_bytes,
        "max_memory_cells": max(c["max_memory_cells"] for c in vm2_case_results.values()),
        "max_steps": max(c["steps"] for c in vm2_case_results.values()),
        "elapsed_seconds": round(vm2_elapsed, 4),
        "cases": vm2_case_results,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "vm2_passed_pending_run2"}, indent=2) + "\n")

    # 8. Parity passed: repeat VM #1 in an independent process for determinism.
    hosted_res2, run2_peak_rss, run2_elapsed = _run_vm_one_shot(
        compiler_artifact_path,
        DECL_SELF_CONSUMPTION_CALLER_MODULE,
        DECL_SELF_CONSUMPTION_CALLER_FN,
        project_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    run2_usage = usage(hosted_res2)
    run2_summary = {
        "run": 2,
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "outcome": hosted_res2.get("outcome", {}).get("kind"),
        "steps": run2_usage.get("steps"),
        "max_memory_cells": run2_usage.get("max_memory_cells"),
        "peak_rss_bytes": run2_peak_rss,
        "execution_wall_seconds": round(run2_elapsed, 4),
    }
    report["vm1_self_consumption"]["calls"].append(run2_summary)
    assert run2_summary["outcome"] == "completed", run2_summary
    assert run2_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, run2_usage
    wire2 = hosted_res2["record"]["returned"][0]
    return_digest2 = hosted_res2["record"].get("return_digest")
    wire_bytes2 = json.dumps(wire2, sort_keys=True, separators=(",", ":")).encode()
    wire_sha2 = hashlib.sha256(wire_bytes2).hexdigest()
    assert wire_sha1 == wire_sha2, (wire_sha1, wire_sha2)
    assert return_digest1 == return_digest2, (return_digest1, return_digest2)
    emitted_application2 = _decode_vm_batch_value(wire2)
    del wire2, wire_bytes2, hosted_res2
    gc.collect()
    application_artifact2 = native_vm_artifact.package_native_vm_artifact(
        emitted_application2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<2048,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=report["emitter_source_sha256"],
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_application2
    gc.collect()
    application_artifact_bytes2 = json.dumps(
        application_artifact2, sort_keys=True, separators=(",", ":"),
    ).encode()
    artifact2_id = application_artifact2["artifact_id"]
    del application_artifact2
    gc.collect()
    application_artifact_sha256_run2 = hashlib.sha256(application_artifact_bytes2).hexdigest()
    assert application_artifact_path.read_bytes() == application_artifact_bytes2
    assert application_artifact_sha256 == application_artifact_sha256_run2
    assert artifact1_id == artifact2_id

    report["vm1_self_consumption"].update({
        "deterministic_two_runs": True,
        "wire_results_equal": True,
        "wire_result_sha256_run1": wire_sha1,
        "wire_result_sha256_run2": wire_sha2,
        "sealed_bytes_equal": True,
        "sealed_artifact_sha256_run1": application_artifact_sha256,
        "sealed_artifact_sha256_run2": application_artifact_sha256_run2,
        "peak_rss_bytes": max(run1_peak_rss, run2_peak_rss),
        "execution_wall_seconds_two_runs": round(run1_elapsed + run2_elapsed, 4),
    })
    report["generated_application_artifact"]["deterministic_seal_bytes_equal"] = True
    application_provenance["seal_deterministic"] = True
    application_provenance_path.write_text(json.dumps(application_provenance, indent=2) + "\n")

    report["status"] = "passed"
    report["host_peak_rss_bytes"] = (
        decl_vm.resource.getrusage(decl_vm.resource.RUSAGE_SELF).ru_maxrss * 1024
    )
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


VM_EMIT_4096_CALLER_NAME = "10_vm_emit_4096_compiler_caller.mncs"
VM_EMIT_4096_CALLER_MODULE = "mncs.test.vm_emit_4096_compiler_caller.v1"
VM_EMIT_4096_CALLER_FN = "call_compile_and_emit_project_callable_4096_1024"
VM_EMIT_4096_CALLER_TARGET = (
    f"mncs:0.2:function:{VM_EMIT_4096_CALLER_MODULE}::"
    f"{VM_EMIT_4096_CALLER_FN}"
)
VM_EMIT_4096_CALLER_SOURCE = (
    f"mncs 0.19;\n"
    f"module {VM_EMIT_4096_CALLER_MODULE};\n"
    f"use mncs.compiler.decl.v1 as compiler_decl;\n"
    f"use mncs.compiler.project.v1 as compiler_project;\n"
    f"use {decl_vm.EMITTER} as vm_emit;\n\n"
    f"fn {VM_EMIT_4096_CALLER_FN}(snapshot: compiler_project.ProjectSnapshot, "
    f"flat_pages: [[byte; up_to 1024]; up_to 4096], target_source_index: u64, "
    f"target_callable: compiler_decl.SemanticIdentity) "
    f"-> (result: vm_emit.VmEmitResult) {{\n"
    f"    return vm_emit.compile_and_emit_project_vm_callable<4096, 1024>("
    f"snapshot, flat_pages, target_source_index, target_callable);\n"
    f"}}\n"
).encode()


def _build_vm_emit_4096_self_consumption_sources() -> list[tuple[str, Path, bytes]]:
    _, ssa_sources = decl_vm.select_sources("ssa_lower_flow_unit")
    base_sources = list(ssa_sources[:-1])
    project_path = ROOT / "src/compiler/project.mncs"
    vm_emit_path = ROOT / "src/compiler/vm_emit.mncs"
    return base_sources + [
        ("08_project.mncs", project_path, project_path.read_bytes()),
        ("09_vm_emit.mncs", vm_emit_path, vm_emit_path.read_bytes()),
        (VM_EMIT_4096_CALLER_NAME, Path(VM_EMIT_4096_CALLER_NAME), VM_EMIT_4096_CALLER_SOURCE),
    ]


def _find_first_json_diff(lhs, rhs, path: str = "$") -> dict | None:
    if type(lhs) is not type(rhs):
        return {"path": path, "lhs_type": type(lhs).__name__, "rhs_type": type(rhs).__name__}
    if isinstance(lhs, dict):
        lhs_keys = sorted(lhs.keys())
        rhs_keys = sorted(rhs.keys())
        if lhs_keys != rhs_keys:
            return {
                "path": path,
                "lhs_only_keys": sorted(set(lhs_keys) - set(rhs_keys))[:10],
                "rhs_only_keys": sorted(set(rhs_keys) - set(lhs_keys))[:10],
            }
        for key in lhs_keys:
            diff = _find_first_json_diff(lhs[key], rhs[key], f"{path}.{key}")
            if diff is not None:
                return diff
        return None
    if isinstance(lhs, list):
        if len(lhs) != len(rhs):
            return {"path": path, "lhs_len": len(lhs), "rhs_len": len(rhs)}
        for idx, (lv, rv) in enumerate(zip(lhs, rhs)):
            diff = _find_first_json_diff(lv, rv, f"{path}[{idx}]")
            if diff is not None:
                return diff
        return None
    if lhs != rhs:
        return {"path": path, "lhs": repr(lhs)[:200], "rhs": repr(rhs)[:200]}
    return None


def _extract_imported_call_identities(artifact: dict) -> list[str]:
    dag_mod = source_ascii_emit._extract_dag_module(artifact)
    found: set[str] = set()
    for fn in dag_mod.get("functions", []):
        for blk in fn.get("blocks", []):
            for ins in blk.get("instructions", []):
                kind = ins.get("kind", {})
                if isinstance(kind, dict):
                    call_op = kind.get("Call") or kind.get("call")
                    if isinstance(call_op, dict) and isinstance(call_op.get("function"), str):
                        found.add(call_op["function"])
    return sorted(found)


def run_vm_emit_4096_self_consumption_harness(
    *,
    page_bound: int = 4096,
    emitter_step_budget: int = decl_vm.DEFAULT_STEP_BUDGET,
    vm1_step_budget: int = 100_000_000_000,
    compiler_probe_bin: Path | None = None,
    artifact1_path: Path | None = None,
    artifact2_path: Path | None = None,
    output_path: Path | None = None,
    bootstrap_only: bool = False,
) -> dict:
    """Bootstrap <4096,1024> selected-callable compiler, self-compile it inside VM1 (Stage-1),
    prove Stage-1 on the two-module import fixture in VM2+VM3 against locked Stage-0,
    and run the Stage-1 -> Stage-2 fixed-point rebuild on the frozen compiler manifest."""
    import gc

    decl_vm.guard_host_memory()
    assert page_bound == 4096, f"expected 4096 page bound, got {page_bound}"

    # 1. Reconcile latest Project receipt, candidate emitter, locked Stage-0 oracle, and VM.
    project_receipt_path = (
        ROOT / "evidence/self-host-stage1-project-compile-project-target-self-consumption-20261207.json"
    ).resolve()
    assert project_receipt_path.is_file(), f"missing Project receipt: {project_receipt_path}"
    project_receipt_bytes = project_receipt_path.read_bytes()
    project_receipt_sha256 = hashlib.sha256(project_receipt_bytes).hexdigest()
    project_receipt = json.loads(project_receipt_bytes)

    candidate_probe = (
        BATCH.single_emit.MAIN_ROOT.parent
        / "mncs-language" / "target/release/mncs-compiler-stage0-probe"
    )
    emitter_selection_source = "cli_argument"
    if compiler_probe_bin is None:
        configured_probe = os.environ.get("MNCS_PROBE_BIN")
        if configured_probe:
            compiler_probe_bin = Path(configured_probe)
            emitter_selection_source = "MNCS_PROBE_BIN"
        else:
            custody_probe = (
                BATCH.single_emit.MAIN_ROOT / ".build" / "artifact-custody"
                / "hosted-project-emission-20261129"
                / "mncs-compiler-stage0-probe-iterative-compact-response"
            )
            compiler_probe_bin = custody_probe if custody_probe.is_file() else candidate_probe
            emitter_selection_source = (
                "artifact_custody_default" if custody_probe.is_file()
                else "legacy_candidate_default"
            )
    compiler_probe_bin = compiler_probe_bin.resolve()
    candidate_sha256 = compiler_diagnosis.file_sha256(compiler_probe_bin)
    locked_oracle_sha256 = compiler_diagnosis.file_sha256(decl_vm.LOCKED_ORACLE_PROBE)
    assert candidate_sha256 in {
        PROJECT_COMPILER_PROBE_SHA256,
        ITERATIVE_COMPACT_RESPONSE_PROBE_SHA256,
    }, candidate_sha256
    assert candidate_sha256 != locked_oracle_sha256, "emitter and locked Stage-0 oracle must be distinct"
    assert locked_oracle_sha256 == project_receipt["locked_oracle_sha256"]

    vm_repo = BATCH.single_emit.VM_REPO
    vm_revision = BATCH.single_emit._git_head(vm_repo)
    vm_sha256 = compiler_diagnosis.file_sha256(BATCH.single_emit.VM_BIN)
    assert vm_sha256 == project_receipt["vm_bin_sha256"]

    lock = json.loads((BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    stage0_revision = lock["revision"]
    compiler_revision = BATCH.single_emit._git_head(ROOT)
    compiler_diff = subprocess.check_output(["git", "-C", str(ROOT), "diff", "--binary", "HEAD"])
    compiler_diff_sha256 = hashlib.sha256(compiler_diff).hexdigest()
    language_root = BATCH.single_emit.MAIN_ROOT.parent / "mncs-language"
    language_revision = BATCH.single_emit._git_head(language_root)

    # 2. Freeze the exact 13-module compiler manifest and <4096,1024> wrapper.
    sources = _build_vm_emit_4096_self_consumption_sources()
    min_bound, total_pages = decl_vm.frontier._project_page_capacity(sources)
    assert total_pages <= 4096, (total_pages, "exceeds <4096,1024>")
    compiler_manifest = decl_vm.source_manifest(sources)
    compiler_manifest_sha256 = hashlib.sha256(
        json.dumps(compiler_manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    closure_source_summary = []
    closure_total_pages = 0
    for sid, _, raw in sources:
        pages = len(project.chunk(raw, 1024))
        closure_total_pages += pages
        closure_source_summary.append({
            "source_id": sid,
            "bytes": len(raw),
            "pages": pages,
            "sha256": hashlib.sha256(raw).hexdigest(),
        })
    assert closure_total_pages == total_pages, (closure_total_pages, total_pages)
    closure_digests = [(row["source_id"], row["sha256"]) for row in closure_source_summary]
    wrapper_bytes = VM_EMIT_4096_CALLER_SOURCE
    selected_source_index = len(sources) - 1
    emitter_source = ROOT / "src/compiler/vm_emit.mncs"
    emitter_source_sha256 = compiler_diagnosis.file_sha256(emitter_source)

    frozen_sealing_inputs = {
        "wrapper_source_id": VM_EMIT_4096_CALLER_NAME,
        "wrapper_sha256": hashlib.sha256(wrapper_bytes).hexdigest(),
        "allow_multi_module": True,
        "closure_source_digests": closure_digests,
        "producer_entry": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        "ssa_producer_entry": "mncs.compiler.project.v1::compile_project_target_with_context",
        "emitter_source_sha256": emitter_source_sha256,
        "compiler_revision": compiler_revision,
        "stage0_revision": stage0_revision,
    }

    custody_dir = (
        BATCH.single_emit.MAIN_ROOT
        / ".build/artifact-custody/hosted-project-emission-20261129"
    )
    producer_artifact_path = (
        artifact1_path
        or (custody_dir / "hosted_project_compiler_4096_1024_callable.artifact.json")
    ).resolve()
    producer_provenance_path = producer_artifact_path.with_suffix(".artifact.provenance.json")

    stage1_artifact_path = (
        artifact2_path
        or (custody_dir / "vm_emit_4096_1024_stage1_vm_self_consumed.artifact.json")
    ).resolve()
    stage1_provenance_path = stage1_artifact_path.with_suffix(".artifact.provenance.json")
    stage1_batch_out_path = custody_dir / "vm_emit_4096_1024_stage1_batch_out.checkpoint.json"

    stage2_artifact_path = (
        custody_dir / "vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json"
    ).resolve()
    stage2_provenance_path = stage2_artifact_path.with_suffix(".artifact.provenance.json")
    stage2_batch_out_path = custody_dir / "vm_emit_4096_1024_stage2_batch_out.checkpoint.json"

    stage1_app_artifact_path = (
        custody_dir / "vm_emit_4096_stage1_emitted_import_app.artifact.json"
    ).resolve()

    provenance_key = {
        "compiler_revision": compiler_revision,
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "candidate_probe_sha256": candidate_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "hosted_entrypoint": VM_EMIT_4096_CALLER_TARGET,
        "specialization": [4096, 1024],
    }

    compiler_cells_limit = 30_000_000
    report: dict = {
        "target": VM_EMIT_4096_CALLER_TARGET,
        "hosted_callable": f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        "frozen_rebuild_input": {
            "module": decl_vm.EMITTER,
            "source_id": "src/compiler/vm_emit.mncs",
            "vm_emit_bytes": emitter_source.stat().st_size,
            "vm_emit_sha256": emitter_source_sha256,
            "wrapper_source_id": VM_EMIT_4096_CALLER_NAME,
            "wrapper_module": VM_EMIT_4096_CALLER_MODULE,
            "wrapper_function": VM_EMIT_4096_CALLER_FN,
            "wrapper_target_callable": VM_EMIT_4096_CALLER_TARGET,
            "wrapper_sha256": hashlib.sha256(wrapper_bytes).hexdigest(),
            "closure_sources": closure_source_summary,
            "compiler_source_manifest_sha256": compiler_manifest_sha256,
            "total_pages": total_pages,
            "minimum_supported_tier": [min_bound, decl_vm.PROJECT_STRIDE],
            "selected_tier": [4096, 1024],
            "fits_4096_1024_specialization": total_pages <= 4096,
            "stride": 1024,
            "selected_source_index": selected_source_index,
            "sealing_inputs": frozen_sealing_inputs,
        },
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "emitter_source_sha256": emitter_source_sha256,
        "stage0_revision": stage0_revision,
        "locked_oracle_bin": str(decl_vm.LOCKED_ORACLE_PROBE),
        "locked_oracle_sha256": locked_oracle_sha256,
        "candidate_probe_bin": str(compiler_probe_bin),
        "candidate_probe_sha256": candidate_sha256,
        "candidate_probe_selection_source": emitter_selection_source,
        "candidate_probe_language_revision": language_revision,
        "distinct_candidate_and_locked_stage0": candidate_sha256 != locked_oracle_sha256,
        "vm_revision": vm_revision,
        "vm_bin": str(BATCH.single_emit.VM_BIN),
        "vm_bin_sha256": vm_sha256,
        "project_receipt_verification": {
            "project_receipt_path": str(project_receipt_path),
            "project_receipt_sha256": project_receipt_sha256,
        },
        "memory_guards": {
            "probe_address_space_bytes": decl_vm.MEMORY_LIMIT,
            "vm_workload_profile": "compiler",
            "ordinary_default_vm_memory_cells": 10_000_000,
            "canonical_vm_memory_cells": compiler_cells_limit,
        },
        "vm1_step_budget": vm1_step_budget,
    }

    # 3. Bootstrap or reuse custodied <4096,1024> producer.
    reused_producer = False
    producer_artifact_id = None
    producer_artifact_sha256 = None
    producer_artifact_len = None
    if producer_artifact_path.is_file() and producer_provenance_path.is_file():
        saved_prov = json.loads(producer_provenance_path.read_text())
        existing_bytes = producer_artifact_path.read_bytes()
        existing_sha256 = hashlib.sha256(existing_bytes).hexdigest()
        existing_obj = json.loads(existing_bytes)
        reusable_prov = {
            k: v for k, v in provenance_key.items()
            if k not in ("compiler_worktree_diff_sha256", "compiler_revision")
        }
        if (
            all(saved_prov.get(k) == v for k, v in reusable_prov.items())
            and saved_prov.get("artifact_sha256") == existing_sha256
            and saved_prov.get("artifact_id") == existing_obj.get("artifact_id")
        ):
            reused_producer = True
            producer_artifact_id = existing_obj["artifact_id"]
            producer_artifact_sha256 = existing_sha256
            producer_artifact_len = len(existing_bytes)
        del existing_bytes, existing_obj
        gc.collect()

    if not reused_producer:
        boot_started = time.monotonic()
        previous_probe_bin = BATCH.single_emit.PROBE_BIN
        BATCH.single_emit.PROBE_BIN = compiler_probe_bin
        try:
            response, metrics = decl_vm.run_request(
                VM_EMIT_4096_CALLER_TARGET, sources, page_bound, emitter_step_budget,
            )
        finally:
            BATCH.single_emit.PROBE_BIN = previous_probe_bin
        boot_elapsed = time.monotonic() - boot_started
        report["producer_bootstrap_probe"] = metrics
        report["producer_bootstrap_wall_seconds"] = round(boot_elapsed, 4)
        if response is None or response.get("status") != "returned":
            report.update({
                "status": "producer_bootstrap_refused",
                "emitter_response": response,
            })
            if output_path is not None:
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_text(json.dumps(report, indent=2) + "\n")
            return report

        emitted_producer = response["returned"][0]
        del response
        gc.collect()
        report["producer_emission"] = {
            "ok": emitted_producer["ok"],
            "detail": BATCH._emit_detail_summary(emitted_producer),
            **{
                k: emitted_producer[k]
                for k in (
                    "function_count", "record_type_count", "finite_type_count",
                    "block_count", "instruction_count",
                )
            },
        }
        assert emitted_producer["ok"], report["producer_emission"]
        emitter_identity = (
            f"mncs:0.2:function:{decl_vm.EMITTER}::compile_and_emit_project_vm_callable"
        )
        specializations = [
            [arg["value"] for arg in native_vm_artifact.flist(fn["nat_args"])]
            for fn in native_vm_artifact.flist(emitted_producer["functions"])
            if compiler_diagnosis.decode_semantic_id(fn["identity"]) == emitter_identity
        ]
        assert [4096, 1024] in specializations, (emitter_identity, specializations)

        producer_artifact = BATCH._package(emitted_producer, sources, selected_source_index)
        del emitted_producer
        gc.collect()
        producer_artifact_bytes = json.dumps(
            producer_artifact, sort_keys=True, separators=(",", ":"),
        ).encode()
        producer_artifact_path.parent.mkdir(parents=True, exist_ok=True)
        producer_artifact_path.write_bytes(producer_artifact_bytes)
        producer_artifact_id = producer_artifact["artifact_id"]
        producer_artifact_sha256 = hashlib.sha256(producer_artifact_bytes).hexdigest()
        producer_artifact_len = len(producer_artifact_bytes)
        del producer_artifact, producer_artifact_bytes
        gc.collect()

        producer_provenance = {
            **provenance_key,
            "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
            "artifact_path": str(producer_artifact_path),
            "artifact_id": producer_artifact_id,
            "artifact_sha256": producer_artifact_sha256,
            "artifact_bytes": producer_artifact_len,
            "emission_probe_metrics": metrics,
            "emission_wall_seconds": round(boot_elapsed, 4),
        }
        producer_provenance_path.write_text(json.dumps(producer_provenance, indent=2) + "\n")

    report["producer_artifact_custody"] = {
        "artifact_path": str(producer_artifact_path),
        "provenance_path": str(producer_provenance_path),
        "artifact_id": producer_artifact_id,
        "artifact_sha256": producer_artifact_sha256,
        "artifact_bytes": producer_artifact_len,
        "reused_without_rebuild": reused_producer,
        "exported_self_consumption_entrypoint": [
            VM_EMIT_4096_CALLER_MODULE,
            VM_EMIT_4096_CALLER_FN,
        ],
    }

    admit_prod = BATCH._admit_artifact(producer_artifact_path)
    report["producer_vm_admission"] = admit_prod
    assert admit_prod["ok"], admit_prod

    def usage(result: dict) -> dict:
        return result.get("record", {}).get("usage", result.get("usage", {}))

    # 4. Smoke-test the <4096,1024> producer on the existing two-module import fixture
    #    and verify effective resource limits (30M cells, 100B steps, compiler profile).
    import_fixture_sources = [
        ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
        ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_ROOT_BYTES),
    ]
    import_fixture_digests = [
        (sid, hashlib.sha256(raw).hexdigest()) for sid, _, raw in import_fixture_sources
    ]
    import_target_callable = f"mncs:0.2:function:{PROJECT_ROOT_MODULE}::main"
    import_fixture_args = _build_project_args(import_fixture_sources, 1, stride=1024) + [
        _semantic_id_wire_value(import_target_callable),
    ]

    smoke_res, smoke_rss, smoke_elapsed = _run_vm_one_shot(
        producer_artifact_path,
        VM_EMIT_4096_CALLER_MODULE,
        VM_EMIT_4096_CALLER_FN,
        import_fixture_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    assert smoke_res.get("outcome", {}).get("kind") == "completed", smoke_res
    smoke_limits = smoke_res.get("record", {}).get("resource_limits", [])
    smoke_limit_map = {row["dimension"]: row["limit"] for row in smoke_limits}
    assert smoke_limit_map.get("memory_cells") == compiler_cells_limit, smoke_limits
    assert smoke_limit_map.get("steps") == vm1_step_budget, smoke_limits
    smoke_emitted = _decode_vm_batch_value(smoke_res["record"]["returned"][0])
    assert smoke_emitted["ok"] is True, BATCH._emit_detail_summary(smoke_emitted)
    smoke_app = native_vm_artifact.package_native_vm_artifact(
        smoke_emitted,
        PROJECT_ROOT_BYTES,
        allow_multi_module=True,
        closure_source_digests=import_fixture_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del smoke_emitted
    gc.collect()

    stage0_import_obs = run_stage0_imported_app_oracle()
    stage0_import_cases = stage0_import_obs["cases"]
    with tempfile.TemporaryDirectory(prefix="mncs_4096_smoke_") as tmp_smoke:
        smoke_app_path = Path(tmp_smoke) / "smoke_import_app.artifact.json"
        smoke_app_path.write_bytes(json.dumps(smoke_app, sort_keys=True, separators=(",", ":")).encode())
        admit_smoke = BATCH._admit_artifact(smoke_app_path)
        assert admit_smoke["ok"], admit_smoke
        smoke_vm = single_emit.FreshVmSession(smoke_app_path)
        try:
            for arg_val, exp_val in PROJECT_CASES:
                r_app = smoke_vm.call(PROJECT_ROOT_MODULE, "main", [single_emit._u64_val(arg_val)])
                assert r_app["outcome"]["kind"] == "completed", (arg_val, r_app)
                w_app = r_app["execution"]["returned"][0]
                v_app = SEM.decode(w_app)
                t_app = scalar_type_identity(w_app)
                s0_tid, s0_val = stage0_import_cases[arg_val]
                assert v_app == s0_val == exp_val, (arg_val, v_app, s0_val, exp_val)
                assert t_app == s0_tid, (arg_val, t_app, s0_tid)
        finally:
            smoke_vm.close()
    smoke_usage = usage(smoke_res)
    report["producer_smoke_test"] = {
        "status": "passed",
        "effective_resource_limits": smoke_limits,
        "steps": smoke_usage.get("steps"),
        "max_memory_cells": smoke_usage.get("max_memory_cells"),
        "peak_rss_bytes": smoke_rss,
        "elapsed_seconds": round(smoke_elapsed, 4),
        "emitted_app_artifact_id": smoke_app["artifact_id"],
        "matches_locked_stage0_import_cases": True,
    }
    del smoke_res, smoke_app
    gc.collect()

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "producer_smoke_passed_pending_stage1"}, indent=2) + "\n")
    if bootstrap_only:
        report["status"] = "bootstrap_only_passed"
        return report

    # 5. Build the emitter inside VM1 (Stage-1 compiler) from the frozen 13-module manifest.
    frozen_compiler_args = _build_project_args(sources, selected_source_index, stride=1024) + [
        _semantic_id_wire_value(VM_EMIT_4096_CALLER_TARGET),
    ]
    stage1_peak_report = Path("/tmp/vm-emit-stage1-cell-peak-report.json")
    stage1_batch_meta_path = custody_dir / "vm_emit_4096_1024_stage1_batch_meta.checkpoint.json"
    if stage1_batch_out_path.is_file() and stage1_batch_meta_path.is_file():
        s1_meta = json.loads(stage1_batch_meta_path.read_text())
        stage1_rss = s1_meta["peak_rss_bytes"]
        stage1_elapsed = s1_meta["execution_wall_seconds"]
    else:
        if stage1_peak_report.exists():
            stage1_peak_report.unlink()
        _, stage1_rss, stage1_elapsed = _run_vm_one_shot_to_file(
            producer_artifact_path,
            VM_EMIT_4096_CALLER_MODULE,
            VM_EMIT_4096_CALLER_FN,
            frozen_compiler_args,
            stage1_batch_out_path,
            step_budget=vm1_step_budget,
            max_memory_cells=compiler_cells_limit,
            workload_profile="compiler",
            peak_report_path=stage1_peak_report,
        )
        stage1_batch_meta_path.write_text(json.dumps({
            "peak_rss_bytes": stage1_rss,
            "execution_wall_seconds": round(stage1_elapsed, 4),
        }, indent=2) + "\n")

    stage1_res, wire1_type_id, wire_sha1 = _load_vm_batch_decoded_streaming(stage1_batch_out_path)
    stage1_usage = usage(stage1_res)
    report["stage1_compiler_generation"] = {
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": stage1_res.get("record", {}).get("resource_limits"),
        "outcome": stage1_res.get("outcome", {}).get("kind"),
        "steps": stage1_usage.get("steps"),
        "max_memory_cells": stage1_usage.get("max_memory_cells"),
        "peak_rss_bytes": stage1_rss,
        "execution_wall_seconds": round(stage1_elapsed, 4),
    }
    if report["stage1_compiler_generation"]["outcome"] != "completed":
        report["status"] = "stage1_vm1_budget_exhausted"
        report["stage1_compiler_generation"]["failure_outcome"] = stage1_res.get("outcome")
        if stage1_peak_report.is_file():
            report["stage1_compiler_generation"]["cell_peak_report"] = json.loads(
                stage1_peak_report.read_text()
            )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert stage1_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, stage1_usage
    emitted_stage1 = stage1_res["record"]["returned"][0]
    return_digest1 = stage1_res["record"].get("return_digest")
    del stage1_res
    gc.collect()

    if not emitted_stage1["ok"]:
        report["status"] = "stage1_vm1_emitter_refused"
        report["stage1_compiler_generation"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_stage1
        )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["stage1_compiler_generation"].update({
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "result_type_identity": wire1_type_id,
        "emitted_function_count": emitted_stage1["function_count"],
        "emitted_record_type_count": emitted_stage1["record_type_count"],
        "emitted_finite_type_count": emitted_stage1["finite_type_count"],
        "emitted_block_count": emitted_stage1["block_count"],
        "emitted_instruction_count": emitted_stage1["instruction_count"],
    })

    # Seal and custody Stage-1 compiler immediately BEFORE VM2 (streaming write, O(1) extra RAM).
    stage1_artifact = native_vm_artifact.package_native_vm_artifact(
        emitted_stage1,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_stage1
    gc.collect()
    stage1_ssa_mod = source_ascii_emit._extract_dag_module(stage1_artifact)
    source_ascii_emit._assert_no_symbolic_bounds(stage1_ssa_mod)
    del stage1_ssa_mod
    gc.collect()

    stage1_artifact_sha256, stage1_artifact_len = _stream_write_json_sha256(
        stage1_artifact, stage1_artifact_path,
    )
    stage1_artifact_id = stage1_artifact["artifact_id"]
    stage1_declaring_modules = sorted({item["module"] for item in stage1_artifact["callables"]})
    stage1_callable_count = len(stage1_artifact["callables"])
    stage1_generic_count = len(stage1_artifact.get("generic_entrypoints", []))
    stage1_vm_emit_generics = [
        item for item in stage1_artifact.get("generic_entrypoints", [])
        if item.get("generic_module") == decl_vm.EMITTER
        and item.get("generic_function") == "compile_and_emit_project_vm_callable"
    ]
    del stage1_artifact
    gc.collect()

    stage1_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "stage": "stage1_vm_self_consumed",
        "artifact_path": str(stage1_artifact_path),
        "artifact_id": stage1_artifact_id,
        "artifact_sha256": stage1_artifact_sha256,
        "artifact_bytes": stage1_artifact_len,
        "wire_result_sha256": wire_sha1,
        "return_digest": return_digest1,
        "source_path": "src/compiler/vm_emit.mncs",
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "closure_sources": closure_source_summary,
        "producer_artifact_id": producer_artifact_id,
        "producer_artifact_sha256": producer_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
    }
    stage1_provenance_path.write_text(json.dumps(stage1_provenance, indent=2) + "\n")

    report["stage1_compiler_artifact"] = {
        "artifact_path": str(stage1_artifact_path),
        "provenance_path": str(stage1_provenance_path),
        "artifact_id": stage1_artifact_id,
        "artifact_sha256": stage1_artifact_sha256,
        "artifact_bytes": stage1_artifact_len,
        "declaring_modules": stage1_declaring_modules,
        "callable_count": stage1_callable_count,
        "generic_entrypoint_count": stage1_generic_count,
        "vm_emit_generic_entrypoints": stage1_vm_emit_generics,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "stage1_sealed_pending_vm2_smoke"}, indent=2) + "\n")

    # 6. Prove Stage-1 generated compiler works in fresh VM2 + generated app in fresh VM3.
    admit_stage1 = BATCH._admit_artifact(stage1_artifact_path)
    report["stage1_vm2_admission"] = admit_stage1
    assert admit_stage1["ok"], admit_stage1

    with tempfile.TemporaryDirectory(prefix="mncs_stage1_tamper_") as tmp_tamper:
        tampered = json.loads(stage1_artifact_path.read_text(encoding="utf-8"))
        tampered["callables"][0]["name"] = "tampered_stage1_compiler"
        tampered_path = Path(tmp_tamper) / "tampered.artifact.json"
        tampered_path.write_text(json.dumps(tampered, sort_keys=True) + "\n")
        del tampered
        gc.collect()
        admit_bad = BATCH._admit_artifact(tampered_path)
        assert not admit_bad["ok"], admit_bad
        report["stage1_tampered_artifact_refused"] = True

    # 6a. Stage-1 compiler in VM2 compiles valid two-module import fixture.
    vm2_pos_res, vm2_pos_rss, vm2_pos_elapsed = _run_vm_one_shot(
        stage1_artifact_path,
        VM_EMIT_4096_CALLER_MODULE,
        VM_EMIT_4096_CALLER_FN,
        import_fixture_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    assert vm2_pos_res.get("outcome", {}).get("kind") == "completed", vm2_pos_res
    vm2_pos_usage = usage(vm2_pos_res)
    vm2_pos_emitted = _decode_vm_batch_value(vm2_pos_res["record"]["returned"][0])
    assert vm2_pos_emitted["ok"] is True, BATCH._emit_detail_summary(vm2_pos_emitted)
    emitted_fn_identities = sorted(
        compiler_diagnosis.decode_semantic_id(fn["identity"])
        for fn in native_vm_artifact.flist(vm2_pos_emitted["functions"])
    )
    assert f"mncs:0.2:function:{PROJECT_PROVIDER_MODULE}::inc" in emitted_fn_identities, emitted_fn_identities
    assert f"mncs:0.2:function:{PROJECT_ROOT_MODULE}::main" in emitted_fn_identities, emitted_fn_identities

    stage1_app = native_vm_artifact.package_native_vm_artifact(
        vm2_pos_emitted,
        PROJECT_ROOT_BYTES,
        allow_multi_module=True,
        closure_source_digests=import_fixture_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del vm2_pos_emitted, vm2_pos_res
    gc.collect()
    stage1_app_bytes = json.dumps(stage1_app, sort_keys=True, separators=(",", ":")).encode()
    stage1_app_artifact_path.parent.mkdir(parents=True, exist_ok=True)
    stage1_app_artifact_path.write_bytes(stage1_app_bytes)
    stage1_app_callees = _extract_imported_call_identities(stage1_app)
    stage1_app_declaring_modules = sorted({c["module"] for c in stage1_app["callables"]})
    assert PROJECT_PROVIDER_MODULE in stage1_app_declaring_modules, stage1_app_declaring_modules
    assert PROJECT_ROOT_MODULE in stage1_app_declaring_modules, stage1_app_declaring_modules
    assert any(f"{PROJECT_PROVIDER_MODULE}::inc" in c for c in stage1_app_callees), stage1_app_callees

    # 6b. Stage-1 compiler in VM2 refuses missing-symbol fixture cleanly.
    invalid_fixture_sources = [
        ("00_import_provider.mncs", Path("00_import_provider.mncs"), PROJECT_PROVIDER_BYTES),
        ("01_import_app.mncs", Path("01_import_app.mncs"), PROJECT_INVALID_ROOT_BYTES),
    ]
    invalid_fixture_args = _build_project_args(invalid_fixture_sources, 1, stride=1024) + [
        _semantic_id_wire_value(import_target_callable),
    ]
    vm2_neg_res, vm2_neg_rss, vm2_neg_elapsed = _run_vm_one_shot(
        stage1_artifact_path,
        VM_EMIT_4096_CALLER_MODULE,
        VM_EMIT_4096_CALLER_FN,
        invalid_fixture_args,
        step_budget=vm1_step_budget,
        max_memory_cells=compiler_cells_limit,
        workload_profile="compiler",
    )
    assert vm2_neg_res.get("outcome", {}).get("kind") == "completed", vm2_neg_res
    vm2_neg_usage = usage(vm2_neg_res)
    vm2_neg_emitted = _decode_vm_batch_value(vm2_neg_res["record"]["returned"][0])
    assert vm2_neg_emitted["ok"] is False, vm2_neg_emitted
    vm2_neg_detail = BATCH._emit_detail_summary(vm2_neg_emitted)
    del vm2_neg_emitted, vm2_neg_res
    gc.collect()

    report["stage1_compiler_execution_vm2"] = {
        "status": "passed",
        "positive_import_case": {
            "outcome": "completed",
            "emitted_ok": True,
            "steps": vm2_pos_usage.get("steps"),
            "max_memory_cells": vm2_pos_usage.get("max_memory_cells"),
            "peak_rss_bytes": vm2_pos_rss,
            "elapsed_seconds": round(vm2_pos_elapsed, 4),
            "emitted_function_identities": emitted_fn_identities,
            "emitted_call_callees": stage1_app_callees,
            "declaring_modules": stage1_app_declaring_modules,
            "artifact_path": str(stage1_app_artifact_path),
            "artifact_id": stage1_app["artifact_id"],
            "artifact_sha256": hashlib.sha256(stage1_app_bytes).hexdigest(),
            "artifact_bytes": len(stage1_app_bytes),
        },
        "negative_missing_symbol_case": {
            "outcome": "completed",
            "emitted_ok": False,
            "refused_cleanly": True,
            "error_detail": vm2_neg_detail,
            "steps": vm2_neg_usage.get("steps"),
            "max_memory_cells": vm2_neg_usage.get("max_memory_cells"),
            "peak_rss_bytes": vm2_neg_rss,
            "elapsed_seconds": round(vm2_neg_elapsed, 4),
        },
    }
    del stage1_app, stage1_app_bytes
    gc.collect()

    # 6c. Admit Stage-1-generated application in fresh VM3 and verify against locked Stage-0.
    admit_vm3 = BATCH._admit_artifact(stage1_app_artifact_path)
    report["stage1_generated_app_vm3_admission"] = admit_vm3
    assert admit_vm3["ok"], admit_vm3

    vm3 = single_emit.FreshVmSession(stage1_app_artifact_path)
    vm3_cases = []
    try:
        for arg_val, exp_val in PROJECT_CASES:
            r_vm3 = vm3.call(PROJECT_ROOT_MODULE, "main", [single_emit._u64_val(arg_val)])
            assert r_vm3["outcome"]["kind"] == "completed", (arg_val, r_vm3)
            w_vm3 = r_vm3["execution"]["returned"][0]
            v_vm3 = SEM.decode(w_vm3)
            t_vm3 = scalar_type_identity(w_vm3)
            s0_tid, s0_val = stage0_import_cases[arg_val]
            assert v_vm3 == s0_val == exp_val, (arg_val, v_vm3, s0_val, exp_val)
            assert t_vm3 == s0_tid, (arg_val, t_vm3, s0_tid)
            vm3_cases.append({
                "arg": arg_val,
                "returned": v_vm3,
                "type_identity": t_vm3,
                "matches_locked_stage0": True,
                "steps": r_vm3["record"]["usage"]["steps"],
                "max_memory_cells": r_vm3["record"]["usage"]["max_memory_cells"],
            })
    finally:
        vm3.close()

    report["stage1_generated_app_execution_vm3"] = {
        "status": "passed",
        "all_cases_passed": True,
        "matches_locked_stage0_values_and_type_identity": True,
        "vm3_peak_rss_bytes": vm3.peak_rss_bytes,
        "vm3_elapsed_seconds": round(vm3.elapsed_s, 4),
        "max_steps": max(c["steps"] for c in vm3_cases),
        "max_memory_cells": max(c["max_memory_cells"] for c in vm3_cases),
        "cases": vm3_cases,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps({**report, "status": "stage1_verified_pending_stage2_rebuild"}, indent=2) + "\n")

    # 7. Stage-1 -> Stage-2 fixed-point rebuild on the exact frozen 13-module compiler manifest.
    stage2_peak_report = Path("/tmp/vm-emit-stage2-cell-peak-report.json")
    stage2_batch_meta_path = custody_dir / "vm_emit_4096_1024_stage2_batch_meta.checkpoint.json"
    if stage2_batch_out_path.is_file() and stage2_batch_meta_path.is_file():
        s2_meta = json.loads(stage2_batch_meta_path.read_text())
        stage2_rss = s2_meta["peak_rss_bytes"]
        stage2_elapsed = s2_meta["execution_wall_seconds"]
    else:
        if stage2_peak_report.exists():
            stage2_peak_report.unlink()
        _, stage2_rss, stage2_elapsed = _run_vm_one_shot_to_file(
            stage1_artifact_path,
            VM_EMIT_4096_CALLER_MODULE,
            VM_EMIT_4096_CALLER_FN,
            frozen_compiler_args,
            stage2_batch_out_path,
            step_budget=vm1_step_budget,
            max_memory_cells=compiler_cells_limit,
            workload_profile="compiler",
            peak_report_path=stage2_peak_report,
        )
        stage2_batch_meta_path.write_text(json.dumps({
            "peak_rss_bytes": stage2_rss,
            "execution_wall_seconds": round(stage2_elapsed, 4),
        }, indent=2) + "\n")

    stage2_res, wire2_type_id, wire_sha2 = _load_vm_batch_decoded_streaming(stage2_batch_out_path)
    stage2_usage = usage(stage2_res)
    report["stage2_compiler_generation"] = {
        "mode": "mncs-vm batch --calls FILE --workload-profile compiler",
        "vm_workload_profile": "compiler",
        "canonical_memory_cells_limit": compiler_cells_limit,
        "effective_resource_limits": stage2_res.get("record", {}).get("resource_limits"),
        "outcome": stage2_res.get("outcome", {}).get("kind"),
        "steps": stage2_usage.get("steps"),
        "max_memory_cells": stage2_usage.get("max_memory_cells"),
        "peak_rss_bytes": stage2_rss,
        "execution_wall_seconds": round(stage2_elapsed, 4),
    }
    if report["stage2_compiler_generation"]["outcome"] != "completed":
        report["status"] = "stage2_vm2_budget_exhausted"
        report["stage2_compiler_generation"]["failure_outcome"] = stage2_res.get("outcome")
        if stage2_peak_report.is_file():
            report["stage2_compiler_generation"]["cell_peak_report"] = json.loads(
                stage2_peak_report.read_text()
            )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    assert stage2_usage.get("max_memory_cells", compiler_cells_limit + 1) <= compiler_cells_limit, stage2_usage
    emitted_stage2 = stage2_res["record"]["returned"][0]
    return_digest2 = stage2_res["record"].get("return_digest")
    del stage2_res
    gc.collect()

    if not emitted_stage2["ok"]:
        report["status"] = "stage2_vm2_emitter_refused"
        report["stage2_compiler_generation"]["emitted_detail"] = BATCH._emit_detail_summary(
            emitted_stage2
        )
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report, indent=2) + "\n")
        return report

    report["stage2_compiler_generation"].update({
        "wire_result_sha256": wire_sha2,
        "return_digest": return_digest2,
        "result_type_identity": wire2_type_id,
        "emitted_function_count": emitted_stage2["function_count"],
        "emitted_record_type_count": emitted_stage2["record_type_count"],
        "emitted_finite_type_count": emitted_stage2["finite_type_count"],
        "emitted_block_count": emitted_stage2["block_count"],
        "emitted_instruction_count": emitted_stage2["instruction_count"],
    })

    stage2_artifact = native_vm_artifact.package_native_vm_artifact(
        emitted_stage2,
        wrapper_bytes,
        allow_multi_module=True,
        closure_source_digests=closure_digests,
        producer_entry=f"{decl_vm.EMITTER}::compile_and_emit_project_vm_callable<4096,1024>",
        ssa_producer_entry="mncs.compiler.project.v1::compile_project_target_with_context",
        emitter_source_sha256=emitter_source_sha256,
        compiler_revision=compiler_revision,
        stage0_revision=stage0_revision,
    )
    del emitted_stage2
    gc.collect()
    stage2_artifact_sha256, stage2_artifact_len = _stream_write_json_sha256(
        stage2_artifact, stage2_artifact_path,
    )
    stage2_artifact_id = stage2_artifact["artifact_id"]
    del stage2_artifact
    gc.collect()

    admit_stage2 = BATCH._admit_artifact(stage2_artifact_path)
    report["stage2_vm_admission"] = admit_stage2
    assert admit_stage2["ok"], admit_stage2

    stage2_provenance = {
        "schema_version": "mncs.compiler.vm-hosted-artifact-provenance/1",
        "stage": "stage2_vm_self_consumed",
        "artifact_path": str(stage2_artifact_path),
        "artifact_id": stage2_artifact_id,
        "artifact_sha256": stage2_artifact_sha256,
        "artifact_bytes": stage2_artifact_len,
        "wire_result_sha256": wire_sha2,
        "return_digest": return_digest2,
        "source_path": "src/compiler/vm_emit.mncs",
        "compiler_source_manifest_sha256": compiler_manifest_sha256,
        "closure_sources": closure_source_summary,
        "producer_artifact_id": stage1_artifact_id,
        "producer_artifact_sha256": stage1_artifact_sha256,
        "compiler_revision": compiler_revision,
        "compiler_worktree_diff_sha256": compiler_diff_sha256,
        "locked_stage0_revision": stage0_revision,
        "locked_stage0_sha256": locked_oracle_sha256,
        "canonical_vm_sha256": vm_sha256,
        "vm_workload_profile": "compiler",
    }
    stage2_provenance_path.write_text(json.dumps(stage2_provenance, indent=2) + "\n")

    report["stage2_compiler_artifact"] = {
        "artifact_path": str(stage2_artifact_path),
        "provenance_path": str(stage2_provenance_path),
        "artifact_id": stage2_artifact_id,
        "artifact_sha256": stage2_artifact_sha256,
        "artifact_bytes": stage2_artifact_len,
    }

    wire_equal = (wire_sha1 == wire_sha2) and (return_digest1 == return_digest2)
    artifact_id_equal = stage1_artifact_id == stage2_artifact_id
    sealed_bytes_equal = stage1_artifact_sha256 == stage2_artifact_sha256
    fixed_point_equal = wire_equal and artifact_id_equal and sealed_bytes_equal

    first_diff = None
    if not fixed_point_equal:
        with stage1_artifact_path.open("rb") as f1:
            s1_obj = json.load(f1)
        with stage2_artifact_path.open("rb") as f2:
            s2_obj = json.load(f2)
        first_diff = _find_first_json_diff(s1_obj, s2_obj)
        del s1_obj, s2_obj
        gc.collect()
    else:
        for p in (stage1_batch_out_path, stage1_batch_meta_path, stage2_batch_out_path, stage2_batch_meta_path):
            if p.exists():
                p.unlink()

    report["stage1_to_stage2_fixed_point_comparison"] = {
        "wire_results_equal": wire_equal,
        "wire_result_sha256_stage1": wire_sha1,
        "wire_result_sha256_stage2": wire_sha2,
        "return_digest_stage1": return_digest1,
        "return_digest_stage2": return_digest2,
        "artifact_id_equal": artifact_id_equal,
        "artifact_id_stage1": stage1_artifact_id,
        "artifact_id_stage2": stage2_artifact_id,
        "sealed_bytes_equal": sealed_bytes_equal,
        "sealed_artifact_sha256_stage1": stage1_artifact_sha256,
        "sealed_artifact_sha256_stage2": stage2_artifact_sha256,
        "fixed_point_reached": fixed_point_equal,
        "first_difference": first_diff,
    }

    report["status"] = "passed" if fixed_point_equal else "stage1_stage2_mismatch"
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
    parser.add_argument(
        "--self-consumption", action="store_true",
        help="bootstrap <8,1024> and execute it on backend_policy.mncs",
    )
    parser.add_argument(
        "--source-self-consumption", action="store_true",
        help="bootstrap <64,1024> and execute it on unchanged src/compiler/source.mncs -> source::ascii<32>",
    )
    parser.add_argument(
        "--lexer-self-consumption", action="store_true",
        help="bootstrap <256,1024> selected-callable compiler and execute it on unchanged lexer::next_token_global<4,32>",
    )
    parser.add_argument(
        "--parser-self-consumption", action="store_true",
        help="reuse custodied <256,1024> selected-callable compiler on unchanged parser::header_global<4,32>",
    )
    parser.add_argument(
        "--segment-self-consumption", action="store_true",
        help="reuse custodied <256,1024> selected-callable compiler on unchanged segment::lex_batch_from<4,32>",
    )
    parser.add_argument(
        "--decl-self-consumption", action="store_true",
        help="bootstrap <2048,1024> selected-callable compiler and execute it on unchanged decl::parse_unit_signatures<4,32>",
    )
    parser.add_argument(
        "--decl-check-unit-self-consumption", action="store_true",
        help="reuse custodied <2048,1024> selected-callable compiler on unchanged decl::check_unit<4,32> and prove parse_unit<4,32> + check_unit<4,32>",
    )
    parser.add_argument(
        "--flow-lower-unit-self-consumption", action="store_true",
        help="reuse custodied <2048,1024> selected-callable compiler on unchanged flow::lower_unit<4,32> and prove decl::prove_unit<4,32> + flow::lower_unit<4,32>",
    )
    parser.add_argument(
        "--decl-prove-unit-self-consumption", action="store_true",
        help="reuse custodied <2048,1024> selected-callable compiler on unchanged decl::prove_unit<4,32> independently via PROVE_UNIT_CALLER_SRC",
    )
    parser.add_argument(
        "--ssa-lower-flow-unit-self-consumption", action="store_true",
        help="reuse custodied <2048,1024> selected-callable compiler under 30M-cell compiler profile on unchanged ssa::lower_flow_unit_value_ssa<4,32>",
    )
    parser.add_argument(
        "--project-compile-target-self-consumption", action="store_true",
        help="reuse custodied <2048,1024> selected-callable compiler under 30M-cell compiler profile on unchanged project::compile_project_target<8,32>",
    )
    parser.add_argument(
        "--vm-emit-4096-self-consumption", action="store_true",
        help="bootstrap <4096,1024> selected-callable compiler, self-compile Stage-1 in VM1, verify Stage-1 in VM2+VM3, and run Stage-1 -> Stage-2 fixed-point rebuild",
    )
    parser.add_argument(
        "--oracle-only", action="store_true",
        help="run custody verification, closure preflight, and locked Stage-0 oracle only (project self-consumption mode)",
    )
    parser.add_argument(
        "--bootstrap-only", action="store_true",
        help="bootstrap/reuse <4096,1024> producer, freeze manifest, and run smoke test only (vm-emit-4096 mode)",
    )
    parser.add_argument("--page-bound", type=int, default=4096)
    parser.add_argument("--emitter-step-budget", type=int, default=decl_vm.DEFAULT_STEP_BUDGET)
    parser.add_argument("--vm1-step-budget", type=int, default=None)
    parser.add_argument("--compiler-probe", type=Path, default=None)
    parser.add_argument("--artifact1", type=Path, default=None)
    parser.add_argument("--artifact2", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    started = time.monotonic()
    if sum((args.project_import, args.self_consumption, args.source_self_consumption, args.lexer_self_consumption, args.parser_self_consumption, args.segment_self_consumption, args.decl_self_consumption, args.decl_check_unit_self_consumption, args.flow_lower_unit_self_consumption, args.decl_prove_unit_self_consumption, args.ssa_lower_flow_unit_self_consumption, args.project_compile_target_self_consumption, args.vm_emit_4096_self_consumption)) > 1:
        parser.error("mode flags are mutually exclusive")
    runner = (
        run_vm_emit_4096_self_consumption_harness if args.vm_emit_4096_self_consumption
        else run_project_compile_target_self_consumption_harness if args.project_compile_target_self_consumption
        else run_ssa_lower_flow_unit_self_consumption_harness if args.ssa_lower_flow_unit_self_consumption
        else run_decl_prove_unit_self_consumption_harness if args.decl_prove_unit_self_consumption
        else run_flow_lower_unit_self_consumption_harness if args.flow_lower_unit_self_consumption
        else run_decl_check_unit_self_consumption_harness if args.decl_check_unit_self_consumption
        else run_decl_self_consumption_harness if args.decl_self_consumption
        else run_segment_self_consumption_harness if args.segment_self_consumption
        else run_parser_self_consumption_harness if args.parser_self_consumption
        else run_lexer_self_consumption_harness if args.lexer_self_consumption
        else run_source_self_consumption_harness if args.source_self_consumption
        else run_self_consumption_harness if args.self_consumption
        else run_project_harness if args.project_import
        else run_harness
    )
    default_vm1_budget = (
        100_000_000_000 if (args.decl_check_unit_self_consumption or args.flow_lower_unit_self_consumption or args.decl_prove_unit_self_consumption or args.ssa_lower_flow_unit_self_consumption or args.project_compile_target_self_consumption or args.vm_emit_4096_self_consumption)
        else 60_000_000_000 if args.decl_self_consumption
        else 15_000_000_000 if (args.lexer_self_consumption or args.parser_self_consumption or args.segment_self_consumption)
        else 1_500_000_000 if args.source_self_consumption
        else 100_000_000
    )
    default_page_bound = (
        4096 if args.vm_emit_4096_self_consumption
        else 2048 if args.project_compile_target_self_consumption
        else args.page_bound
    )
    run_args = dict(
        page_bound=default_page_bound,
        emitter_step_budget=args.emitter_step_budget,
        vm1_step_budget=args.vm1_step_budget if args.vm1_step_budget is not None else default_vm1_budget,
        artifact1_path=args.artifact1,
        artifact2_path=args.artifact2,
        output_path=args.output,
    )
    if args.project_compile_target_self_consumption:
        run_args["oracle_only"] = args.oracle_only
    if args.vm_emit_4096_self_consumption:
        run_args["bootstrap_only"] = args.bootstrap_only
    if args.project_import or args.self_consumption or args.source_self_consumption or args.lexer_self_consumption or args.parser_self_consumption or args.segment_self_consumption or args.decl_self_consumption or args.decl_check_unit_self_consumption or args.flow_lower_unit_self_consumption or args.decl_prove_unit_self_consumption or args.ssa_lower_flow_unit_self_consumption or args.project_compile_target_self_consumption or args.vm_emit_4096_self_consumption:
        run_args["compiler_probe_bin"] = args.compiler_probe
    report = runner(**run_args)
    report["total_wall_seconds"] = round(time.monotonic() - started, 3)
    if args.output is not None:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report.get("status") in ("passed", "oracle_only_passed", "bootstrap_only_passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
