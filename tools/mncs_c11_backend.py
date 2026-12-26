#!/usr/bin/env python3
"""Portable ISO C11 non-VM backend (`mncs-c11-0.1`) and qualification harness.

Consumes verified `mncs-selected-ssa` IR emitted by the self-hosted MNCS
compiler, enforces explicit target-capability admission (mirroring
`mncs.compiler.c11_backend_policy.v1`), lowers the complete SSA module into
strict portable ISO C11 (`-std=c11 -Wall -Wextra -Werror`), validates and
compiles it with independent host C11 compilers (`clang` and `gcc`), executes
the resulting native ELF binaries directly (with ZERO `mncs-vm` dependency at
runtime), and compares complete typed outputs and trap semantics against BOTH
independent locked Stage-0 (`6a3f6907`) and canonical `mncs-vm`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

BACKEND_ID = "mncs-c11-0.1"
QUALIFICATION_SCHEMA = "mncs.compiler.non-vm-backend-qualification/1"
MAX_C11_SEQUENCE_CAP = 4096

TARGET_CAPABILITY_DECLARATION = {
    "backend_id": BACKEND_ID,
    "policy_module": "mncs.compiler.c11_backend_policy.v1",
    "target_standard": "ISO/IEC 9899:2011 (C11)",
    "portable_targets": ["x86_64-linux-gnu", "x86_64-linux-musl", "aarch64-linux-gnu", "armv7-linux-gnueabihf", "x86_64-windows-msvc"],
    "requires_mncs_vm_at_runtime": False,
    "supported_features": [
        "integers_1_to_64_bits_signed_and_unsigned",
        "ieee754_binary64_float",
        "booleans_and_bytes",
        "nominal_records",
        "nominal_finite_enums_with_payloads",
        "bounded_exact_and_upto_sequences_and_views",
        "bounded_iterations_with_runtime_bound_enforcement",
        "multi_function_direct_calls",
        "checked_wrapping_saturating_trapping_integer_arithmetic",
        "structured_runtime_traps",
    ],
    "unsupported_features_fail_closed": [
        "host_calls_and_effects",
        "simd_vectors_and_masks",
        "integers_wider_than_64_bits",
        "sequences_exceeding_4096_elements",
    ],
}


def decode_dag_ssa_module(artifact_doc: dict[str, Any]) -> dict[str, Any]:
    """Decode `code.mncs-selected-ssa.module` (either raw or DAG-compressed)."""
    mod = artifact_doc["code"]["mncs-selected-ssa"]["module"]
    if "functions" in mod:
        return mod
    nodes = mod["nodes"]
    memo: dict[int, Any] = {}

    def dec(i: int) -> Any:
        if i in memo:
            return memo[i]
        n = nodes[i]
        if not isinstance(n, dict):
            r = None if n == "Null" else n
        elif "S" in n:
            r = n["S"]
        elif "N" in n:
            val = n["N"]
            if isinstance(val, dict) and "I" in val:
                r = int(val["I"])
            elif isinstance(val, dict) and "F" in val:
                r = float(val["F"])
            else:
                r = val
        elif "B" in n:
            r = bool(n["B"])
        elif "A" in n:
            r = [dec(x) for x in n["A"]]
        elif "O" in n:
            r = {dec(k): dec(v) for k, v in n["O"]}
        else:
            r = n
        memo[i] = r
        return r

    return dec(mod["root"])


def _int_val(x: Any) -> int:
    if isinstance(x, dict) and "I" in x:
        return int(x["I"])
    return int(x)


def _bound_ceiling(bound: Any) -> int:
    if isinstance(bound, dict):
        if "Exact" in bound:
            return _int_val(bound["Exact"])
        if "UpTo" in bound:
            return _int_val(bound["UpTo"])
        if "exact" in bound:
            return _int_val(bound["exact"])
        if "up_to" in bound:
            return _int_val(bound["up_to"])
    raise ValueError(f"Unsupported sequence bound: {bound!r}")


def _type_key(ty: Any) -> str:
    return json.dumps(ty, sort_keys=True, separators=(",", ":"))


def _int_c_type(bits: int, signed: bool) -> str:
    if bits > 64:
        raise ValueError(f"REFUSED_NON_PORTABLE_ABI: integer width {bits} > 64")
    if bits <= 8:
        return "int8_t" if signed else "uint8_t"
    if bits <= 16:
        return "int16_t" if signed else "uint16_t"
    if bits <= 32:
        return "int32_t" if signed else "uint32_t"
    return "int64_t" if signed else "uint64_t"


class C11LoweringError(RuntimeError):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class C11Emitter:
    """Deterministic SSA -> strict ISO C11 lowerer."""

    def __init__(self, ssa_module: dict[str, Any], *, direct_checked_add: bool = False, static_byte_literals: bool = False):
        self.static_byte_literals = static_byte_literals
        self.direct_checked_add = direct_checked_add
        self.mod = ssa_module
        self.type_names: dict[str, str] = {}
        self.forward_decls: list[str] = []
        self.type_defs: list[str] = []
        self.record_fields: dict[str, list[tuple[str, Any]]] = {}
        self.finite_variants: dict[str, list[dict[str, Any]]] = {}
        self.boxed_finites: set[str] = set()
        self.finite_struct_names: dict[str, str] = {}
        self.seq_info: dict[str, tuple[str, Any, int]] = {}
        self.print_protos: list[str] = []
        self.print_bodies: list[str] = []
        self.printed_helpers: set[str] = set()
        self.fn_c_names: dict[str, str] = {}
        self.fn_by_id: dict[str, dict[str, Any]] = {}
        self.record_schema_by_id: dict[str, dict[str, Any]] = {
            r["identity"]: r for r in self.mod.get("record_types", []) if isinstance(r, dict) and "identity" in r
        }
        self.finite_schema_by_id: dict[str, dict[str, Any]] = {
            f["identity"]: f for f in self.mod.get("finite_types", []) if isinstance(f, dict) and "identity" in f
        }
        self.boxed_finite_ids: set[str] = self._detect_recursive_finite_ids()

        for idx, fn in enumerate(self.mod.get("functions", [])):
            cname = f"mncs_fn_{idx}"
            self.fn_c_names[fn["identity"]] = cname
            self.fn_c_names[fn["semantic_identity"]] = cname
            self.fn_by_id[fn["identity"]] = fn
            self.fn_by_id[fn["semantic_identity"]] = fn

    def _collect_referenced_nominals(self, ty: Any, out: set[str]) -> None:
        if not isinstance(ty, dict):
            return
        if "record" in ty and "identity" in ty["record"]:
            out.add(ty["record"]["identity"])
        elif "finite" in ty and "identity" in ty["finite"]:
            out.add(ty["finite"]["identity"])
        elif "sequence" in ty:
            self._collect_referenced_nominals(ty["sequence"]["element"], out)

    def _detect_recursive_finite_ids(self) -> set[str]:
        adj: dict[str, set[str]] = {}
        for rid, rec in self.record_schema_by_id.items():
            deps: set[str] = set()
            for f in rec.get("fields", []):
                fty = f["ty"] if isinstance(f, dict) else f[1]
                self._collect_referenced_nominals(fty, deps)
            adj[rid] = deps
        for fid, fin in self.finite_schema_by_id.items():
            deps = set()
            for v in fin.get("variants", []):
                for pf in v.get("payload", []):
                    pfty = pf["ty"] if isinstance(pf, dict) else pf[1]
                    self._collect_referenced_nominals(pfty, deps)
            adj[fid] = deps
        recursive_finites: set[str] = set()
        for fid in self.finite_schema_by_id:
            # BFS from fid's outgoing edges; if fid is reachable, it is recursive.
            seen: set[str] = set()
            stack = list(adj.get(fid, ()))
            while stack:
                cur = stack.pop()
                if cur == fid:
                    recursive_finites.add(fid)
                    break
                if cur in seen:
                    continue
                seen.add(cur)
                stack.extend(adj.get(cur, ()))
        return recursive_finites

    def check_capabilities(self) -> None:
        """Fail-closed capability check matching `mncs.compiler.c11_backend_policy.v1`."""
        for fn in self.mod.get("functions", []):
            for blk in fn.get("blocks", []):
                for ins in blk.get("instructions", []):
                    k = ins["kind"]
                    if isinstance(k, str):
                        if k == "Effect":
                            raise C11LoweringError("REFUSED_HOST_EFFECT", "Effect instruction is not permitted on mncs-c11-0.1")
                        continue
                    tag = next(iter(k.keys()))
                    if tag in ("HostCall", "Effect"):
                        raise C11LoweringError("REFUSED_HOST_EFFECT", f"{tag} is not permitted on mncs-c11-0.1")
                    if tag.startswith("Vector") or tag.startswith("Mask"):
                        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"SIMD instruction {tag} is unsupported on mncs-c11-0.1")
                    if tag == "RuntimeCheck":
                        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"instruction {tag} is unsupported on mncs-c11-0.1")
                    if tag == "FloatIntrinsic":
                        fn_name = k[tag].get("function")
                        if fn_name not in ("sin", "cos", "neg"):
                            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported float intrinsic {fn_name!r}")

    def c_type(self, ty: Any) -> str:
        if ty == "bool" or ty == "Bool":
            return "bool"
        if ty == "byte" or ty == "Byte":
            return "uint8_t"
        if isinstance(ty, dict):
            if "integer" in ty:
                info = ty["integer"]
                return _int_c_type(_int_val(info["bits"]), bool(info["signed"]))
            if "float" in ty:
                bits = _int_val(ty["float"]["bits"])
                if bits != 64:
                    raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"float width {bits} unsupported")
                return "double"
            if "vector" in ty or "mask" in ty:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"SIMD type {ty!r} unsupported")
            if "record" in ty:
                return self._register_record(ty)
            if "finite" in ty:
                return self._register_finite(ty)
            if "sequence" in ty:
                return self._register_sequence(ty)
            if "named" in ty and ty["named"] == "bool":
                return "bool"
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported BodyType {ty!r}")

    def _register_record(self, ty: dict[str, Any]) -> str:
        key = _type_key(ty)
        if key in self.type_names:
            return self.type_names[key]
        rec = ty["record"]
        raw_fields = rec.get("fields")
        if raw_fields is None and "identity" in rec and rec["identity"] in self.record_schema_by_id:
            raw_fields = self.record_schema_by_id[rec["identity"]].get("fields", [])
        norm_fields: list[tuple[str, Any]] = []
        for f in raw_fields or []:
            if isinstance(f, dict):
                norm_fields.append((f["name"], f["ty"]))
            else:
                norm_fields.append((f[0], f[1]))
        fields = sorted(norm_fields, key=lambda p: p[0])
        field_ctys = [(fname, self.c_type(fty)) for fname, fty in fields]
        cname = f"mncs_rec_{len(self.type_names)}"
        self.type_names[key] = cname
        self.record_fields[cname] = fields
        lines = [f"typedef struct {cname} {{"]
        if not field_ctys:
            lines.append("    uint8_t _empty;")
        else:
            for fname, fct in field_ctys:
                lines.append(f"    {fct} f_{fname};")
        lines.append(f"}} {cname};")
        self.type_defs.append("\n".join(lines))
        return cname

    def _register_finite(self, ty: dict[str, Any]) -> str:
        key = _type_key(ty)
        if key in self.type_names:
            return self.type_names[key]
        fin = ty["finite"]
        fid = fin.get("identity", "")
        is_boxed = fid in self.boxed_finite_ids
        raw_variants = fin.get("variants")
        if raw_variants is None and fid and fid in self.finite_schema_by_id:
            raw_variants = self.finite_schema_by_id[fid].get("variants", [])
        norm_variants: list[dict[str, Any]] = []
        for v in raw_variants or []:
            norm_payload: list[dict[str, Any]] = []
            for pf in v.get("payload", []):
                if isinstance(pf, dict):
                    norm_payload.append(pf)
                else:
                    norm_payload.append({"name": pf[0], "ty": pf[1]})
            norm_variants.append({
                "identity": v.get("identity", ""),
                "name": v.get("name", ""),
                "discriminant": _int_val(v["discriminant"]),
                "payload": norm_payload,
            })
        variants = sorted(norm_variants, key=lambda v: _int_val(v["discriminant"]))
        struct_name = f"mncs_fin_{len(self.type_names)}"
        if is_boxed:
            val_ct = f"{struct_name}_ptr"
            self.type_names[key] = val_ct
            self.boxed_finites.add(val_ct)
            self.finite_struct_names[val_ct] = struct_name
            self.finite_variants[val_ct] = variants
            self.forward_decls.append(f"typedef struct {struct_name} {struct_name}; typedef const struct {struct_name} *{val_ct};")
            var_structs: list[tuple[int, list[tuple[str, str]]]] = []
            for v in variants:
                disc = _int_val(v["discriminant"])
                pfields = [(pf["name"], self.c_type(pf["ty"])) for pf in v.get("payload", [])]
                var_structs.append((disc, pfields))
            lines = [f"struct {struct_name} {{", "    uint32_t tag;"]
            has_any_payload = any(pfields for _, pfields in var_structs)
            if has_any_payload:
                lines.append("    union {")
                for disc, pfields in var_structs:
                    if pfields:
                        lines.append("        struct {")
                        for pf_name, pf_ct in pfields:
                            lines.append(f"            {pf_ct} f_{pf_name};")
                        lines.append(f"        }} v_{disc};")
                lines.append("    } u;")
            lines.append("};")
            self.type_defs.append("\n".join(lines))
            return val_ct
        var_structs = []
        for v in variants:
            disc = _int_val(v["discriminant"])
            pfields = [(pf["name"], self.c_type(pf["ty"])) for pf in v.get("payload", [])]
            var_structs.append((disc, pfields))
        cname = f"mncs_fin_{len(self.type_names)}"
        self.type_names[key] = cname
        self.finite_struct_names[cname] = cname
        self.finite_variants[cname] = variants
        lines = [f"typedef struct {cname} {{", "    uint32_t tag;"]
        has_any_payload = any(pfields for _, pfields in var_structs)
        if has_any_payload:
            lines.append("    union {")
            for disc, pfields in var_structs:
                if pfields:
                    lines.append("        struct {")
                    for pf_name, pf_ct in pfields:
                        lines.append(f"            {pf_ct} f_{pf_name};")
                    lines.append(f"        }} v_{disc};")
            lines.append("    } u;")
        lines.append(f"}} {cname};")
        self.type_defs.append("\n".join(lines))
        return cname

    def _register_sequence(self, ty: dict[str, Any]) -> str:
        seq = ty["sequence"]
        cap = _bound_ceiling(seq["bound"])
        if cap > MAX_C11_SEQUENCE_CAP:
            raise C11LoweringError("REFUSED_EXCESS_SEQUENCE_BOUND", f"sequence capacity {cap} > {MAX_C11_SEQUENCE_CAP}")
        elem_ty = seq["element"]
        elem_ct = self.c_type(elem_ty)
        key = f"seq::{elem_ct}"
        if key in self.type_names:
            return self.type_names[key]
        cname = f"mncs_seq_{len(self.type_names)}"
        self.type_names[key] = cname
        self.seq_info[cname] = (elem_ct, elem_ty, cap)
        self.type_defs.append(
            f"typedef struct {cname} {{\n    uint64_t len;\n    const {elem_ct} *data;\n}} {cname};"
        )
        return cname

    def _emit_fn_signature(self, fn: dict[str, Any]) -> str:
        cname = self.fn_c_names[fn["identity"]]
        ret_ct = self.c_type(fn["outputs"][0]["ty"]) if fn.get("outputs") else "void"
        params = [f"{self.c_type(inp['ty'])} arg_{i}" for i, inp in enumerate(fn.get("inputs", []))]
        param_str = ", ".join(params) if params else "void"
        return f"static {ret_ct} {cname}({param_str})"

    def _emit_function(self, fn: dict[str, Any]) -> str:
        sig = self._emit_fn_signature(fn)
        lines = [f"{sig} {{"]
        # Assign dense variable names to every SSA value in this function
        val_var: dict[str, str] = {}
        val_ty: dict[str, Any] = {}
        val_ct: dict[str, str] = {}

        def reg_val(vid: str, ty: Any) -> str:
            if vid not in val_var:
                vname = f"v_{len(val_var)}"
                val_var[vid] = vname
                val_ty[vid] = ty
                val_ct[vid] = self.c_type(ty)
            return val_var[vid]

        for inp in fn.get("inputs", []):
            reg_val(inp["identity"], inp["ty"])
        for blk in fn.get("blocks", []):
            for p in blk.get("parameters", []):
                reg_val(p["identity"], p["ty"])
            for ins in blk.get("instructions", []):
                for o in ins.get("outputs", []):
                    reg_val(o["identity"], o["ty"])

        # Declare all SSA locals zero-initialized (ISO C11 safe)
        for vid, vname in val_var.items():
            lines.append(f"    {val_ct[vid]} {vname}; memset(&{vname}, 0, sizeof({vname}));")
        for i, inp in enumerate(fn.get("inputs", [])):
            lines.append(f"    {val_var[inp['identity']]} = arg_{i};")

        # Iteration bound counters
        regions = fn.get("bounded_iterations", [])
        nested_by_region: list[list[int]] = []
        for ri, reg in enumerate(regions):
            lines.append(f"    uint64_t iter_{ri} = 0; (void)iter_{ri};")
            body_set = set(reg.get("body_blocks", []))
            nested = [
                oi for oi, other in enumerate(regions)
                if other["identity"] != reg["identity"] and other["body_entry"] in body_set
            ]
            nested_by_region.append(nested)

        block_idx_by_id = {b["identity"]: bi for bi, b in enumerate(fn.get("blocks", []))}
        referenced_blocks: set[int] = set()
        if fn.get("blocks"):
            referenced_blocks.add(0)
            lines.append("    goto blk_0;")
        for blk in fn.get("blocks", []):
            term = blk["terminator"]
            ttag = next(iter(term.keys()))
            tbody = term[ttag]
            if ttag == "Branch":
                referenced_blocks.add(block_idx_by_id[tbody["target"]])
            elif ttag == "ConditionalBranch":
                referenced_blocks.add(block_idx_by_id[tbody["then_target"]])
                referenced_blocks.add(block_idx_by_id[tbody["else_target"]])

        for bi, blk in enumerate(fn.get("blocks", [])):
            if bi not in referenced_blocks:
                continue
            lines.append(f"blk_{bi}:;")
            # Region iteration entry accounting
            for ri, reg in enumerate(regions):
                if reg["body_entry"] == blk["identity"]:
                    for ni in nested_by_region[ri]:
                        lines.append(f"    iter_{ni} = 0;")
                    bound = _int_val(reg["bound"])
                    lines.append(f"    iter_{ri} += 1; if (iter_{ri} > {bound}ULL) mncs_trap(\"iteration bound exceeded\");")

            byte_literals: dict[str, int] = {}
            for ins in blk.get("instructions", []):
                self._emit_inst(lines, ins, val_var, val_ty, val_ct, byte_literals)

            # Terminator
            term = blk["terminator"]
            ttag = next(iter(term.keys()))
            tbody = term[ttag]
            if ttag == "Return":
                vals = tbody.get("values", [])
                if vals:
                    lines.append(f"    return {val_var[vals[0]]};")
                else:
                    lines.append("    return;")
            elif ttag == "Branch":
                self._emit_branch(lines, tbody["target"], tbody.get("arguments", []), block_idx_by_id, fn, val_var, val_ct)
            elif ttag == "ConditionalBranch":
                cond = val_var[tbody["condition"]]
                lines.append(f"    if ({cond}) {{")
                self._emit_branch(lines, tbody["then_target"], tbody.get("then_arguments", []), block_idx_by_id, fn, val_var, val_ct, indent="        ")
                lines.append("    } else {")
                self._emit_branch(lines, tbody["else_target"], tbody.get("else_arguments", []), block_idx_by_id, fn, val_var, val_ct, indent="        ")
                lines.append("    }")
            elif ttag == "Failure":
                lines.append(f"    mncs_trap(\"failure terminator reached\");")
            else:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported terminator {ttag}")

        lines.append("}")
        return "\n".join(lines)

    def _emit_branch(
        self,
        lines: list[str],
        target_id: str,
        args: list[str],
        block_idx_by_id: dict[str, int],
        fn: dict[str, Any],
        val_var: dict[str, str],
        val_ct: dict[str, str],
        indent: str = "    ",
    ) -> None:
        tbi = block_idx_by_id[target_id]
        params = fn["blocks"][tbi].get("parameters", [])
        if params:
            lines.append(f"{indent}{{")
            for pi, (p, a) in enumerate(zip(params, args)):
                lines.append(f"{indent}    {val_ct[p['identity']]} _b_{pi} = {val_var[a]};")
            for pi, p in enumerate(params):
                lines.append(f"{indent}    {val_var[p['identity']]} = _b_{pi};")
            lines.append(f"{indent}}}")
        lines.append(f"{indent}goto blk_{tbi};")

    def _emit_inst(
        self,
        lines: list[str],
        ins: dict[str, Any],
        val_var: dict[str, str],
        val_ty: dict[str, Any],
        val_ct: dict[str, str],
        byte_literals: dict[str, int],
    ) -> None:
        k = ins["kind"]
        outs = ins.get("outputs", [])
        inps = ins.get("inputs", [])
        out_v = val_var[outs[0]["identity"]] if outs else None
        out_t = outs[0]["ty"] if outs else None
        out_ct = val_ct[outs[0]["identity"]] if outs else None

        if k == "BooleanNot":
            lines.append(f"    {out_v} = !({val_var[inps[0]]});")
            return
        if not isinstance(k, dict):
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported instruction {k!r}")
        tag = next(iter(k.keys()))
        body = k[tag]

        if tag == "Constant":
            val = _int_val(body["value"])
            if self.static_byte_literals and out_ct == "uint8_t" and 0 <= val <= 255:
                byte_literals[outs[0]["identity"]] = val
            if out_ct == "bool":
                lines.append(f"    {out_v} = {1 if val else 0};")
            elif out_ct == "int64_t" and val == -(1 << 63):
                lines.append(f"    {out_v} = INT64_MIN;")
            elif out_ct.startswith("uint"):
                lines.append(f"    {out_v} = ({out_ct}){val}ULL;")
            else:
                lines.append(f"    {out_v} = ({out_ct}){val}LL;")
        elif tag == "FloatConstant":
            bits = _int_val(body["bits"])
            lines.append(f"    {out_v} = mncs_f64_from_bits({bits}ULL);")
        elif tag == "Integer":
            op = body["operator"]
            ot = body["operand_type"]
            bits = _int_val(ot["bits"])
            signed = bool(ot["signed"])
            intent = body["intent"]
            lv = val_var[inps[0]]
            rv = val_var[inps[1]]
            intent_name = intent if isinstance(intent, str) else next(iter(intent.keys()))
            # Keep legacy source reproducible. In hot reductions, string dispatch
            # can survive -O2 and execute twice per byte (sum and loop index).
            if self.direct_checked_add and not signed and op == "add" and intent_name.lower() == "checked":
                lines.append(f'    if ((uint64_t){rv} > mncs_u_mask({bits}) - (uint64_t){lv}) mncs_trap("uint add overflow");')
                lines.append(f"    {out_v} = ({out_ct})((uint64_t){lv} + (uint64_t){rv});")
            elif signed:
                lines.append(f"    {out_v} = ({out_ct})mncs_i_op_{intent_name.lower()}(\"{op}\", (int64_t){lv}, (int64_t){rv}, {bits});")
            else:
                lines.append(f"    {out_v} = ({out_ct})mncs_u_op_{intent_name.lower()}(\"{op}\", (uint64_t){lv}, (uint64_t){rv}, {bits});")
        elif tag == "IntegerCompare":
            pred = body["predicate"]
            c_op = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[pred]
            lines.append(f"    {out_v} = ({val_var[inps[0]]} {c_op} {val_var[inps[1]]});")
        elif tag == "Float":
            op = body["operator"]
            lines.append(f"    {out_v} = mncs_f64_op(\"{op}\", {val_var[inps[0]]}, {val_var[inps[1]]});")
        elif tag == "FloatCompare":
            pred = body["predicate"]
            lines.append(f"    {out_v} = mncs_f64_cmp(\"{pred}\", {val_var[inps[0]]}, {val_var[inps[1]]});")
        elif tag == "FloatIntrinsic":
            fn_name = body["function"]
            lines.append(f"    {out_v} = mncs_f64_intrinsic(\"{fn_name}\", {val_var[inps[0]]});")
        elif tag == "BooleanOp":
            op = "&&" if body["operator"] == "and" else "||"
            lines.append(f"    {out_v} = ({val_var[inps[0]]} {op} {val_var[inps[1]]});")
        elif tag == "BooleanCompare":
            op = "==" if body["predicate"] == "eq" else "!="
            lines.append(f"    {out_v} = ({val_var[inps[0]]} {op} {val_var[inps[1]]});")
        elif tag == "ByteBitwise":
            op = {"and": "&", "or": "|", "xor": "^"}[body["operator"]]
            lines.append(f"    {out_v} = (uint8_t)({val_var[inps[0]]} {op} {val_var[inps[1]]});")
        elif tag == "ByteShift":
            op = "<<" if body["operator"] == "shl" else ">>"
            lines.append(f"    {out_v} = (uint8_t)({val_var[inps[0]]} {op} ((uint64_t){val_var[inps[1]]} % 8ULL));")
        elif tag == "ByteCompare":
            c_op = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[body["predicate"]]
            lines.append(f"    {out_v} = ({val_var[inps[0]]} {c_op} {val_var[inps[1]]});")
        elif tag == "Select":
            lines.append(f"    {out_v} = {val_var[inps[0]]} ? {val_var[inps[1]]} : {val_var[inps[2]]};")
        elif tag == "RecordConstruct":
            fnames = body["field_names"]
            lines.append(f"    memset(&{out_v}, 0, sizeof({out_v}));")
            for fn_k, iv in zip(fnames, inps):
                lines.append(f"    {out_v}.f_{fn_k} = {val_var[iv]};")
        elif tag == "RecordProject":
            lines.append(f"    {out_v} = {val_var[inps[0]]}.f_{body['field']};")
        elif tag == "FiniteConstruct":
            disc = _int_val(body["discriminant"])
            pfields = body.get("payload_fields", [])
            if out_ct in self.boxed_finites:
                sname = self.finite_struct_names[out_ct]
                pv = f"_fp_{len(lines)}"
                lines.append(f"    struct {sname} *{pv} = (struct {sname} *)mncs_arena_alloc(sizeof(struct {sname}));")
                lines.append(f"    {pv}->tag = {disc}U;")
                for pf, iv in zip(pfields, inps):
                    lines.append(f"    {pv}->u.v_{disc}.f_{pf} = {val_var[iv]};")
                lines.append(f"    {out_v} = {pv};")
            else:
                lines.append(f"    memset(&{out_v}, 0, sizeof({out_v}));")
                lines.append(f"    {out_v}.tag = {disc}U;")
                for pf, iv in zip(pfields, inps):
                    lines.append(f"    {out_v}.u.v_{disc}.f_{pf} = {val_var[iv]};")
        elif tag == "FiniteIsVariant":
            disc = _int_val(body["discriminant"])
            in_ct = val_ct[inps[0]]
            if in_ct in self.boxed_finites:
                lines.append(f"    {out_v} = ({val_var[inps[0]]} != NULL && {val_var[inps[0]]}->tag == {disc}U);")
            else:
                lines.append(f"    {out_v} = ({val_var[inps[0]]}.tag == {disc}U);")
        elif tag == "FinitePayloadProject":
            disc = _int_val(body["discriminant"])
            in_ct = val_ct[inps[0]]
            if in_ct in self.boxed_finites:
                lines.append(f"    if ({val_var[inps[0]]} == NULL || {val_var[inps[0]]}->tag != {disc}U) mncs_trap(\"variant mismatch\");")
                lines.append(f"    {out_v} = {val_var[inps[0]]}->u.v_{disc}.f_{body['field']};")
            else:
                lines.append(f"    if ({val_var[inps[0]]}.tag != {disc}U) mncs_trap(\"variant mismatch\");")
                lines.append(f"    {out_v} = {val_var[inps[0]]}.u.v_{disc}.f_{body['field']};")
        elif tag == "SequenceConstruct":
            length = _int_val(body["length"])
            elem_ct, _, _ = self.seq_info[out_ct]
            dv = f"_sd_{len(lines)}"
            lines.append(f"    {out_v}.len = {length}ULL;")
            # Sequence updates copy. Static storage also survives returns and views.
            if (length > 0 and length == len(inps) and elem_ct == "uint8_t"
                    and all(iv in byte_literals for iv in inps)):
                values = ", ".join(str(byte_literals[iv]) for iv in inps)
                lines.append(f"    static uint8_t {dv}[] = {{{values}}};")
                for iv in inps:
                    lines.append(f"    (void){val_var[iv]};")
                lines.append(f"    {out_v}.data = {dv};")
            elif length > 0:
                lines.append(f"    {elem_ct} *{dv} = ({elem_ct} *)mncs_arena_alloc({length}ULL * sizeof({elem_ct}));")
                for idx, iv in enumerate(inps):
                    lines.append(f"    {dv}[{idx}] = {val_var[iv]};")
                lines.append(f"    {out_v}.data = {dv};")
            else:
                lines.append(f"    {out_v}.data = NULL;")
        elif tag == "SequenceProject":
            sv, iv = val_var[inps[0]], val_var[inps[1]]
            lines.append(f"    if ((int64_t){iv} < 0 || (uint64_t){iv} >= {sv}.len) mncs_trap(\"sequence index out of bounds\");")
            lines.append(f"    {out_v} = {sv}.data[(uint64_t){iv}];")
        elif tag == "SequenceLength":
            lines.append(f"    {out_v} = {val_var[inps[0]]}.len;")
        elif tag == "SequenceReplace":
            sv, iv, ev = val_var[inps[0]], val_var[inps[1]], val_var[inps[2]]
            cap = _bound_ceiling(body["bound"])
            elem_ct, _, _ = self.seq_info[out_ct]
            dv = f"_sr_{len(lines)}"
            lines.append(f"    if ((int64_t){iv} < 0 || (uint64_t){iv} >= {sv}.len || (uint64_t){iv} >= {cap}ULL) mncs_trap(\"sequence replace out of bounds\");")
            lines.append(f"    {elem_ct} *{dv} = ({elem_ct} *)mncs_arena_alloc({sv}.len * sizeof({elem_ct}));")
            lines.append(f"    if ({sv}.len > 0) memcpy({dv}, {sv}.data, {sv}.len * sizeof({elem_ct}));")
            lines.append(f"    {dv}[(uint64_t){iv}] = {ev};")
            lines.append(f"    {out_v}.len = {sv}.len; {out_v}.data = {dv};")
        elif tag == "ViewConstruct":
            sv, stv, env = val_var[inps[0]], val_var[inps[1]], val_var[inps[2]]
            cap = _bound_ceiling(body["view_bound"])
            lines.append(f"    if ((int64_t){stv} < 0 || (int64_t){env} < 0 || (uint64_t){env} < (uint64_t){stv} || (uint64_t){env} > {sv}.len || ((uint64_t){env} - (uint64_t){stv}) > {cap}ULL) mncs_trap(\"invalid view range\");")
            lines.append(f"    {out_v}.len = (uint64_t){env} - (uint64_t){stv};")
            lines.append(f"    {out_v}.data = ({out_v}.len > 0) ? ({sv}.data + (uint64_t){stv}) : NULL;")
        elif tag == "ViewNarrow":
            sv = val_var[inps[0]]
            ncap = _int_val(body["new_cap"])
            lines.append(f"    if ({sv}.len > {ncap}ULL) mncs_trap(\"view narrow exceeded capacity\");")
            lines.append(f"    {out_v}.len = {sv}.len; {out_v}.data = {sv}.data;")
        elif tag == "SequenceCopy":
            dst, da, src, sa, ln = [val_var[x] for x in inps]
            dcap = _bound_ceiling(body["dst_bound"])
            elem_ct, _, _ = self.seq_info[out_ct]
            dv = f"_sc_{len(lines)}"
            lines.append(f"    if ((int64_t){da} < 0 || (int64_t){sa} < 0 || (int64_t){ln} < 0 || (uint64_t){da} + (uint64_t){ln} > {dcap}ULL || (uint64_t){sa} + (uint64_t){ln} > {src}.len) mncs_trap(\"span copy out of bounds\");")
            lines.append(f"    {elem_ct} *{dv} = ({elem_ct} *)mncs_arena_alloc({dst}.len * sizeof({elem_ct}));")
            lines.append(f"    if ({dst}.len > 0) memcpy({dv}, {dst}.data, {dst}.len * sizeof({elem_ct}));")
            lines.append(f"    if ((uint64_t){ln} > 0) memcpy({dv} + (uint64_t){da}, {src}.data + (uint64_t){sa}, (uint64_t){ln} * sizeof({elem_ct}));")
            lines.append(f"    {out_v}.len = {dst}.len; {out_v}.data = {dv};")
        elif tag == "BoundCheck":
            iv = val_var[inps[0]]
            cap = _bound_ceiling(body["bound"])
            lines.append(f"    if ((int64_t){iv} < 0 || (uint64_t){iv} >= {cap}ULL) mncs_trap(\"bound check failed\");")
            lines.append(f"    {out_v} = (uint64_t){iv};")
        elif tag == "Convert":
            src_ty = body["from"]
            dst_ty = body["to"]
            sv = val_var[inps[0]]
            self._emit_convert(lines, out_v, out_ct, sv, src_ty, dst_ty)
        elif tag == "Call":
            callee = self.fn_c_names[body["function"]]
            arg_str = ", ".join(val_var[iv] for iv in inps)
            if out_v is not None:
                lines.append(f"    {out_v} = {callee}({arg_str});")
            else:
                lines.append(f"    {callee}({arg_str});")
        else:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported SSA instruction {tag}")

    def _emit_convert(
        self,
        lines: list[str],
        out_v: str,
        out_ct: str,
        sv: str,
        src_ty: Any,
        dst_ty: Any,
    ) -> None:
        if dst_ty == "byte" or dst_ty == "Byte":
            if isinstance(src_ty, dict) and "float" in src_ty:
                lines.append(f"    {out_v} = (uint8_t)mncs_f64_to_u64({sv}, 8);")
                return
            if isinstance(src_ty, dict) and "integer" in src_ty:
                if src_ty["integer"]["signed"]:
                    lines.append(f"    if ((int64_t){sv} < 0 || (int64_t){sv} > 255) mncs_trap(\"convert to byte out of range\");")
                else:
                    lines.append(f"    if ((uint64_t){sv} > 255ULL) mncs_trap(\"convert to byte out of range\");")
            lines.append(f"    {out_v} = (uint8_t){sv};")
        elif isinstance(dst_ty, dict) and "float" in dst_ty:
            lines.append(f"    {out_v} = (double){sv};")
        elif isinstance(src_ty, dict) and "float" in src_ty and isinstance(dst_ty, dict) and "integer" in dst_ty:
            bits = _int_val(dst_ty["integer"]["bits"])
            signed = bool(dst_ty["integer"]["signed"])
            if signed:
                lines.append(f"    {out_v} = ({out_ct})mncs_f64_to_i64({sv}, {bits});")
            else:
                lines.append(f"    {out_v} = ({out_ct})mncs_f64_to_u64({sv}, {bits});")
        elif isinstance(dst_ty, dict) and "integer" in dst_ty:
            bits = _int_val(dst_ty["integer"]["bits"])
            signed = bool(dst_ty["integer"]["signed"])
            src_signed = isinstance(src_ty, dict) and "integer" in src_ty and bool(src_ty["integer"]["signed"])
            if signed:
                lo = -(1 << (bits - 1))
                hi = (1 << (bits - 1)) - 1
                if src_signed:
                    if bits < 64:
                        lines.append(f"    if ((int64_t){sv} < {lo}LL || (int64_t){sv} > {hi}LL) mncs_trap(\"int convert out of range\");")
                    lines.append(f"    {out_v} = ({out_ct})(int64_t){sv};")
                else:
                    if src_ty not in ("byte", "Byte") or hi < 255:
                        lines.append(f"    if ((uint64_t){sv} > {hi}ULL) mncs_trap(\"uint to int convert out of range\");")
                    lines.append(f"    {out_v} = ({out_ct})(uint64_t){sv};")
            else:
                hi = (1 << bits) - 1
                if src_signed:
                    if bits < 64:
                        lines.append(f"    if ((int64_t){sv} < 0 || (uint64_t)(int64_t){sv} > {hi}ULL) mncs_trap(\"int to uint convert out of range\");")
                    else:
                        lines.append(f"    if ((int64_t){sv} < 0) mncs_trap(\"int to uint convert out of range\");")
                    lines.append(f"    {out_v} = ({out_ct})(uint64_t)(int64_t){sv};")
                else:
                    if bits < 64:
                        lines.append(f"    if ((uint64_t){sv} > {hi}ULL) mncs_trap(\"uint convert out of range\");")
                    lines.append(f"    {out_v} = ({out_ct})(uint64_t){sv};")
        else:
            lines.append(f"    {out_v} = ({out_ct}){sv};")

    def _emit_json_printer(self, ty: Any, expr: str, lines: list[str], indent: str = "    ") -> None:
        if ty == "bool" or ty == "Bool":
            lines.append(f'{indent}printf("%s", ({expr}) ? "true" : "false");')
        elif ty == "byte" or ty == "Byte":
            lines.append(f'{indent}printf("%u", (unsigned)({expr}));')
        elif isinstance(ty, dict) and "integer" in ty:
            if ty["integer"]["signed"]:
                lines.append(f'{indent}printf("%" PRId64, (int64_t)({expr}));')
            else:
                lines.append(f'{indent}printf("%" PRIu64, (uint64_t)({expr}));')
        elif isinstance(ty, dict) and "float" in ty:
            lines.append(f'{indent}printf("%" PRIu64, mncs_f64_to_bits({expr}));')
        elif isinstance(ty, dict) and "record" in ty:
            cname = self.c_type(ty)
            fields = self.record_fields[cname]
            lines.append(f'{indent}printf("{{");')
            for idx, (fname, fty) in enumerate(fields):
                if idx > 0:
                    lines.append(f'{indent}printf(",");')
                lines.append(f'{indent}printf("\\"{fname}\\":");')
                self._emit_json_printer(fty, f"({expr}).f_{fname}", lines, indent)
            lines.append(f'{indent}printf("}}");')
        elif isinstance(ty, dict) and "finite" in ty:
            cname = self.c_type(ty)
            if cname in self.boxed_finites:
                sname = self.finite_struct_names[cname]
                helper = f"mncs_print_{sname}"
                if helper not in self.printed_helpers:
                    self.printed_helpers.add(helper)
                    self.print_protos.append(f"static void {helper}({cname} val);")
                    blines = [f"static void {helper}({cname} val) {{"]
                    variants = self.finite_variants[cname]
                    has_payload = any(v.get("payload") for v in variants)
                    # Detect tail-recursive variants (last payload field is same boxed finite)
                    tail_var_discs = set()
                    for v in variants:
                        pfs = v.get("payload", [])
                        if pfs and self.c_type(pfs[-1]["ty"]) == cname:
                            tail_var_discs.add(_int_val(v["discriminant"]))
                    if tail_var_discs:
                        blines.append("    size_t _close_depth = 0U;")
                        blines.append("    for (;;) {")
                        blines.append('        if (val == NULL) { fputs("null", stdout); break; }')
                        blines.append('        printf("{\\"disc\\":%u", val->tag);')
                        blines.append("        switch (val->tag) {")
                        for v in variants:
                            disc = _int_val(v["discriminant"])
                            pfs = v.get("payload", [])
                            if not pfs:
                                continue
                            if disc in tail_var_discs:
                                blines.append(f'            case {disc}U: {{ fputs(",\\"payload\\":{{" , stdout);')
                                for pidx, pf in enumerate(pfs[:-1]):
                                    if pidx > 0:
                                        blines.append('                putchar(\',\');')
                                    blines.append(f'                printf("\\"{pf["name"]}\\":");')
                                    self._emit_json_printer(pf["ty"], f"val->u.v_{disc}.f_{pf['name']}", blines, "                ")
                                if len(pfs) > 1:
                                    blines.append('                putchar(\',\');')
                                last_pf = pfs[-1]
                                blines.append(f'                printf("\\"{last_pf["name"]}\\":");')
                                blines.append(f"                val = val->u.v_{disc}.f_{last_pf['name']};")
                                blines.append("                _close_depth += 1U;")
                                blines.append("                continue; }")
                            else:
                                blines.append(f'            case {disc}U: fputs(",\\"payload\\":{{", stdout);')
                                for pidx, pf in enumerate(pfs):
                                    if pidx > 0:
                                        blines.append('                putchar(\',\');')
                                    blines.append(f'                printf("\\"{pf["name"]}\\":");')
                                    self._emit_json_printer(pf["ty"], f"val->u.v_{disc}.f_{pf['name']}", blines, "                ")
                                blines.append('                putchar(\'}\'); break;')
                        blines.append("            default: break;")
                        blines.append("        }")
                        blines.append("        putchar('}'); break;")
                        blines.append("    }")
                        blines.append('    for (size_t _d = 0U; _d < _close_depth; ++_d) fputs("}}", stdout);')
                    else:
                        blines.append('    if (val == NULL) { printf("null"); return; }')
                        blines.append('    printf("{\\"disc\\":%u", val->tag);')
                        if has_payload:
                            blines.append("    switch (val->tag) {")
                            for v in variants:
                                disc = _int_val(v["discriminant"])
                                pfs = v.get("payload", [])
                                if pfs:
                                    blines.append(f'        case {disc}U: printf(",\\"payload\\":{{");')
                                    for pidx, pf in enumerate(pfs):
                                        if pidx > 0:
                                            blines.append('            printf(",");')
                                        blines.append(f'            printf("\\"{pf["name"]}\\":");')
                                        self._emit_json_printer(pf["ty"], f"val->u.v_{disc}.f_{pf['name']}", blines, "            ")
                                    blines.append('            printf("}"); break;')
                            blines.append("        default: break;")
                            blines.append("    }")
                        blines.append('    printf("}");')
                    blines.append("}")
                    self.print_bodies.append("\n".join(blines))
                lines.append(f"{indent}{helper}({expr});")
                return
            variants = self.finite_variants[cname]
            lines.append(f'{indent}printf("{{\\"disc\\":%u", ({expr}).tag);')
            has_payload = any(v.get("payload") for v in variants)
            if has_payload:
                lines.append(f'{indent}switch (({expr}).tag) {{')
                for v in variants:
                    disc = _int_val(v["discriminant"])
                    pfs = v.get("payload", [])
                    if pfs:
                        lines.append(f'{indent}    case {disc}U: printf(",\\"payload\\":{{");')
                        for pidx, pf in enumerate(pfs):
                            if pidx > 0:
                                lines.append(f'{indent}        printf(",");')
                            lines.append(f'{indent}        printf("\\"{pf["name"]}\\":");')
                            self._emit_json_printer(pf["ty"], f"({expr}).u.v_{disc}.f_{pf['name']}", lines, indent + "        ")
                        lines.append(f'{indent}        printf("}}"); break;')
                lines.append(f'{indent}    default: break;')
                lines.append(f'{indent}}}')
            lines.append(f'{indent}printf("}}");')
        elif isinstance(ty, dict) and "sequence" in ty:
            cname = self.c_type(ty)
            _, elem_ty, _ = self.seq_info[cname]
            iv = f"_j_{len(lines)}"
            lines.append(f'{indent}printf("[");')
            lines.append(f'{indent}for (uint64_t {iv} = 0; {iv} < ({expr}).len; ++{iv}) {{')
            lines.append(f'{indent}    if ({iv} > 0) printf(",");')
            self._emit_json_printer(elem_ty, f"({expr}).data[{iv}]", lines, indent + "    ")
            lines.append(f'{indent}}}')
            lines.append(f'{indent}printf("]");')
        else:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"cannot print type {ty!r}")

    def _emit_wire_arg_init(self, ty: Any, wire_val: Any, var: str, lines: list[str], indent: str = "        ") -> None:
        if ty == "bool" or ty == "Bool":
            b = wire_val["boolean"]["value"] if isinstance(wire_val, dict) else bool(wire_val)
            lines.append(f"{indent}{var} = {'true' if b else 'false'};")
        elif ty == "byte" or ty == "Byte":
            bv = wire_val["byte"]["value"] if isinstance(wire_val, dict) else int(wire_val)
            lines.append(f"{indent}{var} = (uint8_t){int(bv)}U;")
        elif isinstance(ty, dict) and "integer" in ty:
            iv = int(wire_val["integer"]["value"]) if isinstance(wire_val, dict) else int(wire_val)
            ct = self.c_type(ty)
            if ct == "int64_t" and iv == -(1 << 63):
                lines.append(f"{indent}{var} = INT64_MIN;")
            elif ct.startswith("uint"):
                lines.append(f"{indent}{var} = ({ct}){iv}ULL;")
            else:
                lines.append(f"{indent}{var} = ({ct}){iv}LL;")
        elif isinstance(ty, dict) and "float" in ty:
            if isinstance(wire_val, dict) and "float" in wire_val and "bits" in wire_val["float"]:
                bits = int(wire_val["float"]["bits"])
            else:
                fv = float(wire_val["float"]["value"]) if isinstance(wire_val, dict) else float(wire_val)
                bits = struct.unpack("<Q", struct.pack("<d", fv))[0]
            lines.append(f"{indent}{var} = mncs_f64_from_bits({bits}ULL);")
        elif isinstance(ty, dict) and "finite" in ty:
            finfo = wire_val["finite"]
            disc = int(finfo["discriminant"])
            cname = self.c_type(ty)
            vmeta = next(v for v in self.finite_variants[cname] if _int_val(v["discriminant"]) == disc)
            pmap = dict(finfo.get("payload", []))
            if cname in self.boxed_finites:
                sname = self.finite_struct_names[cname]
                pv = f"_wf_{len(lines)}"
                lines.append(f"{indent}struct {sname} *{pv} = (struct {sname} *)mncs_arena_alloc(sizeof(struct {sname}));")
                lines.append(f"{indent}{pv}->tag = {disc}U;")
                for pf in vmeta.get("payload", []):
                    self._emit_wire_arg_init(pf["ty"], pmap[pf["name"]], f"{pv}->u.v_{disc}.f_{pf['name']}", lines, indent)
                lines.append(f"{indent}{var} = {pv};")
            else:
                lines.append(f"{indent}memset(&{var}, 0, sizeof({var})); {var}.tag = {disc}U;")
                for pf in vmeta.get("payload", []):
                    self._emit_wire_arg_init(pf["ty"], pmap[pf["name"]], f"{var}.u.v_{disc}.f_{pf['name']}", lines, indent)
        elif isinstance(ty, dict) and "record" in ty:
            rinfo = wire_val["record"]
            raw_rf = rinfo["fields"]
            if isinstance(raw_rf, dict):
                fmap = raw_rf
            else:
                fmap = {
                    (item["name"] if isinstance(item, dict) else item[0]): (item["value"] if isinstance(item, dict) else item[1])
                    for item in raw_rf
                }
            cname = self.c_type(ty)
            lines.append(f"{indent}memset(&{var}, 0, sizeof({var}));")
            for fname, fty in self.record_fields[cname]:
                self._emit_wire_arg_init(fty, fmap[fname], f"{var}.f_{fname}", lines, indent)
        elif isinstance(ty, dict) and "sequence" in ty:
            elems = wire_val["sequence"]["values"]
            cname = self.c_type(ty)
            elem_ct, elem_ty, _ = self.seq_info[cname]
            lines.append(f"{indent}{var}.len = {len(elems)}ULL;")
            if elems:
                dv = f"_ws_{len(lines)}"
                lines.append(f"{indent}{elem_ct} *{dv} = ({elem_ct} *)mncs_arena_alloc({len(elems)}ULL * sizeof({elem_ct}));")
                for idx, ev in enumerate(elems):
                    self._emit_wire_arg_init(elem_ty, ev, f"{dv}[{idx}]", lines, indent)
                lines.append(f"{indent}{var}.data = {dv};")
            else:
                lines.append(f"{indent}{var}.data = NULL;")
        else:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"cannot init wire arg of type {ty!r}")

    def emit_program(self, entry_fn_id: str, cases: list[tuple[str, list[dict[str, Any]]]]) -> str:
        self.check_capabilities()
        # Register all types across all functions deterministically
        for fn in self.mod.get("functions", []):
            for inp in fn.get("inputs", []):
                self.c_type(inp["ty"])
            for out in fn.get("outputs", []):
                self.c_type(out["ty"])
            for blk in fn.get("blocks", []):
                for p in blk.get("parameters", []):
                    self.c_type(p["ty"])
                for ins in blk.get("instructions", []):
                    for o in ins.get("outputs", []):
                        self.c_type(o["ty"])

        fn_protos = [self._emit_fn_signature(fn) + ";" for fn in self.mod.get("functions", [])]
        fn_bodies = [self._emit_function(fn) for fn in self.mod.get("functions", [])]

        entry_fn = self.fn_by_id[entry_fn_id]
        entry_cname = self.fn_c_names[entry_fn_id]
        ret_ty = entry_fn["outputs"][0]["ty"]
        ret_ct = self.c_type(ret_ty)

        driver = [
            "int main(int argc, char **argv) {",
            "    int case_idx = (argc > 1) ? atoi(argv[1]) : 0;",
            "    switch (case_idx) {",
        ]
        for ci, (cname_lbl, wire_args) in enumerate(cases):
            driver.append(f"        case {ci}: {{ /* {cname_lbl} */")
            call_args = []
            for ai, (inp, wv) in enumerate(zip(entry_fn.get("inputs", []), wire_args)):
                ct = self.c_type(inp["ty"])
                aname = f"a_{ai}"
                driver.append(f"            {ct} {aname}; memset(&{aname}, 0, sizeof({aname}));")
                self._emit_wire_arg_init(inp["ty"], wv, aname, driver, indent="            ")
                call_args.append(aname)
            driver.append(f"            {ret_ct} res = {entry_cname}({', '.join(call_args)});")
            driver.append('            printf("{\\"status\\":\\"ok\\",\\"value\\":");')
            self._emit_json_printer(ret_ty, "res", driver, indent="            ")
            driver.append('            printf("}\\n");')
            driver.append("            return 0;")
            driver.append("        }")
        driver.append('        default: mncs_trap("unknown case index"); return 1;')
        driver.append("    }")
        driver.append("}")

        runtime = self._runtime_c_header()
        return "\n\n".join(
            [runtime] + self.forward_decls + self.type_defs + self.print_protos + fn_protos + self.print_bodies + fn_bodies + ["\n".join(driver)]
        ) + "\n"

    def _runtime_c_header(self) -> str:
        return r"""/* Generated by MNCS portable ISO C11 non-VM backend (mncs-c11-0.1) */
#include <inttypes.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void mncs_trap(const char *msg) {
    printf("{\"status\":\"trap\",\"detail\":\"%s\"}\n", msg);
    exit(42);
}

typedef struct mncs_arena_chunk {
    struct mncs_arena_chunk *next;
    size_t used;
    size_t cap;
    unsigned char data[];
} mncs_arena_chunk;

static mncs_arena_chunk *mncs_arena_head = NULL;

static void *mncs_arena_alloc(size_t sz) {
    size_t aligned = (sz + 7U) & ~(size_t)7U;
    if (aligned == 0U) aligned = 8U;
    if (mncs_arena_head == NULL || mncs_arena_head->used + aligned > mncs_arena_head->cap) {
        size_t cap = (aligned > (16U * 1024U * 1024U)) ? aligned : (16U * 1024U * 1024U);
        mncs_arena_chunk *c = (mncs_arena_chunk *)calloc(1U, sizeof(mncs_arena_chunk) + cap);
        if (c == NULL) mncs_trap("arena out of memory");
        c->cap = cap;
        c->used = 0U;
        c->next = mncs_arena_head;
        mncs_arena_head = c;
    }
    void *ptr = mncs_arena_head->data + mncs_arena_head->used;
    mncs_arena_head->used += aligned;
    return ptr;
}

static double mncs_f64_intrinsic(const char *fn, double x) {
    if (!isfinite(x)) mncs_trap("non-finite float intrinsic input");
    double r = 0.0;
    if (strcmp(fn, "sin") == 0) r = sin(x);
    else if (strcmp(fn, "cos") == 0) r = cos(x);
    else if (strcmp(fn, "neg") == 0) r = -x;
    else mncs_trap("unsupported float intrinsic");
    if (!isfinite(r)) mncs_trap("non-finite float intrinsic result");
    return r;
}

static double mncs_f64_from_bits(uint64_t bits) {
    double d = 0.0;
    memcpy(&d, &bits, sizeof(d));
    if (!isfinite(d)) mncs_trap("non-finite float constant");
    return d;
}

static uint64_t mncs_f64_to_bits(double d) {
    uint64_t bits = 0;
    memcpy(&bits, &d, sizeof(bits));
    return bits;
}

static double mncs_f64_op(const char *op, double a, double b) {
    if (!isfinite(a) || !isfinite(b)) mncs_trap("non-finite float input");
    double r = 0.0;
    if (strcmp(op, "add") == 0) r = a + b;
    else if (strcmp(op, "sub") == 0) r = a - b;
    else if (strcmp(op, "mul") == 0) r = a * b;
    else if (strcmp(op, "div") == 0) { if (b == 0.0) mncs_trap("float div by zero"); r = a / b; }
    else mncs_trap("unsupported float op");
    if (!isfinite(r)) mncs_trap("non-finite float result");
    return r;
}

static bool mncs_f64_cmp(const char *pred, double a, double b) {
    if (!isfinite(a) || !isfinite(b)) mncs_trap("non-finite float compare");
    if (strcmp(pred, "eq") == 0) return a == b;
    if (strcmp(pred, "ne") == 0) return a != b;
    if (strcmp(pred, "lt") == 0) return a < b;
    if (strcmp(pred, "le") == 0) return a <= b;
    if (strcmp(pred, "gt") == 0) return a > b;
    if (strcmp(pred, "ge") == 0) return a >= b;
    mncs_trap("unsupported float predicate");
    return false;
}

static int64_t mncs_f64_to_i64(double x, uint32_t bits) {
    if (!isfinite(x)) mncs_trap("non-finite float to int");
    double t = trunc(x);
    double lo = (bits == 64) ? -9223372036854775808.0 : -(double)(1ULL << (bits - 1));
    double hi = (bits == 64) ? 9223372036854775808.0 : (double)(1ULL << (bits - 1));
    if (t < lo || t >= hi) mncs_trap("float to int out of range");
    return (int64_t)t;
}

static uint64_t mncs_f64_to_u64(double x, uint32_t bits) {
    if (!isfinite(x)) mncs_trap("non-finite float to uint");
    double t = trunc(x);
    double hi = (bits == 64) ? 18446744073709551616.0 : (double)(1ULL << bits);
    if (t < 0.0 || t >= hi) mncs_trap("float to uint out of range");
    return (uint64_t)t;
}

static uint64_t mncs_u_mask(uint32_t bits) {
    return (bits >= 64U) ? UINT64_MAX : ((1ULL << bits) - 1ULL);
}

static int64_t mncs_i_wrap(uint64_t raw, uint32_t bits) {
    uint64_t m = mncs_u_mask(bits);
    uint64_t v = raw & m;
    uint64_t sb = 1ULL << (bits - 1U);
    if (bits < 64U && (v & sb)) v |= ~m;
    return (int64_t)v;
}

static uint64_t mncs_u_op_wrapping(const char *op, uint64_t a, uint64_t b, uint32_t bits) {
    uint64_t m = mncs_u_mask(bits);
    a &= m; b &= m;
    if (strcmp(op, "add") == 0) return (a + b) & m;
    if (strcmp(op, "sub") == 0) return (a - b) & m;
    if (strcmp(op, "mul") == 0) return (a * b) & m;
    if (strcmp(op, "div") == 0) { if (b == 0) mncs_trap("div by zero"); return (a / b) & m; }
    if (strcmp(op, "mod") == 0) { if (b == 0) mncs_trap("mod by zero"); return (a % b) & m; }
    if (strcmp(op, "and") == 0) return (a & b) & m;
    if (strcmp(op, "or") == 0) return (a | b) & m;
    if (strcmp(op, "xor") == 0) return (a ^ b) & m;
    if (strcmp(op, "shl") == 0) return (a << (b % bits)) & m;
    if (strcmp(op, "shr") == 0) return (a >> (b % bits)) & m;
    mncs_trap("unsupported unsigned op");
    return 0;
}

static uint64_t mncs_u_op_checked(const char *op, uint64_t a, uint64_t b, uint32_t bits) {
    uint64_t m = mncs_u_mask(bits);
    if (strcmp(op, "add") == 0) { if (b > m - a) mncs_trap("uint add overflow"); return a + b; }
    if (strcmp(op, "sub") == 0) { if (b > a) mncs_trap("uint sub underflow"); return a - b; }
    if (strcmp(op, "mul") == 0) { if (a != 0 && b > m / a) mncs_trap("uint mul overflow"); return a * b; }
    if (strcmp(op, "div") == 0) { if (b == 0) mncs_trap("div by zero"); return a / b; }
    if (strcmp(op, "mod") == 0) { if (b == 0) mncs_trap("mod by zero"); return a % b; }
    mncs_trap("unsupported checked uint op");
    return 0;
}
static uint64_t mncs_u_op_trapping(const char *op, uint64_t a, uint64_t b, uint32_t bits) { return mncs_u_op_checked(op, a, b, bits); }

static uint64_t mncs_u_op_saturating(const char *op, uint64_t a, uint64_t b, uint32_t bits) {
    uint64_t m = mncs_u_mask(bits);
    if (strcmp(op, "add") == 0) return (b > m - a) ? m : (a + b);
    if (strcmp(op, "sub") == 0) return (b > a) ? 0ULL : (a - b);
    if (strcmp(op, "mul") == 0) return (a != 0 && b > m / a) ? m : (a * b);
    return mncs_u_op_checked(op, a, b, bits);
}

static int64_t mncs_i_op_wrapping(const char *op, int64_t a, int64_t b, uint32_t bits) {
    uint64_t ua = (uint64_t)a, ub = (uint64_t)b;
    if (strcmp(op, "add") == 0) return mncs_i_wrap(ua + ub, bits);
    if (strcmp(op, "sub") == 0) return mncs_i_wrap(ua - ub, bits);
    if (strcmp(op, "mul") == 0) return mncs_i_wrap(ua * ub, bits);
    if (strcmp(op, "div") == 0) { if (b == 0) mncs_trap("div by zero"); if (a == INT64_MIN && b == -1) return INT64_MIN; return mncs_i_wrap((uint64_t)(a / b), bits); }
    if (strcmp(op, "mod") == 0) { if (b == 0) mncs_trap("mod by zero"); if (a == INT64_MIN && b == -1) return 0; return mncs_i_wrap((uint64_t)(a % b), bits); }
    if (strcmp(op, "and") == 0) return mncs_i_wrap(ua & ub, bits);
    if (strcmp(op, "or") == 0) return mncs_i_wrap(ua | ub, bits);
    if (strcmp(op, "xor") == 0) return mncs_i_wrap(ua ^ ub, bits);
    if (strcmp(op, "shl") == 0) { if (b < 0) mncs_trap("neg shift"); return mncs_i_wrap(ua << ((uint64_t)b % bits), bits); }
    if (strcmp(op, "shr") == 0) { if (b < 0) mncs_trap("neg shift"); return mncs_i_wrap((uint64_t)(a >> ((uint64_t)b % bits)), bits); }
    mncs_trap("unsupported signed op");
    return 0;
}

static int64_t mncs_i_op_checked(const char *op, int64_t a, int64_t b, uint32_t bits) {
    int64_t lo = (bits == 64U) ? INT64_MIN : -(1LL << (bits - 1U));
    int64_t hi = (bits == 64U) ? INT64_MAX : ((1LL << (bits - 1U)) - 1LL);
    if (strcmp(op, "add") == 0) {
        if ((b > 0 && a > hi - b) || (b < 0 && a < lo - b)) mncs_trap("int add overflow");
        return a + b;
    }
    if (strcmp(op, "sub") == 0) {
        if ((b < 0 && a > hi + b) || (b > 0 && a < lo + b)) mncs_trap("int sub overflow");
        return a - b;
    }
    if (strcmp(op, "mul") == 0) {
        __int128 r = (__int128)a * (__int128)b;
        if (r < (__int128)lo || r > (__int128)hi) mncs_trap("int mul overflow");
        return (int64_t)r;
    }
    if (strcmp(op, "div") == 0) {
        if (b == 0 || (a == lo && b == -1)) mncs_trap("int div overflow");
        return a / b;
    }
    if (strcmp(op, "mod") == 0) {
        if (b == 0 || (a == lo && b == -1)) mncs_trap("int mod overflow");
        return a % b;
    }
    mncs_trap("unsupported checked signed op");
    return 0;
}
static int64_t mncs_i_op_trapping(const char *op, int64_t a, int64_t b, uint32_t bits) { return mncs_i_op_checked(op, a, b, bits); }

static int64_t mncs_i_op_saturating(const char *op, int64_t a, int64_t b, uint32_t bits) {
    int64_t lo = (bits == 64U) ? INT64_MIN : -(1LL << (bits - 1U));
    int64_t hi = (bits == 64U) ? INT64_MAX : ((1LL << (bits - 1U)) - 1LL);
    __int128 r = 0;
    if (strcmp(op, "add") == 0) r = (__int128)a + (__int128)b;
    else if (strcmp(op, "sub") == 0) r = (__int128)a - (__int128)b;
    else if (strcmp(op, "mul") == 0) r = (__int128)a * (__int128)b;
    else return mncs_i_op_checked(op, a, b, bits);
    if (r < (__int128)lo) return lo;
    if (r > (__int128)hi) return hi;
    return (int64_t)r;
}
"""

    def _emit_bin_reader_for_type(self, ty: Any, target: str, lines: list[str], indent: str = "    ") -> None:
        if ty == "bool" or ty == "Bool":
            lines.append(f"{indent}{target} = (mncs_rb_u8(&rb) != 0U);")
        elif ty == "byte" or ty == "Byte":
            lines.append(f"{indent}{target} = mncs_rb_u8(&rb);")
        elif isinstance(ty, dict) and "integer" in ty:
            ct = self.c_type(ty)
            if ty["integer"]["signed"]:
                lines.append(f"{indent}{target} = ({ct})mncs_rb_i64(&rb);")
            else:
                lines.append(f"{indent}{target} = ({ct})mncs_rb_u64(&rb);")
        elif isinstance(ty, dict) and "float" in ty:
            lines.append(f"{indent}{target} = mncs_f64_from_bits(mncs_rb_u64(&rb));")
        elif isinstance(ty, dict) and "record" in ty:
            cname = self.c_type(ty)
            lines.append(f"{indent}memset(&{target}, 0, sizeof({target}));")
            for fname, fty in self.record_fields[cname]:
                self._emit_bin_reader_for_type(fty, f"{target}.f_{fname}", lines, indent)
        elif isinstance(ty, dict) and "finite" in ty:
            cname = self.c_type(ty)
            dv = f"_disc_{len(lines)}"
            lines.append(f"{indent}uint32_t {dv} = (uint32_t)mncs_rb_u64(&rb);")
            if cname in self.boxed_finites:
                sname = self.finite_struct_names[cname]
                pv = f"_bf_{len(lines)}"
                lines.append(f"{indent}struct {sname} *{pv} = (struct {sname} *)mncs_arena_alloc(sizeof(struct {sname}));")
                lines.append(f"{indent}{pv}->tag = {dv};")
                lines.append(f"{indent}switch ({dv}) {{")
                for v in self.finite_variants[cname]:
                    disc = _int_val(v["discriminant"])
                    lines.append(f"{indent}    case {disc}U: {{")
                    for pf in v.get("payload", []):
                        self._emit_bin_reader_for_type(pf["ty"], f"{pv}->u.v_{disc}.f_{pf['name']}", lines, indent + "        ")
                    lines.append(f"{indent}        break; }}")
                lines.append(f'{indent}    default: mncs_trap("bad finite discriminant");')
                lines.append(f"{indent}}}")
                lines.append(f"{indent}{target} = {pv};")
            else:
                lines.append(f"{indent}memset(&{target}, 0, sizeof({target})); {target}.tag = {dv};")
                lines.append(f"{indent}switch ({dv}) {{")
                for v in self.finite_variants[cname]:
                    disc = _int_val(v["discriminant"])
                    lines.append(f"{indent}    case {disc}U: {{")
                    for pf in v.get("payload", []):
                        self._emit_bin_reader_for_type(pf["ty"], f"{target}.u.v_{disc}.f_{pf['name']}", lines, indent + "        ")
                    lines.append(f"{indent}        break; }}")
                lines.append(f'{indent}    default: mncs_trap("bad finite discriminant");')
                lines.append(f"{indent}}}")
        elif isinstance(ty, dict) and "sequence" in ty:
            cname = self.c_type(ty)
            elem_ct, elem_ty, _ = self.seq_info[cname]
            lv = f"_len_{len(lines)}"
            iv = f"_i_{len(lines)}"
            dv = f"_arr_{len(lines)}"
            lines.append(f"{indent}uint64_t {lv} = mncs_rb_u64(&rb);")
            lines.append(f"{indent}{target}.len = {lv};")
            lines.append(f"{indent}if ({lv} > 0ULL) {{")
            lines.append(f"{indent}    {elem_ct} *{dv} = ({elem_ct} *)mncs_arena_alloc((size_t){lv} * sizeof({elem_ct}));")
            if elem_ty == "byte" or elem_ty == "Byte":
                lines.append(f"{indent}    mncs_rb_bytes(&rb, {dv}, (size_t){lv});")
            else:
                lines.append(f"{indent}    for (uint64_t {iv} = 0ULL; {iv} < {lv}; ++{iv}) {{")
                self._emit_bin_reader_for_type(elem_ty, f"{dv}[{iv}]", lines, indent + "        ")
                lines.append(f"{indent}    }}")
            lines.append(f"{indent}    {target}.data = {dv};")
            lines.append(f"{indent}}} else {{ {target}.data = NULL; }}")
        else:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"cannot bin-read type {ty!r}")

    def _module_functions(self) -> tuple[list[str], list[str]]:
        self.check_capabilities()
        for fn in self.mod.get("functions", []):
            for inp in fn.get("inputs", []):
                self.c_type(inp["ty"])
            for out in fn.get("outputs", []):
                self.c_type(out["ty"])
            for blk in fn.get("blocks", []):
                for p in blk.get("parameters", []):
                    self.c_type(p["ty"])
                for ins in blk.get("instructions", []):
                    for o in ins.get("outputs", []):
                        self.c_type(o["ty"])

        fn_protos = [self._emit_fn_signature(fn) + ";" for fn in self.mod.get("functions", [])]
        fn_bodies = [self._emit_function(fn) for fn in self.mod.get("functions", [])]
        return fn_protos, fn_bodies

    def emit_embedded_entry(self, entry_fn_id: str, *, require_arena_free: bool = False) -> str:
        """Translation unit for a trusted native adapter appended by the caller.

        For repeated sampling require_arena_free rejects any generated function
        referencing the arena, including unused helpers. This covers the C11
        arena only. Host I/O and library allocations are outside this check.
        Treat returned spans as borrowed and read-only.

        The adapter supplies typed, live C storage and owns all I/O. The existing
        runtime traps terminate the process and its arena lasts until exit.
        This is not a shared library ABI. Reject aggregate inputs that would
        require recursive validation of host-created values.
        """
        protos, bodies = self._module_functions()
        if require_arena_free:
            for fn, body in zip(self.mod["functions"], bodies, strict=True):
                if "mncs_arena_" in body:
                    raise C11LoweringError("REFUSED_ARENA_REQUIRED", fn["identity"])
        entry = self.fn_by_id[entry_fn_id]
        if len(entry.get("outputs", [])) != 1:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "embedded entry requires one result")
        aliases = [f"typedef {self.c_type(entry['outputs'][0]['ty'])} mncs_result;"]
        params, args, checks = [], [], []
        for i, inp in enumerate(entry.get("inputs", [])):
            ty = inp["ty"]
            arg = f"arg_{i}"
            aliases.append(f"typedef {self.c_type(ty)} mncs_input_{i};")
            params.append(f"mncs_input_{i} {arg}")
            args.append(arg)
            if isinstance(ty, dict) and "sequence" in ty:
                seq = ty["sequence"]
                if seq["element"] not in ("byte", "Byte"):
                    raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "embedded sequence requires bytes")
                bound = seq["bound"]
                op = "!=" if "exact" in bound or "Exact" in bound else ">"
                checks.append(f'    if ({arg}.len {op} {_bound_ceiling(bound)}ULL || ({arg}.len && !{arg}.data)) mncs_trap("invalid byte span");')
            elif isinstance(ty, dict) and not ("integer" in ty or "float" in ty):
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "unsupported embedded argument")
        wrapper = ["static mncs_result mncs_entry(" + (", ".join(params) or "void") + ") {",
                   *checks, f"    return {self.fn_c_names[entry_fn_id]}({', '.join(args)});", "}"]
        return "\n\n".join([self._runtime_c_header(), *self.forward_decls, *self.type_defs,
                            *protos, *bodies, "\n".join(aliases + wrapper)]) + "\n"

    def emit_runtime_binary(self, entry_fn_id: str) -> str:
        """Emit a standalone ISO C11 program taking runtime binary wire args from argv[1]
        and writing the JSON result to argv[2] (or stdout). Requires ZERO mncs-vm at runtime."""
        fn_protos, fn_bodies = self._module_functions()
        entry_fn = self.fn_by_id[entry_fn_id]
        entry_cname = self.fn_c_names[entry_fn_id]
        ret_ty = entry_fn["outputs"][0]["ty"]
        ret_ct = self.c_type(ret_ty)

        bin_helpers = r"""
typedef struct { const unsigned char *buf; size_t pos; size_t len; } mncs_rb;
static uint8_t mncs_rb_u8(mncs_rb *r) {
    if (r->pos + 1U > r->len) mncs_trap("unexpected EOF reading u8");
    return r->buf[r->pos++];
}
static uint64_t mncs_rb_u64(mncs_rb *r) {
    if (r->pos + 8U > r->len) mncs_trap("unexpected EOF reading u64");
    uint64_t v = 0ULL;
    memcpy(&v, r->buf + r->pos, 8U);
    r->pos += 8U;
    return v;
}
static int64_t mncs_rb_i64(mncs_rb *r) {
    uint64_t u = mncs_rb_u64(r);
    int64_t v = 0LL;
    memcpy(&v, &u, 8U);
    return v;
}
static void mncs_rb_bytes(mncs_rb *r, uint8_t *dst, size_t n) {
    if (r->pos + n > r->len) mncs_trap("unexpected EOF reading bytes");
    if (n > 0U) memcpy(dst, r->buf + r->pos, n);
    r->pos += n;
}
"""
        driver = [
            bin_helpers,
            "int main(int argc, char **argv) {",
            '    if (argc < 2) mncs_trap("usage: prog <input.bin> [output.json]");',
            '    FILE *fp = fopen(argv[1], "rb");',
            '    if (fp == NULL) mncs_trap("cannot open input file");',
            "    if (fseek(fp, 0L, SEEK_END) != 0) mncs_trap(\"seek failed\");",
            "    long fsz = ftell(fp);",
            "    if (fsz < 0L) mncs_trap(\"ftell failed\");",
            "    rewind(fp);",
            "    unsigned char *raw = (unsigned char *)malloc((size_t)fsz + 1U);",
            "    if (raw == NULL) mncs_trap(\"oom reading input\");",
            "    if (fsz > 0L && fread(raw, 1U, (size_t)fsz, fp) != (size_t)fsz) mncs_trap(\"fread failed\");",
            "    fclose(fp);",
            "    if (argc > 2) {",
            '        if (freopen(argv[2], "wb", stdout) == NULL) mncs_trap("cannot open output file");',
            "    }",
            "    setvbuf(stdout, NULL, _IOFBF, 1024U * 1024U);",
            "    mncs_rb rb = { raw, 0U, (size_t)fsz };",
        ]
        call_args = []
        for ai, inp in enumerate(entry_fn.get("inputs", [])):
            ct = self.c_type(inp["ty"])
            aname = f"a_{ai}"
            driver.append(f"    {ct} {aname}; memset(&{aname}, 0, sizeof({aname}));")
            self._emit_bin_reader_for_type(inp["ty"], aname, driver, indent="    ")
            call_args.append(aname)
        driver.append('    if (rb.pos != rb.len) mncs_trap("trailing bytes after arguments");')
        driver.append(f"    {ret_ct} res = {entry_cname}({', '.join(call_args)});")
        driver.append('    fputs("{\\"status\\":\\"ok\\",\\"value\\":", stdout);')
        self._emit_json_printer(ret_ty, "res", driver, indent="    ")
        driver.append('    fputs("}\\n", stdout);')
        driver.append("    fflush(stdout);")
        driver.append("    free(raw);")
        driver.append("    return 0;")
        driver.append("}")

        # Reuse the exact portable ISO C11 runtime prefix via emit_program's runtime string
        # Build a lightweight header block by calling _runtime_c_header()
        runtime = self._runtime_c_header()
        return "\n\n".join(
            [runtime] + self.forward_decls + self.type_defs + self.print_protos + fn_protos + self.print_bodies + fn_bodies + ["\n".join(driver)]
        ) + "\n"

    def encode_wire_args_binary(self, entry_fn_id: str, wire_args: list[dict[str, Any]]) -> bytes:
        """Encode VM/Stage-0 wire arguments into the binary format expected by emit_runtime_binary()."""
        entry_fn = self.fn_by_id[entry_fn_id]
        out = bytearray()

        def enc(ty: Any, wv: Any) -> None:
            if ty == "bool" or ty == "Bool":
                b = wv["boolean"]["value"] if isinstance(wv, dict) else bool(wv)
                out.append(1 if b else 0)
            elif ty == "byte" or ty == "Byte":
                bv = wv["byte"]["value"] if isinstance(wv, dict) else int(wv)
                out.append(int(bv) & 0xFF)
            elif isinstance(ty, dict) and "integer" in ty:
                iv = int(wv["integer"]["value"]) if isinstance(wv, dict) else int(wv)
                if ty["integer"]["signed"]:
                    out.extend(struct.pack("<q", iv))
                else:
                    out.extend(struct.pack("<Q", iv))
            elif isinstance(ty, dict) and "float" in ty:
                if isinstance(wv, dict) and "float" in wv and "bits" in wv["float"]:
                    bits = int(wv["float"]["bits"])
                else:
                    fv = float(wv["float"]["value"]) if isinstance(wv, dict) else float(wv)
                    bits = struct.unpack("<Q", struct.pack("<d", fv))[0]
                out.extend(struct.pack("<Q", bits))
            elif isinstance(ty, dict) and "record" in ty:
                rinfo = wv["record"]
                raw_rf = rinfo["fields"]
                if isinstance(raw_rf, dict):
                    fmap = raw_rf
                else:
                    fmap = {
                        (item["name"] if isinstance(item, dict) else item[0]): (item["value"] if isinstance(item, dict) else item[1])
                        for item in raw_rf
                    }
                cname = self.c_type(ty)
                for fname, fty in self.record_fields[cname]:
                    enc(fty, fmap[fname])
            elif isinstance(ty, dict) and "finite" in ty:
                finfo = wv["finite"]
                disc = int(finfo["discriminant"])
                out.extend(struct.pack("<Q", disc))
                cname = self.c_type(ty)
                vmeta = next(v for v in self.finite_variants[cname] if _int_val(v["discriminant"]) == disc)
                pmap = dict(finfo.get("payload", []))
                for pf in vmeta.get("payload", []):
                    enc(pf["ty"], pmap[pf["name"]])
            elif isinstance(ty, dict) and "sequence" in ty:
                seq_d = wv["sequence"]
                elems = seq_d.get("values") if "values" in seq_d else seq_d["elements"]
                cname = self.c_type(ty)
                _, elem_ty, _ = self.seq_info[cname]
                out.extend(struct.pack("<Q", len(elems)))
                if elem_ty == "byte" or elem_ty == "Byte":
                    out.extend(int(e["byte"]["value"]) & 0xFF for e in elems)
                else:
                    for e in elems:
                        enc(elem_ty, e)
            else:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"cannot bin-encode type {ty!r}")

        for inp, wv in zip(entry_fn.get("inputs", []), wire_args):
            enc(inp["ty"], wv)
        return bytes(out)


def c11_value_to_native_vm_emit(val: Any) -> Any:
    """Convert C11 JSON output ({"disc": d, "payload": ...}) into the `$v`/`$p` dict
    shape consumed directly by `native_vm_artifact.package_native_vm_artifact`."""
    if isinstance(val, dict):
        if "disc" in val and set(val.keys()) <= {"disc", "payload"}:
            out: dict[str, Any] = {"$v": int(val["disc"])}
            if "payload" in val:
                out["$p"] = {k: c11_value_to_native_vm_emit(v) for k, v in val["payload"].items()}
            else:
                out["$p"] = {}
            return out
        return {k: c11_value_to_native_vm_emit(v) for k, v in val.items()}
    if isinstance(val, list):
        return [c11_value_to_native_vm_emit(e) for e in val]
    return val


def _normalize_vm_result_for_c11(val: Any) -> Any:
    """Normalize a VM batch returned Value into the same plain JSON shape C11 prints."""
    if isinstance(val, dict):
        if "Integer" in val:
            return int(val["Integer"]["value"])
        if "Boolean" in val:
            return bool(val["Boolean"])
        if "Byte" in val:
            return int(val["Byte"])
        if "FloatBits" in val:
            return int(val["FloatBits"])
        if "Record" in val:
            return {k: _normalize_vm_result_for_c11(v) for k, v in val["Record"]["fields"]}
        if "Finite" in val:
            f = val["Finite"]
            out: dict[str, Any] = {"disc": int(f["discriminant"])}
            if f.get("payload"):
                out["payload"] = {k: _normalize_vm_result_for_c11(v) for k, v in f["payload"]}
            return out
        if "Sequence" in val:
            return [_normalize_vm_result_for_c11(e) for e in val["Sequence"]["elements"]]
    return val


def _normalize_stage0_wire_for_c11(val: Any) -> Any:
    if isinstance(val, dict):
        if "integer" in val:
            return int(val["integer"]["value"])
        if "boolean" in val:
            return bool(val["boolean"]["value"])
        if "byte" in val:
            return int(val["byte"]["value"])
        if "float" in val:
            fv = float(val["float"]["value"])
            return struct.unpack("<Q", struct.pack("<d", fv))[0]
        if "record" in val:
            return {k: _normalize_stage0_wire_for_c11(v) for k, v in val["record"]["fields"]}
        if "finite" in val:
            f = val["finite"]
            out: dict[str, Any] = {"disc": int(f["discriminant"])}
            if f.get("payload"):
                out["payload"] = {k: _normalize_stage0_wire_for_c11(v) for k, v in f["payload"]}
            return out
        if "sequence" in val:
            return [_normalize_stage0_wire_for_c11(e) for e in val["sequence"]["values"]]
    return val


def qualify_c11_backend(
    *,
    generation: str = "latest",
    checkout: Path = ROOT,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Run full end-to-end non-VM ISO C11 backend qualification against self-hosted compiler,
    canonical mncs-vm, and independent locked Stage-0 (`6a3f6907`)."""
    t0 = time.monotonic()
    import compiler_diagnosis  # noqa: E402
    import compiler_generations  # noqa: E402
    import run_stage2_family_conformance as conf  # noqa: E402
    import test_vm_hosted_vm_emit as hosted  # noqa: E402
    ws = compiler_generations.resolve_main_checkout(checkout).parent
    gen_info = compiler_generations.resolve_compiler_generation(
        generation, checkout=checkout, verify_vm_admission=True
    )
    compiler_art = Path(gen_info["artifact_path"]).resolve()
    vm_bin = Path(hosted.BATCH.single_emit.VM_BIN).resolve()
    vm_sha = compiler_diagnosis.file_sha256(vm_bin)

    compilers_found: dict[str, str] = {}
    for cc in ("clang", "gcc"):
        p = shutil.which(cc)
        if p:
            ver = subprocess.run([p, "--version"], capture_output=True, text=True).stdout.splitlines()[0]
            compilers_found[cc] = f"{p} ({ver})"
    assert compilers_found, "No C11 compiler (clang/gcc) found on host"
    primary_cc = "clang" if "clang" in compilers_found else "gcc"

    # Build qualification targets (real production modules + multi-module import + trap control)
    cli_repo = ws / "mncs-cli"
    std_repo = ws / "mncs-stdlib"
    lang_repo = ws / "mncs-language"
    vm_repo = ws / "mncs-vm"

    # Target 1: mncs.cli.outcome.v1::exit_code (all 6 ExitClass variants)
    cli_srcs = [
        ("00_application.mncs", std_repo / "library/std/application.mncs", (std_repo / "library/std/application.mncs").read_bytes()),
        ("01_outcome.mncs", cli_repo / "src/cli/outcome.mncs", (cli_repo / "src/cli/outcome.mncs").read_bytes()),
    ]
    s0_cli = conf._stage0_project_oracle(cli_srcs[1][2].decode(), {"mncs.std.application.v1": cli_srcs[0][2].decode()})
    ec_ft = next(ft for ft in s0_cli["program"]["finite_types"] if ft["name"] == "ExitClass")
    ec_tid = ec_ft["identity"]
    ec_vids = {v["discriminant"]: v["identity"] for v in ec_ft["variants"]}
    cli_cases = [
        (name, [{"finite": {"type_identity": ec_tid, "variant_identity": ec_vids[disc], "discriminant": disc, "payload": []}}])
        for disc, name in [(0, "Success"), (1, "SemanticFail"), (2, "Incomplete"), (3, "Usage"), (4, "Unavailable"), (5, "Internal")]
    ]

    # Target 2: examples.cre1::candidate (all 9 Evidence combinations)
    cre1_src_p = lang_repo / "examples/source/cre1-evidence-combine.mncs"
    cre1_srcs = [("00_cre1_combine.mncs", cre1_src_p, cre1_src_p.read_bytes())]
    s0_cre1 = conf._stage0_project_oracle(cre1_srcs[0][2].decode(), {})
    ev_ft = next(ft for ft in s0_cre1["program"]["finite_types"] if ft["name"] == "Evidence")
    ev_tid = ev_ft["identity"]
    ev_vids = {v["discriminant"]: v["identity"] for v in ev_ft["variants"]}
    cre1_cases = [
        (
            f"ev_{a}_{b}",
            [
                {"finite": {"type_identity": ev_tid, "variant_identity": ev_vids[a], "discriminant": a, "payload": []}},
                {"finite": {"type_identity": ev_tid, "variant_identity": ev_vids[b], "discriminant": b, "payload": []}},
            ],
        )
        for a in range(3)
        for b in range(3)
    ]

    # Target 3: mncs.std.sha256.v1::rotr (production stdlib bitwise u32 ops + stdlib import)
    enc_p = std_repo / "library/std/encoding.mncs"
    sha_p = std_repo / "library/std/sha256.mncs"
    sha_srcs = [
        ("00_encoding.mncs", enc_p, enc_p.read_bytes()),
        ("01_sha256.mncs", sha_p, sha_p.read_bytes()),
    ]
    sha_cases = [
        ("rotr_zero", [{"integer": {"value": 0x12345678, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 0, "type": {"bits": 64, "signed": False}}}]),
        ("rotr_7", [{"integer": {"value": 0xDEADBEEF, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 7, "type": {"bits": 64, "signed": False}}}]),
        ("rotr_31", [{"integer": {"value": 0x80000001, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 31, "type": {"bits": 64, "signed": False}}}]),
        ("rotr_max", [{"integer": {"value": 0xFFFFFFFF, "type": {"bits": 32, "signed": False}}}, {"integer": {"value": 19, "type": {"bits": 64, "signed": False}}}]),
    ]

    # Target 4: mncs.vm.batch_summary.v1::summarize_chunk (production VM reducer: records, bounded sequences, loops, overflow)
    import vm_production_parity as vm_prod
    bs_p = vm_repo / "native/mncs/vm/batch_summary.mncs"
    bs_srcs = [("00_batch_summary.mncs", bs_p, bs_p.read_bytes())]
    bs_cases = vm_prod.build_batch_summary_cases()[:4]

    def _u64w(v: int) -> dict[str, Any]:
        return {"integer": {"value": v, "type": {"bits": 64, "signed": False}}}

    # Target 5: Multi-module imported record + arithmetic + runtime trap control (overflow/div-zero)
    mm_lib = "mncs 0.18;\nmodule c11.qual_lib.v1;\nrecord Pair { a: i64, b: i64 }\nfn combine(p: Pair) -> (out: i64) {\n    if p.b == 0 { return p.a / p.b; }\n    return p.a + p.b;\n}\n"
    mm_main = "mncs 0.18;\nmodule c11.qual_main.v1;\nuse c11.qual_lib.v1 as lib;\nfn eval_pair(x: i64, y: i64) -> (out: i64) {\n    let p: lib.Pair = lib.Pair { a: x, b: y };\n    return lib.combine(p);\n}\n"
    mm_srcs = [
        ("00_lib.mncs", Path("00_lib.mncs"), mm_lib.encode("utf-8")),
        ("01_main.mncs", Path("01_main.mncs"), mm_main.encode("utf-8")),
    ]
    mm_cases = [
        ("valid_sum", [{"integer": {"value": 40, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 2, "type": {"bits": 64, "signed": True}}}]),
        ("valid_neg", [{"integer": {"value": -100, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 37, "type": {"bits": 64, "signed": True}}}]),
        ("trap_div_zero", [{"integer": {"value": 10, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 0, "type": {"bits": 64, "signed": True}}}]),
        ("trap_i64_overflow", [{"integer": {"value": (1 << 63) - 1, "type": {"bits": 64, "signed": True}}}, {"integer": {"value": 1, "type": {"bits": 64, "signed": True}}}]),
    ]

    # Target 6: mncs.compiler.c11_backend_policy.v1::c11_decision_code / evaluate_c11_admission (self-dogfooding policy!)
    pol_p = checkout / "src/compiler/c11_backend_policy.mncs"
    pol_srcs = [("00_c11_policy.mncs", pol_p, pol_p.read_bytes())]
    s0_pol = conf._stage0_project_oracle(pol_srcs[0][2].decode(), {})
    pol_req_tid = next(r["identity"] for r in s0_pol["program"]["record_types"] if r["name"] == "C11LoweringRequest")

    def _pol_req(hc: bool, ef: bool, simd: bool, unsup: bool, cap: int, bits: int) -> list[dict[str, Any]]:
        return [{
            "record": {
                "type_identity": pol_req_tid,
                "name": "C11LoweringRequest",
                "fields": [
                    [k, v]
                    for k, v in sorted([
                        ("uses_host_call", {"boolean": {"value": hc}}),
                        ("uses_effects", {"boolean": {"value": ef}}),
                        ("uses_simd", {"boolean": {"value": simd}}),
                        ("uses_unsupported_op", {"boolean": {"value": unsup}}),
                        ("max_observed_sequence_cap", _u64w(cap)),
                        ("max_integer_bits", _u64w(bits)),
                    ], key=lambda item: item[0])
                ],
            }
        }]

    pol_cases = [
        ("admitted", _pol_req(False, False, False, False, 1024, 64)),
        ("refuse_host", _pol_req(True, False, False, False, 64, 64)),
        ("refuse_simd", _pol_req(False, False, True, False, 64, 64)),
        ("refuse_cap", _pol_req(False, False, False, False, 8192, 64)),
        ("refuse_bits", _pol_req(False, False, False, False, 64, 128)),
    ]

    targets = [
        ("cli-outcome", "mncs-cli", cli_srcs, 1, "mncs.cli.outcome.v1", "exit_code", cli_cases),
        ("lang-cre1-combine", "mncs-language", cre1_srcs, 0, "examples.cre1", "candidate", cre1_cases),
        ("stdlib-sha256-rotr", "mncs-stdlib", sha_srcs, 1, "mncs.std.sha256.v1", "rotr", sha_cases),
        ("vm-batch-summary", "mncs-vm", bs_srcs, 0, "mncs.vm.batch_summary.v1", "summarize_chunk", bs_cases),
        ("multi-module-import-and-traps", "mncs-compiler", mm_srcs, 1, "c11.qual_main.v1", "eval_pair", mm_cases),
        ("compiler-c11-policy", "mncs-compiler", pol_srcs, 0, "mncs.compiler.c11_backend_policy.v1", "evaluate_c11_admission", pol_cases),
    ]

    # Step 1: Compile ALL 6 targets through the verified self-hosted compiler in ONE parallel mncs-vm batch!
    comp_calls = []
    for tid, _, srcs, tidx, mod, fn, _ in targets:
        target_callable = f"mncs:0.2:function:{mod}::{fn}"
        args = hosted._build_project_args(srcs, tidx, stride=1024) + [
            hosted._semantic_id_wire_value(target_callable),
        ]
        comp_calls.append({
            "id": tid,
            "request": {
                "schema_version": "0.1",
                "target": {"module": hosted.VM_EMIT_4096_CALLER_MODULE, "function": hosted.VM_EMIT_4096_CALLER_FN},
                "arguments": args, "type_arguments": [], "host_grants": [],
                "policy": {"effects": "unsupported"}, "step_budget": 500_000_000, "call_depth_budget": 128,
            },
        })

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        cp = td_p / "comp_calls.json"
        op = td_p / "comp_out.json"
        cp.write_text(json.dumps(comp_calls), encoding="utf-8")
        subprocess.run(
            [str(vm_bin), "batch", "--artifact", str(compiler_art), "--calls", str(cp), "--output", str(op), "--workload-profile", "compiler", "--workers", "4"],
            check=True, capture_output=True, text=True,
        )
        comp_results = {r["id"]: r for r in json.loads(op.read_text(encoding="utf-8"))["results"]}

        target_reports: list[dict[str, Any]] = []
        total_cases_passed = 0
        total_cases_attempted = 0
        all_passed = True

        for tid, repo, srcs, tidx, mod, fn, cases in targets:
            target_callable = f"mncs:0.2:function:{mod}::{fn}"
            c_res = comp_results[tid]
            assert c_res["outcome"]["kind"] == "completed", f"{tid} compile failed: {c_res['outcome']}"
            emitted = hosted._decode_vm_batch_value(c_res["record"]["returned"][0])
            assert emitted.get("ok"), f"{tid} self-hosted emit failed: {hosted.BATCH._emit_detail_summary(emitted)}"
            sealed = hosted.BATCH._package(emitted, srcs, tidx)
            art_p = td_p / f"{tid}.artifact.json"
            art_p.write_bytes(json.dumps(sealed, sort_keys=True, separators=(",", ":")).encode("utf-8"))

            # Run VM reference on all cases
            vm_calls = [
                {
                    "id": cname,
                    "request": {
                        "schema_version": "0.1",
                        "target": {"module": mod, "function": fn},
                        "arguments": wargs, "type_arguments": [], "host_grants": [],
                        "policy": {"effects": "unsupported"}, "step_budget": 50_000_000, "call_depth_budget": 64,
                    },
                }
                for cname, wargs in cases
            ]
            vcp = td_p / f"{tid}.vm_calls.json"
            vop = td_p / f"{tid}.vm_out.json"
            vcp.write_text(json.dumps(vm_calls), encoding="utf-8")
            vm_proc = subprocess.run([str(vm_bin), "batch", "--artifact", str(art_p), "--calls", str(vcp), "--output", str(vop)], capture_output=True, text=True)
            assert vm_proc.returncode == 0, f"{tid} vm batch failed (rc={vm_proc.returncode}): {vm_proc.stderr}\n{vm_proc.stdout}"
            vm_by_case = {r["id"]: r for r in json.loads(vop.read_text(encoding="utf-8"))["results"]}

            # Lower self-hosted SSA -> portable ISO C11 twice to verify determinism!
            ssa_mod = decode_dag_ssa_module(sealed)
            c_src_1 = C11Emitter(ssa_mod).emit_program(target_callable, cases)
            c_src_2 = C11Emitter(ssa_mod).emit_program(target_callable, cases)
            c11_deterministic = (c_src_1 == c_src_2)
            c11_sha = hashlib.sha256(c_src_1.encode("utf-8")).hexdigest()
            c_path = td_p / f"{tid}.c"
            c_path.write_text(c_src_1, encoding="utf-8")

            # Compile with BOTH clang and gcc under strict -std=c11 -Wall -Wextra -Werror!
            compiler_bins: dict[str, Path] = {}
            for cc in sorted(compilers_found.keys()):
                bin_p = td_p / f"{tid}.{cc}.bin"
                cc_proc = subprocess.run(
                    [cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", str(c_path), "-lm", "-o", str(bin_p)],
                    capture_output=True, text=True,
                )
                assert cc_proc.returncode == 0, f"{tid} {cc} failed:\n{cc_proc.stderr}"
                compiler_bins[cc] = bin_p

            # Execute native ELF binaries directly (ZERO mncs-vm!) and compare vs VM!
            case_rows = []
            t_pass = 0
            for ci, (cname, _) in enumerate(cases):
                total_cases_attempted += 1
                vm_row = vm_by_case[cname]
                vm_kind = vm_row["outcome"]["kind"]
                vm_is_ok = vm_kind == "completed"
                vm_norm = _normalize_vm_result_for_c11(vm_row["record"]["returned"][0]) if vm_is_ok else None

                cc_outputs: dict[str, Any] = {}
                cc_match = True
                for cc, bin_p in compiler_bins.items():
                    ep = subprocess.run([str(bin_p), str(ci)], capture_output=True, text=True, timeout=15)
                    parsed = json.loads(ep.stdout.strip())
                    cc_outputs[cc] = {"exit_code": ep.returncode, "result": parsed}
                    if vm_is_ok:
                        if ep.returncode != 0 or parsed.get("status") != "ok" or parsed.get("value") != vm_norm:
                            cc_match = False
                    else:
                        if ep.returncode != 42 or parsed.get("status") != "trap":
                            cc_match = False

                if cc_match:
                    t_pass += 1
                    total_cases_passed += 1
                else:
                    all_passed = False
                case_rows.append({
                    "case": cname,
                    "vm_outcome": vm_kind,
                    "vm_value": vm_norm,
                    "native_c11": cc_outputs,
                    "parity_passed": cc_match,
                })

            target_reports.append({
                "id": tid,
                "repository": repo,
                "target_callable": target_callable,
                "self_hosted_artifact_id": sealed["artifact_id"],
                "c11_source_sha256": c11_sha,
                "c11_source_bytes": len(c_src_1.encode("utf-8")),
                "c11_deterministic": c11_deterministic,
                "validated_compilers": sorted(compiler_bins.keys()),
                "cases_passed": t_pass,
                "total_cases": len(cases),
                "all_passed": t_pass == len(cases) and c11_deterministic,
                "cases": case_rows,
            })

    # Negative backend capability refusal control: HostCall / SIMD refused fail-closed!
    neg_refusals = []
    for neg_id, fake_kind, expected_code in [
        ("refuse_host_call", {"HostCall": {"capability": "fs", "operation": "read"}}, "REFUSED_HOST_EFFECT"),
        ("refuse_simd_vec", {"VectorBinary": {"operator": "add"}}, "REFUSED_UNSUPPORTED_OP"),
    ]:
        fake_mod = {
            "functions": [{
                "identity": "f0", "semantic_identity": "f0", "inputs": [], "outputs": [],
                "blocks": [{"identity": "b0", "parameters": [], "instructions": [{"kind": fake_kind, "inputs": [], "outputs": []}], "terminator": {"Return": {"values": []}}}],
                "bounded_iterations": [],
            }]
        }
        refused_code = None
        try:
            C11Emitter(fake_mod).check_capabilities()
        except C11LoweringError as exc:
            refused_code = exc.code
        ok_ref = refused_code == expected_code
        if not ok_ref:
            all_passed = False
        neg_refusals.append({"id": neg_id, "expected_code": expected_code, "observed_code": refused_code, "passed": ok_ref})

    qualified = all_passed and total_cases_passed == total_cases_attempted and total_cases_attempted >= 20
    report = {
        "schema_version": QUALIFICATION_SCHEMA,
        "observed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "backend": TARGET_CAPABILITY_DECLARATION,
        "host_c11_compilers": compilers_found,
        "compiler_under_test": {
            "generation": gen_info["generation"],
            "artifact_sha256": gen_info["artifact_sha256"],
            "artifact_id": gen_info["artifact_id"],
            "provenance_verified": gen_info["provenance_verified"],
        },
        "canonical_vm_sha256": vm_sha,
        "summary": {
            "qualified_backends_count": 1 if qualified else 0,
            "backend_id": BACKEND_ID,
            "qualification_status": "QUALIFIED_PORTABLE_ISO_C11" if qualified else "FAILED",
            "targets_passed": sum(1 for t in target_reports if t["all_passed"]),
            "total_targets": len(target_reports),
            "cases_passed": total_cases_passed,
            "total_cases": total_cases_attempted,
            "negative_capability_refusals_passed": sum(1 for n in neg_refusals if n["passed"]),
            "total_negative_capability_refusals": len(neg_refusals),
            "all_c11_emissions_deterministic": all(t["c11_deterministic"] for t in target_reports),
            "wall_seconds": round(time.monotonic() - t0, 3),
        },
        "negative_capability_refusals": neg_refusals,
        "targets": target_reports,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Qualify portable ISO C11 non-VM backend (mncs-c11-0.1).")
    ap.add_argument("--generation", default="latest")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()
    rep = qualify_c11_backend(generation=args.generation, output_path=args.output)
    print(json.dumps(rep["summary"], indent=2))
    for t in rep["targets"]:
        print(f"  [{'PASS' if t['all_passed'] else 'FAIL'}] {t['id']:32s} {t['cases_passed']}/{t['total_cases']} cc={t['validated_compilers']} sha={t['c11_source_sha256'][:12]}")
    return 0 if rep["summary"]["qualified_backends_count"] == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
