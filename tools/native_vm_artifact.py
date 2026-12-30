#!/usr/bin/env python3
"""Transport codec and canonical `mncs.vm.artifact/1` packager for the native
MNCS emitter (`mncs.compiler.vm_emit.v1`).

Responsibility boundary (kept explicit in every emitted artifact's provenance):
- Executable program lowering (functions, blocks, parameters, VM opcodes,
  resolved operand/conversion types, literal values, terminators, callable
  identities, and verification/support gating):
      owned 100% by MNCS (`mncs.compiler.vm_emit.v1` consuming native verified
      Value SSA from `mncs.compiler.ssa.v1`).
- Transport DAG encoding (`mncs-vm-artifact-codec` wire graph) and content
  SHA-256 sealing (`ssa_module_identity`, `artifact_id`):
      performed here without re-lowering or invoking Stage-0 SSA.
- Independent admission and execution:
      performed by `mncs-vm` in a fresh process.
"""

from collections import namedtuple
from contextvars import ContextVar
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct

ARTIFACT_SCHEMA_VERSION = "mncs.vm.artifact/1"
# The MNCS catalogue must be available before the compiler can package
# itself. Pin the generated projection, including the C11 operator tokens.
SCALAR_CATALOGUE = Path(__file__).resolve().parents[1] / "bootstrap/scalar_ops.json"
SCALAR_SHA256 = "7ecfbb6072f3c5c4bd101b09e55c135ebeaff1f0d57b006e6d019fbaf3cf739f"


@lru_cache(maxsize=1)
def scalar_catalogue():
    raw = SCALAR_CATALOGUE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SCALAR_SHA256:
        raise ValueError("scalar catalogue digest mismatch")
    data = json.loads(raw)
    source = SCALAR_CATALOGUE.parents[1] / "src/compiler/scalar_ops.mncs"
    if hashlib.sha256(source.read_bytes()).hexdigest() != data["source_sha256"]:
        raise ValueError("stale scalar catalogue")
    return {row["tag"]: (row["field"], frozenset(op["name"] for op in row["ops"]))
            for row in data["families"] if row["statement"]}


class _WireItems(list):
    """Private reverse-order spine assembled by the bottom-up JSON decoder."""
    __slots__ = ()


def flist(node):
    """Flatten a decoded MNCS linked-list finite value."""
    out = []
    cur = node
    while isinstance(cur, dict) and "$v" in cur:
        payload = cur.get("$p") or {}
        if "head" not in payload:
            break
        out.append(payload["head"])
        cur = payload["tail"]
    if isinstance(cur, _WireItems):
        out.extend(reversed(cur))
    return out


def _semantic_id_str(ident):
    assert ident["valid"], f"invalid SemanticIdentity: {ident}"
    return bytes(ident["bytes"][:ident["len"]]).decode("utf-8")


def _decode_long_identity_map(vm_emit_result):
    mapping = {}
    for entry in flist(vm_emit_result.get("long_identities")):
        key = _semantic_id_str(entry["key"])
        buf = bytearray()
        for chunk in flist(entry["chunks"]):
            clen = int(chunk["len"])
            buf.extend(int(b) for b in chunk["bytes"][:clen])
        assert len(buf) == int(entry["full_len"]), (
            f"long identity byte length mismatch for {key}: {len(buf)} != {entry['full_len']}"
        )
        mapping[key] = bytes(buf).decode("utf-8")
    return mapping


def _resolve_semantic_id_str(ident, long_identities=None):
    raw = _semantic_id_str(ident)
    if long_identities and raw in long_identities:
        return long_identities[raw]
    return raw


def _is_identity_ref_none(ref):
    return isinstance(ref, dict) and (
        ref.get("$v") in (0, "VINone") or ref.get("_variant") == "VINone"
    )


def _identity_ref_str(ref, by_index=None, long_identities=None):
    if isinstance(ref, dict) and "$v" in ref:
        disc = ref["$v"]
        p = ref.get("$p") or {}
        if disc in (0, "VINone"):
            raise ValueError(f"unexpected VINone identity reference: {ref}")
        if disc in (1, "VISome"):
            return _resolve_semantic_id_str(p["value"], long_identities)
        if disc in (2, "VIIndex"):
            idx = int(p["index"])
            if by_index is None or idx not in by_index:
                raise ValueError(f"unresolved VIIndex({idx}) in schema table")
            return by_index[idx]
        raise ValueError(f"unsupported VmIdentityRef discriminant: {disc}")
    return _resolve_semantic_id_str(ref, long_identities)


_TYPE = struct.Struct("<QQQQQ?Q?")
_REQUEST = struct.Struct("<QQQ?Q")


def _wire_type(ty):
    kind = ty.get("kind", 0)
    if kind == 3 and ("bits" not in ty or "signed" not in ty):
        raise ValueError("incomplete integer VmType")
    return _TYPE.pack(ty.get("bits", 64 if kind == 10 else 0),
                       ty.get("inner_bound_kind", 0), ty.get("inner_bound_value", 0),
                       kind, ty.get("bound_kind", 0), ty.get("signed", False),
                       ty.get("bound_value", 0), ty.get("valid", False))


_bootstrap_plans = ContextVar("bootstrap_plans", default=None)


def _encoding(request):
    plans = _bootstrap_plans.get()
    if plans is None:
        return _live_encoding(request)
    try:
        return plans["artifact_type"][request]
    except KeyError:
        raise ValueError("unrecognized bootstrap type request") from None


@lru_cache(maxsize=4096)
def _live_encoding(request):
    # Only immutable wire bytes cross artifact boundaries. Bind schema
    # indexes after each lookup, including when both operands are nominal.
    from bootstrap_gen9 import run_tool

    result = run_tool("artifact_type", request)
    error = result["error"]
    if error:
        message = {
            1: "unsupported VmType kind", 2: "sequence bound must be > 0",
            3: "unsupported sequence bound_kind", 4: "unsupported sequence element bits",
            5: "type encoding exceeded its buffer", 6: "invalid VmType",
            7: "expected sequence VmType", 8: "ViewConstruct must produce UpTo view",
            9: "invalid compact sequence operand run", 10: "sequence operand count mismatch",
            11: "SequenceConstruct length outside result bound",
            12: "sequence update requires exact destination", 13: "unsupported VmInstruction opcode",
            14: "invalid structured read wire", 15: "projection requires exactly one field",
            16: "unsupported SSA structure or variant",
            17: "invalid scalar operation or intent", 18: "expected integer VmType",
        }[error]
        if error in (2, 6, 7, 8, 11, 12, 15, 18):
            raise AssertionError(message)
        raise ValueError(message)
    return bytes(result["data"]), result["source_slot"], result["result_slot"], result["copies"]


def _shape(ty):
    return _encoding(bytes(_REQUEST.size + _TYPE.size) + _wire_type(ty))


def _seq_bound(vm_ty):
    shape = json.loads(_shape(vm_ty)[0])
    if not isinstance(shape, dict) or "sequence" not in shape:
        raise AssertionError(f"expected sequence VmType: {vm_ty}")
    return shape["sequence"]["bound"]


def _bind(encoding, src, dst, record_names, finite_names, rec_by_index, fin_by_index):
    raw, source_slot, result_slot, _ = encoding
    if not (source_slot or result_slot):
        return json.loads(raw)
    bindings = []
    for nominal, vm_ty in ((source_slot, src), (result_slot, dst)):
        if not nominal:
            continue
        tag, names, indexes = {5: ("record", record_names, rec_by_index),
                               7: ("finite", finite_names, fin_by_index)}[nominal]
        identity = _identity_ref_str(vm_ty["nominal_identity"], indexes)
        if names and identity in names:
            name = names[identity]
        else:
            prefix = f"mncs:0.2:{tag}-type:"
            fields = identity[len(prefix):].split("::", 2)
            if not identity.startswith(prefix) or len(fields) < 2 or not fields[1]:
                raise ValueError(f"cannot determine {tag} short name for {identity!r}")
            name = fields[1]
        bindings.append(dict(identity=identity, name=name))
    return _bind_slots(raw, b"{}", bindings)


def _bind_slots(raw, marker, bindings):
    # Insert references only into trusted templates. Bound values can
    # contain literal slot syntax or other reference-shaped strings.
    pieces = raw.split(marker)
    if len(pieces) != len(bindings) + 1:
        raise ValueError("invalid artifact slot count")
    template = bytearray(pieces[0])
    for i, suffix in enumerate(pieces[1:]):
        template.extend(f'"${i}"'.encode())
        template.extend(suffix)
    return _bind_structure(json.loads(template), {str(i): v for i, v in enumerate(bindings)}, None, ())


def _body_type(vm_ty, record_names=None, finite_names=None, rec_by_index=None, fin_by_index=None):
    return _bind(_shape(vm_ty), None, vm_ty, record_names, finite_names, rec_by_index, fin_by_index)


_bootstrap_specializations = ContextVar("bootstrap_specializations", default=None)


def _specialization(values):
    rows = _bootstrap_specializations.get()
    if rows is None:
        return _live_specialization(values)
    try:
        return rows[values]
    except KeyError:
        raise ValueError("unrecognized bootstrap specialization") from None


@lru_cache(maxsize=1024)
def _live_specialization(values):
    # A tuple is shared by declarations and call sites. Cache immutable
    # results only, so a caller cannot change another artifact's spellings.
    from bootstrap_gen9 import run_tool

    if len(values) > 64:
        raise ValueError("too many specialization arguments")
    record = struct.pack(f"<{len(values) + 1}Q", len(values), *values)
    result = run_tool("specialization", record)
    return (bytes(result["suffix"]).decode("ascii"), bytes(result["canonical"]).decode("ascii"),
            tuple(bytes(row).decode("ascii") for row in result["spellings"]))


def _specialized_fn_name(base_name, nat_args):
    if not nat_args:
        return base_name, None, None
    suffix, canonical, spellings = _specialization(tuple(arg["value"] for arg in nat_args))
    return base_name + suffix, canonical, list(spellings)


_Scope = namedtuple("_Scope", "owner")
_Symbol = namedtuple("_Symbol", "owner kind first second name")


def _render_symbols(requests):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence, u64

    payload = bytearray(u64(len(requests)))
    for owner, kind, first, second, name in requests:
        payload.extend(struct.pack("<QQ", first, kind))
        payload.extend(sequence(name.encode()))
        payload.extend(sequence(owner.encode()))
        payload.extend(u64(second))
    rows = run_tool("artifact_symbol", payload)
    if len(rows) != len(requests) or any(not row["text"] for row in rows):
        raise ValueError("invalid native SSA symbol batch")
    return [bytes(row["text"]).decode() for row in rows]


def _symbol(scope, kind, first=0, second=0, name=""):
    if isinstance(scope, _Scope):
        return _Symbol(scope.owner, kind, first, second, name)
    return _render_symbols([_Symbol(scope, kind, first, second, name)])[0]


def _bind_symbols(tree):
    # Retain only one page of distinct requests and their destination slots.
    pending = {}

    def flush():
        if pending:
            for slots, text in zip(pending.values(), _render_symbols(pending), strict=True):
                for container, key in slots:
                    container[key] = text
            pending.clear()

    def visit(container):
        for key, value in (container.items() if isinstance(container, dict) else enumerate(container)):
            if isinstance(value, _Symbol):
                pending.setdefault(value, []).append((container, key))
                if len(pending) == 1024:
                    flush()
            elif isinstance(value, (dict, list)):
                visit(value)

    visit(tree)
    flush()


def _ssa_val_id(scope, val_id):
    return _symbol(scope, 0, val_id)


def _ssa_blk_id(scope, blk_id):
    return _symbol(scope, 1, blk_id)


def _ssa_inst_id(scope, blk_id, inst_id):
    return _symbol(scope, 2, blk_id, inst_id)


def _named_instruction(opcode, *bindings, code=0, fields=0, operands=0, dst=None):
    header = _REQUEST.pack(opcode, code, fields, False, operands)
    raw = _encoding(header + bytes(_TYPE.size) + _wire_type(dst or {}))[0]
    return _bind_slots(raw, b"null", bindings)


_Plan = namedtuple("_Plan", "route table result_type code immediate boolean names slots fields")


_PLAN_REQUEST = struct.Struct("<Q?Q?Q?Q")


def _instruction_plan(opcode, resolve=False, names=0, schema=False, width=0,
                      variant=False, index=0, capability=b""):
    from gen9 import sequence

    request = _PLAN_REQUEST.pack(opcode, resolve, names, schema, width, variant, index) + sequence(capability)
    plans = _bootstrap_plans.get()
    if plans is None or plans["artifact_instruction"] is None:
        return _live_instruction_plan(request)
    try:
        return plans["artifact_instruction"][request]
    except KeyError:
        raise ValueError("unrecognized bootstrap instruction request") from None


@lru_cache(maxsize=4096)
def _live_instruction_plan(request):
    from bootstrap_gen9 import run_tool

    opcode = struct.unpack_from("<Q", request)[0]
    row = run_tool("artifact_instruction", request)
    error = row.pop("error")
    if error == 5:
        raise AssertionError("projection requires exactly one field")
    if error:
        raise ValueError({
            1: f"unsupported VmInstruction opcode: {opcode}",
            2: "invalid structured read wire",
            3: "invalid structured read capability",
            4: "record field index outside schema",
            6: "missing finite variant identity",
        }[error])
    row["slots"] = tuple(row["slots"])
    return _Plan(**row)


def _nominal_instruction(inst, route, rec_by_index, fin_by_index, records, finites):
    ty = inst["ty" if route.result_type else "from_ty"]
    indexes = {5: rec_by_index, 7: fin_by_index}[route.table]
    identity = _identity_ref_str(ty["nominal_identity"], indexes)
    fields = flist(inst["field_names"]) if route.names else []
    code = int(inst.get("op_code", 0))
    ref = inst.get("callee_identity")
    explicit = ref is not None and not _is_identity_ref_none(ref)
    variant = None
    if route.table == 5:
        schema = (records or {}).get(identity)
    else:
        variants = (finites or {}).get(identity)
        try:
            variant, schema = variants[code] if variants is not None else (None, None)
        except (KeyError, IndexError) as exc:
            raise ValueError(f"unknown finite discriminant {code}") from exc
    plan = _instruction_plan(inst["opcode"], True, len(fields), schema is not None,
                             len(schema or ()), explicit, 0 if route.code else code)
    slots = []
    for slot in plan.slots:
        if slot == 1:
            slots.append(identity)
        elif slot == 2:
            slots.append(_identity_ref_str(ref))
        elif slot == 3:
            slots.append(variant)
        elif slot == 4:
            slots.append([_semantic_id_str(field) for field in fields])
        elif slot == 5:
            slots.append(list(schema))
        elif slot == 6:
            slots.append(_semantic_id_str(fields[0]))
        elif slot == 7:
            slots.append(schema[code])
        else:
            raise ValueError("unknown native instruction slot")
    return _named_instruction(inst["opcode"], *slots, code=code if route.code else 0, fields=plan.fields)


def _vm_inst_kind(
    inst,
    record_names=None,
    finite_names=None,
    rec_by_index=None,
    fin_by_index=None,
    rec_fields_by_id=None,
    fin_variants_by_id=None,
    operands=None,
    declarations=None,
):
    opcode = inst["opcode"]
    route = _instruction_plan(opcode)
    if route.route == 1:
        src, dst = inst.get("from_ty", {}), inst.get("ty", {})
        count = len(operands) if operands is not None else len(flist(inst.get("inputs")))
        value = inst["imm_u64"] if route.immediate else 0
        header = _REQUEST.pack(opcode, inst["op_code"] if route.code else 0, value,
                               inst["imm_bool"] if route.boolean else False, count)
        encoding = _encoding(header + _wire_type(src) + _wire_type(dst))
        kind = _bind(encoding, src, dst, record_names, finite_names, rec_by_index, fin_by_index)
        if operands is not None:
            operands *= encoding[3]
        return kind
    if route.route == 4:
        names = flist(inst["field_names"])
        if names and not names[0]["valid"]:
            raise ValueError("invalid structured read wire")
        name = _semantic_id_str(names[0]) if names else ""
        plan = _instruction_plan(opcode, True, len(names), capability=name.encode())
        return _named_instruction(opcode, name, code=inst["op_code"], fields=plan.fields,
                                  operands=len(flist(inst["inputs"])), dst=inst["ty"])
    if route.route == 3:
        base_sem_id = _identity_ref_str(inst["callee_identity"])
        callee_nats = flist(inst.get("callee_nat_args"))
        if callee_nats:
            suffix, _, _ = _specialized_fn_name("", callee_nats)
            names = (declarations or {}).get((base_sem_id, suffix))
            callee_sem_id = (names or _callable_names(base_sem_id, suffix)).semantic
        else:
            callee_sem_id = base_sem_id
        grants = flist(inst.get("field_names"))
        if grants and not grants[0].get("valid"):
            raise ValueError("invalid call capability binding")
        grant = _semantic_id_str(grants[0]) if grants else ""
        plan = _instruction_plan(opcode, True, len(grants), capability=grant.encode())
        bindings = (callee_sem_id, grant) if plan.fields else (callee_sem_id,)
        return _named_instruction(opcode, *bindings, fields=plan.fields)
    if route.route == 5:
        return _nominal_instruction(inst, route, rec_by_index, fin_by_index,
                                    rec_fields_by_id, fin_variants_by_id)
    if route.route != 2:
        raise ValueError("unknown native instruction route")
    # Scalar instructions carry the arithmetic intent in the value slot.
    # The native encoder selects the family and validates its discriminants.
    header = _REQUEST.pack(opcode, inst.get("op_code", 0), inst.get("intent", 0), False, 0)
    request = header + _wire_type(inst.get("from_ty", {})) + bytes(_TYPE.size)
    return json.loads(_encoding(request)[0])


@lru_cache(maxsize=32)
def _layout(code, variant, flag):
    if not isinstance(variant, int) or not 0 <= variant < 2**64:
        raise ValueError(f"invalid SSA variant: {variant!r}")
    request = _REQUEST.pack(0, code, variant, flag, 0) + bytes(2 * _TYPE.size)
    return _encoding(request)[0]


def _structure(code, fields, *, variant=0, flag=False, owner=None, schema=()):
    # Parse a fresh tree for every binding. Never traverse substituted
    # values, which can themselves contain reference-like strings.
    return _bind_structure(json.loads(_layout(code, variant, flag)), fields, owner, schema)


def _bind_structure(item, fields, owner, schema):
    if isinstance(item, dict):
        for key, child in item.items():
            item[key] = _bind_structure(child, fields, owner, schema)
    elif isinstance(item, list):
        return [_bind_structure(child, fields, owner, schema) for child in item]
    elif isinstance(item, str) and item.startswith("$"):
        kind, sep, key = item[1:].partition(":")
        if not sep:
            return fields[kind]
        value = fields[key]
        if kind == "v":
            return _ssa_val_id(owner, value)
        if kind == "b":
            return _ssa_blk_id(owner, value)
        if kind in ("vs", "bs"):
            make_id = _ssa_val_id if kind == "vs" else _ssa_blk_id
            return [make_id(owner, row["value"]) for row in flist(value)]
        if kind == "iter":
            return _symbol(owner, 3, value)
        if kind == "int":
            return int(value)
        if kind == "bound":
            return _seq_bound(value)
        if kind == "type":
            return _body_type(value, *schema)
        raise ValueError(f"unknown SSA reference: {kind}")
    return item


_layout_pages = ContextVar("bootstrap_layout_pages", default=None)


def _artifact_layout(section, first, second):
    # Temporary layouts must neither populate nor read the live helper cache.
    pages = _layout_pages.get()
    if pages is None:
        return _live_layout(section, first, second)
    request = struct.pack("<Q??", section, first, second)
    if request.hex() not in pages:
        raise ValueError("unrecognized bootstrap layout request")
    return pages[request.hex()].encode("ascii")


@lru_cache(maxsize=32)
def _live_layout(section, first, second):
    from bootstrap_gen9 import run_tool

    raw = bytes(run_tool("artifact_layout", struct.pack("<Q??", section, first, second)))
    if not raw:
        raise ValueError(f"invalid artifact layout section {section}")
    return raw


def _fragment(section, fields, first=False, second=False):
    template = json.loads(_artifact_layout(section, first, second))
    return _bind_structure(template, fields, None, ())


def _vm_bounded_iterations(fn_ssa_id, raw_iters, record_names=None, finite_names=None, rec_by_index=None, fin_by_index=None):
    schema = record_names, finite_names, rec_by_index, fin_by_index
    return [_structure(2, it, variant=int(it["domain_kind"]), owner=fn_ssa_id, schema=schema)
            for it in raw_iters]


def _vm_terminator(fn_ssa_id, term):
    disc = term["$v"]
    if isinstance(disc, str):
        disc = ("VmReturn", "VmBranch", "VmCondBranch", "VmFailure").index(disc)
    return _structure(1, term["$p"], variant=disc, owner=fn_ssa_id)


def _dag_classes(rows, refs):
    _dag_level([pos for _, pos in rows], refs, lambda i: rows[i][0])


def _dag_level(positions, refs, key_at):
    """Keep only ordinals across pages. Keys depend on already completed lower levels."""
    from bootstrap_gen9 import run_tool
    from gen9 import u64, sequence

    # Reduce exceptional keys as fixed-size chunks before comparing their
    # vectors of representatives. Never truncate a string or a child list.
    if any(len(key_at(i)) > 4096 * 4096 for i in range(len(positions))):
        parts, spans = [], []
        for i, pos in enumerate(positions):
            key = key_at(i)
            start = len(parts)
            for offset in range(0, len(key), 4096):
                parts.append((key[offset:offset + 4096], len(parts)))
            spans.append((start, len(parts), pos))
        indices = [0] * len(parts)
        _dag_classes(parts, indices)
        rows = [(struct.pack(f"<{end-start}Q", *indices[start:end]), pos) for start, end, pos in spans]
        return _dag_classes(rows, refs)

    def encode(key):
        if len(key) <= 4096:
            return one + sequence(key)
        return u64((len(key) + 4095) // 4096) + b"".join(
            sequence(key[i:i + 4096]) for i in range(0, len(key), 4096))

    # Preserve source order within every spill. Depth-first processing
    # needs only a stack of pending buckets, even for long shared prefixes.
    from array import array
    one = u64(1)
    # Work in height-local ordinals. Absolute positions can be sparse.
    links = array("Q", [0]) * len(positions)
    if not positions:
        return
    pending = [(0, range(len(positions)))]
    while pending:
        depth, batch = pending.pop()
        spills = [array("Q") for _ in range(257)]
        occupancy = bytes(len(spills))
        for start in range(0, len(batch), 4096):
            page = batch[start:start + 4096]
            request = (u64(len(page)) + b"".join(encode(key_at(i)) for i in page)
                       + u64(depth) + u64(len(batch)) + u64(len(spills))
                       + occupancy)
            plan = run_tool("artifact_dag", request)
            occupancy = bytes(plan["occupancy"])
            representatives = (ref for block in plan["blocks"] for ref in block["rows"])
            for ordinal, ref in zip(page, representatives, strict=True):
                links[ordinal] = page[ref]
            for block in plan["blocks"]:
                for slot, index in zip(block["buckets"], block["positions"], strict=True):
                    spills[slot].append(page[index])
        pending.extend((plan["depth"], spills[slot]) for slot in plan["scheduled"])
    if len(positions) > 4096:
        for _ in _dag_pages(links, canonical=True):
            pass
    for pos, ordinal in zip(positions, links):
        refs[pos] = positions[ordinal]


def _dag_pages(refs, *, canonical):
    """Bind prior-page results, then publish each native block in order."""
    from array import array
    from bootstrap_gen9 import run_tool

    count = 0
    for base in range(0, len(refs), 4096):
        page = refs[base:base + 4096]
        external = [refs[r] if r < base else r for r in page]
        result = run_tool("artifact_compact", struct.pack(
            f"<{3 + len(page)}Q?", base, base if canonical else count, len(page), *external, canonical))
        if not result["ok"]:
            raise ValueError("invalid DAG representative page")
        count = result["count"]
        for index, block in enumerate(result["blocks"]):
            offset = base + 64 * index
            if offset >= len(refs):
                break
            size = min(64, len(refs) - offset)
            refs[offset:offset + size] = array("Q", block["ids"][:size])
            yield offset, block["keep"]


def _dag_compact(refs):
    """Stream retained positions in wire order."""
    for offset, bits in _dag_pages(refs, canonical=False):
        while bits:
            yield offset + (bits & -bits).bit_length() - 1
            bits &= bits - 1


def _order_key(key):
    """Frame text, unsigned discriminants and generic specialization fields."""
    from gen9 import sequence, u64

    def group(parts):
        return u64(len(parts)) + b"".join(map(sequence, parts))

    def encode(text):
        return text.encode("utf-8", "surrogatepass")

    if isinstance(key, int):
        return u64(0) + u64(key) + u64(0) * 2
    if isinstance(key, tuple):
        module, name, args, canonical, function = key
        return (group(tuple(map(encode, args))) + u64(0) + group([encode(module), encode(name)])
                + group([encode(canonical), encode(function)]))
    if isinstance(key, bytes):
        return u64(0) * 2 + group([key]) + u64(0)
    if not isinstance(key, str):
        raise TypeError("artifact keys must be strings")
    data = encode(key)
    return (u64(0) * 2 + group([data[i:i + 4096] for i in range(0, len(data), 4096)])
            + u64(0))


def _permutation(keys):
    """Supply sorted run windows and follow the native consumption counts."""
    from bootstrap_gen9 import run_tool
    from gen9 import u64

    if len(keys) < 2:
        return list(range(len(keys)))
    # A key exceeding the native chunk table is represented by a vector
    # of fixed-width ranks. Compute ranks over all keys in the same call.
    if any(isinstance(k, str) and len(k) > 4096 * 1024 for k in keys):
        parts = []
        for name in keys:
            raw = name.encode("utf-8", "surrogatepass")
            parts.append([raw[i:i + 4096] for i in range(0, len(raw), 4096)])
        unique = list(dict.fromkeys(chunk for row in parts for chunk in row))
        ranks = {unique[i]: rank.to_bytes(8, "big") for rank, i in enumerate(_permutation(unique))}
        return _permutation([b"".join(map(ranks.__getitem__, row)).decode("latin1") for row in parts])
    wire = list(map(_order_key, keys))

    def order(page, split=0):
        request = u64(len(page)) + b"".join(wire[i] for i in page) + u64(split)
        plan = run_tool("artifact_order", request)
        ids = [page[i] for i in plan["ids"]]
        if not ids or len(ids) != plan["left"] + plan["right"]:
            raise ValueError("invalid native artifact ordering plan")
        return ids, plan["left"], plan["right"]

    def merge(left, right):
        a = b = 0
        result = []
        while a < len(left) and b < len(right):
            first = left[a:a + 256]
            ids, used_a, used_b = order(first + right[b:b + 256], len(first))
            result.extend(ids)
            a += used_a
            b += used_b
        result.extend(left[a:])
        result.extend(right[b:])
        return result

    runs = [order(range(i, min(i + 512, len(keys))))[0] for i in range(0, len(keys), 512)]
    while len(runs) > 1:
        runs = [merge(runs[i], runs[i + 1]) if i + 1 < len(runs) else runs[i]
                for i in range(0, len(runs), 2)]
    return runs[0]


@lru_cache(maxsize=1024)
def _field_order(names):
    return tuple(names[i] for i in _permutation(names))


def _object_keys(item):
    if len(item) < 2:
        return item
    names = tuple(item)
    if len(names) <= 64 and all(isinstance(n, str) and len(n) <= 128 for n in names):
        return _field_order(names)
    return (names[i] for i in _permutation(names))


def _ordered(rows, key):
    if len(rows) < 2:
        return rows
    return [rows[i] for i in _permutation([key(row) for row in rows])]


def _object_items(item):
    for name in _object_keys(item):
        yield name
        yield item[name]


def _tree_events(value):
    """Expose Python containers as ordered open, scalar and close events."""
    streams = [iter((value,))]
    while streams:
        try:
            item = next(streams[-1])
        except StopIteration:
            streams.pop()
            if streams:
                yield 2, None
            continue
        if isinstance(item, dict):
            streams.append(_object_items(item))
            yield 3, None
        elif isinstance(item, list):
            streams.append(iter(item))
            yield 1, None
        elif item is None:
            yield 0, item
        elif isinstance(item, bool):
            yield 4, item
        elif isinstance(item, int):
            yield 5, item
        elif isinstance(item, str):
            yield 6, item
        else:
            raise TypeError(f"unsupported JSON value for DAG codec: {type(item)}")


def _postorder(value):
    """Bind opaque JSON values to native parent slots and height queues."""
    from array import array
    from itertools import chain, islice
    from bootstrap_gen9 import run_tool

    events = _tree_events(value)
    state = dict(count=0, depth=0, done=False, frames=[0] * 128, heights=[0] * 128, ok=True)
    slots = [[] for _ in range(129)]
    levels, values, tags = [], [], bytearray()
    while page := list(islice(events, 4096)):
        request = struct.pack(f"<QQ?Q128QQ128Q?Q{len(page)}Q", state["count"], state["depth"],
                              state["done"], 128, *state["frames"], 128, *state["heights"], state["ok"],
                              len(page), *(event for event, _ in page))
        result = run_tool("artifact_walk", request)
        state = result["state"]
        if not state["ok"]:
            raise ValueError(f"invalid tree or DAG expansion exceeds decoder limits at node {state['count']}, depth {state['depth']}")
        for (event, item), row in zip(page, chain.from_iterable(result["blocks"])):
            if not row:
                continue
            pos, parent, height = (row >> 24) - 1, (row >> 16) & 255, (row >> 8) & 255
            tags.append(row & 255)
            if event == 2:
                item = slots[parent + 1]
                slots[parent + 1] = []
            if height == len(levels):
                levels.append(array("Q"))
            levels[height].append(pos)
            slots[parent].append(pos)
            values.append(item)
    if not state["done"] or state["count"] != len(values):
        raise ValueError("incomplete DAG traversal")
    return slots[0][0], levels, values, tags


def dag_encode(value):
    """Resolve child equivalence bottom-up, then compact in postorder."""
    from array import array

    root, levels, values, tags = _postorder(value)
    refs = array("Q", [0]) * len(values)

    def key(i):
        tag, v = bytes((tags[i],)), values[i]
        if tag in (b"A", b"O"):
            return tag + struct.pack(f"<{len(v)}Q", *(refs[j] for j in v))
        if tag == b"N":
            return tag
        if tag == b"B":
            return tag + (b"1" if v else b"0")
        if tag == b"I":
            return tag + str(v).encode("ascii")
        return tag + v.encode("utf-8", "surrogatepass")

    for positions in levels:
        _dag_level(positions, refs, lambda i: key(positions[i]))

    del levels
    nodes = []
    for pos in _dag_compact(refs):
        tag, v = chr(tags[pos]), values[pos]
        if tag in ("A", "O"):
            ids = [refs[i] for i in v]
            v = ids if tag == "A" else [ids[i:i+2] for i in range(0, len(ids), 2)]
        nodes.append(tag if tag == "N" else {tag: v})
    return {"nodes": nodes, "root": refs[root]}


def artifact_bytes(value, *, sort_keys=False):
    """Enumerate typed events and concatenate native JSON byte pages."""
    output = bytearray()
    write_artifact(value, output.extend, sort_keys=sort_keys)
    return bytes(output)


def write_artifact(value, write, *, sort_keys=False):
    """Deliver native JSON pages to a private sink, which may see partial output on error."""
    from bootstrap_gen9 import run_tool

    page = bytearray()
    header = struct.Struct("<QQ").pack
    word = struct.Struct("<Q").pack
    count = 0
    after = 0

    def flush():
        nonlocal after, count
        raw = run_tool("artifact_json", word(count) + page + bytes([after]))
        after = raw[0]
        write(raw[1:])
        count = 0
        page.clear()

    def event(kind, number=0, text=b""):
        nonlocal count
        page.extend(header(kind, len(text)))
        page.extend(text)
        page.extend(word(number))
        count += 1
        if count == 4096 or len(page) - 24 * count >= 65536:
            flush()

    def string(text, key=False):
        if not isinstance(text, str):
            raise TypeError("artifact keys must be strings")
        wide = not text.isascii()
        data = text.encode("utf-16le", "surrogatepass") if wide else text.encode("ascii")
        if len(data) <= 256:
            event(5 if key else 4, wide, data)
            return
        event(11, wide, data[:256])
        offset = 256
        while offset + 256 < len(data):
            event(14, wide, data[offset:offset + 256])
            offset += 256
        event(13 if key else 12, wide, data[offset:])

    def visit(item):
        if isinstance(item, str):
            string(item)
        elif isinstance(item, dict):
            event(2)
            for name in _object_keys(item) if sort_keys else item:
                string(name, True)
                visit(item[name])
            event(3)
        elif isinstance(item, (list, tuple)):
            event(0)
            for child in item:
                visit(child)
            event(1)
        elif item is None:
            event(6)
        elif isinstance(item, bool):
            event(8 if item else 7)
        elif isinstance(item, int) and abs(item) < 1 << 64:
            event(10 if item < 0 else 9, abs(item))
        else:
            raise TypeError(f"unsupported artifact scalar: {item!r}")

    visit(value)
    if page:
        flush()
    if not after:
        raise ValueError("incomplete artifact JSON")


class _NativeDigest:
    """Repage JSON output into the fixed MNCS digest transport."""

    PAGE = 4096 * 64

    def __init__(self):
        self.words = (0,) * 8
        self.offset = 0
        self.pending = bytearray()

    def update(self, data):
        view = memoryview(data)
        while view:
            # Hold a full final page until we know whether another byte follows.
            if len(self.pending) == self.PAGE:
                self._send(False)
            take = min(self.PAGE - len(self.pending), len(view))
            self.pending.extend(view[:take])
            view = view[take:]

    def _send(self, last):
        from bootstrap_gen9 import run_tool

        page = self.pending
        blocks, tail = divmod(len(page), 64)
        boundary = blocks * 64
        request = (struct.pack("<11Q", self.offset, 8, *self.words, blocks)
                   + b"".join(struct.pack("<Q", 64) + page[i:i + 64] for i in range(0, boundary, 64))
                   + struct.pack("<Q", tail) + page[boundary:] + bytes([last]))
        result = run_tool("artifact_digest", request)
        if not result["ok"] or len(result["digest"]) != (32 if last else 0):
            raise ValueError("invalid artifact digest page")
        self.words = result["words"]
        self.offset += len(page)
        page.clear()
        return bytes(result["digest"]).hex()

    def finish(self):
        return self._send(True)


# During source renewal the scheduler and digest helper need canonical
# hashes before the streaming digest executable exists. Use the existing
# native one-source snapshot hash only within that bounded bootstrap step.
_snapshot_hash = ContextVar("snapshot_hash", default=False)


class _SnapshotDigest:
    def __init__(self):
        self.data = bytearray()

    def update(self, data):
        if len(self.data) + len(data) > 1048576:
            raise ValueError("bootstrap digest exceeds one project source")
        self.data.extend(data)

    def finish(self):
        from gen9 import project_snapshot

        if not self.data:
            raise ValueError("empty bootstrap digest")
        _, hashes = project_snapshot([("artifact", self.data)], "digest")
        return hashes[0][1]


def _digest_sink():
    return _SnapshotDigest() if _snapshot_hash.get() else _NativeDigest()


def _sha256_hex(raw_bytes):
    digest = _digest_sink()
    digest.update(raw_bytes)
    return digest.finish()


def artifact_digest(value, *, sort_keys=False):
    digest = _digest_sink()
    write_artifact(value, digest.update, sort_keys=sort_keys)
    return digest.finish()


_Names = namedtuple("_Names", "owner base name semantic ssa declaration case_prefix")


def _name_page(items, required):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence, u64

    owner = (required or "").encode()
    if len(items) > 256 or len(owner) > 512:
        raise ValueError("callable identity exceeds emitter bounds")
    request = bytearray(u64(len(items)))
    for semantic, suffix in items:
        raw, extra = semantic.encode(), suffix.encode()
        if len(raw) > 512 or len(extra) > 15:
            raise ValueError("callable identity exceeds emitter bounds")
        request.extend(sequence(raw) + sequence(extra))
    request.extend(sequence(owner) + bytes([required is not None]))
    result = run_tool("artifact_identity", request)
    if result["error"]:
        semantic = items[len(result["rows"])][0]
        reason = {1: "unexpected callable semantic identity prefix",
                  2: "missing '::' separator in callable semantic identity",
                  3: "empty declaring module or function name in semantic identity",
                  4: f"unexpected callable semantic identity for single-module artifact {required!r}"}
        raise ValueError(f"{reason[result['error']]}: {semantic!r}")
    if len(result["rows"]) != len(items):
        raise ValueError("incomplete callable identity page")
    return [_Names(*(bytes(row[key]).decode("utf-8") for key in _Names._fields))
            for row in result["rows"]]


@lru_cache(maxsize=4096)
def _callable_names(semantic, suffix="", required=None):
    return _name_page([(semantic, suffix)], required)[0]


def _first_occurrences(values):
    from array import array

    refs = array("Q", [0]) * len(values)
    _dag_classes([(value.encode(), i) for i, value in enumerate(values)], refs)
    return _dag_compact(refs)


def _closure_names(items, required):
    """Bind native identity pages and intern fully specialized names globally."""
    names = []
    for start in range(0, len(items), 256):
        names.extend(_name_page(items[start:start + 256], required))
    retained = _first_occurrences([row.semantic for row in names])
    for i, row in enumerate(names):
        if next(retained, None) != i:
            raise ValueError(f"duplicate callable semantic identity in emitted closure: {row.semantic!r}")
    modules = [row.owner for row in names]
    return names, [modules[i] for i in _first_occurrences(modules)]


def _schema_plan(identities, explicit):
    """Bind native selections to source positions and wire indices."""
    from array import array
    from bootstrap_gen9 import run_tool

    total = len(identities)
    first = array("Q", [0]) * total
    _dag_classes([(name.encode(), i) for i, name in enumerate(identities)], first)
    order = _permutation(identities)
    by_index, groups = {}, []
    for base in range(0, total, 512):
        positions = order[base:base + 512]
        end = base + len(positions)
        indices = explicit[base:end]
        following = first[order[end]] if end < total else total
        words = [base, total, len(indices), *indices, len(positions)]
        for pos in positions:
            words.extend((first[pos], pos))
        words.append(following)
        page = run_tool("artifact_schema", struct.pack(f"<{len(words)}Q", *words))
        if not page["ok"]:
            raise ValueError("invalid nominal schema page")
        by_index.update(zip(page["indices"], identities[base:end], strict=True))
        groups.extend((item["declaration"], item["metadata"]) for item in page["groups"])
    return by_index, groups


def _nominal_table(emitted, kind, long_ids=None):
    rows = flist(emitted.get(kind + "_types"))
    indices = [int(item["value"]) for item in flist(emitted.get(kind + "_type_ids"))]
    identities = [_resolve_semantic_id_str(row["identity"], long_ids) for row in rows]
    by_index, groups = _schema_plan(identities, indices)
    names, declarations, metadata = {}, [], {}
    for first, last in groups:
        identity = identities[first]
        names[identity] = _semantic_id_str(rows[last]["name"])
        declarations.append((identity, rows[first]))
        metadata[identity] = rows[last]
    return names, by_index, declarations, metadata


def _provenance(root, source, closure, multi, modules, generics, producer, ssa_producer,
                emitter, revision, product, stage0):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence, u64

    def field(value):
        return sequence((value or "").encode())

    def item(kind, first="", second="", args=()):
        return u64(len(args)) + b"".join(map(field, args)) + field(first) + u64(kind) + field(second)

    closure = list(closure or ())
    digest = artifact_digest(closure) if closure else ""
    header = field(root) + field(source) + field(digest) + struct.pack("<?", multi)
    items = [item(0, producer), item(1, ssa_producer), item(2), item(3), item(4, source)]
    owners = iter(modules)
    items.append(item(5, next(owners, "")))
    if multi:
        items.extend(item(6, owner) for owner in owners)
    items.extend(item(7, row["generic_module"], row["generic_function"], row["args_spellings"])
                 for row in generics)
    items.extend(item(8, label, sha) for label, sha in closure)
    items.extend(item(i, value) for i, value in enumerate((emitter, revision, product, stage0), 9))
    refs = []
    for start in range(0, len(items), 256):
        page = items[start:start + 256]
        result = run_tool("artifact_provenance", header + u64(len(page)) + b"".join(page))
        if len(result["refs"]) != len(page):
            raise ValueError("incomplete native provenance page")
        for row in result["refs"]:
            if row["text"]:
                if not row["attached"]:
                    refs.append([])
                refs[-1].append(bytes(row["text"]))
    ids = result["ids"]
    return (bytes(ids["semantic"]).decode(), bytes(ids["hir"]).decode(), bytes(ids["ssa"]).decode(),
            [b"".join(parts).decode() for parts in refs])


class EmitterRejection(ValueError):
    """The native emitter returned a negative verdict."""

    def __init__(self, message, detail=None):
        super().__init__(message)
        self.detail = detail


def _failure_location(detail):
    # Project offsets can belong to a dependency. Never slice the root source
    # or infer a file identity that was not supplied by the emitter.
    if not isinstance(detail, dict):
        return ""
    phase = detail.get("phase")
    start, end = detail.get("source_start"), detail.get("source_end")
    suffix = f" phase={phase}" if type(phase) is int and 0 < phase < 2**64 else ""
    if type(start) is int and type(end) is int and 0 <= start < end < 2**64:
        suffix += f" source_bytes=[{start},{end})"
    return suffix


def package_native_vm_artifact(
    vm_emit_result,
    source_bytes,
    *,
    allow_multi_module=False,
    closure_source_digests=None,
    producer_entry=None,
    ssa_producer_entry=None,
    emitter_source_sha256=None,
    compiler_revision=None,
    stage0_revision=None,
    producer_identity=None,
    test_declaration=None,
    retain_ssa=False,
):
    """Package a verified MNCS `VmEmitResult` into a sealed canonical
    `mncs.vm.artifact/1` JSON dict.

    When `allow_multi_module=True`, functions from multiple declaring modules
    selected by MNCS closure lowering retain their original declaring-module
    identities in both `SsaModule.functions` and `VmArtifact.callables`.

    Raises ValueError if `vm_emit_result["ok"]` is False.
    """
    if not vm_emit_result.get("ok"):
        raise EmitterRejection(
            f"native vm_emit rejected input: error_code={vm_emit_result.get('error_code')} "
            f"fn={vm_emit_result.get('error_function')} "
            f"blk={vm_emit_result.get('error_block')} "
            f"inst={vm_emit_result.get('error_instruction')}"
            + _failure_location(vm_emit_result.get("error_detail")),
            vm_emit_result.get("error_detail"),
        )

    mod_start = vm_emit_result["module_name_start"]
    mod_end = vm_emit_result["module_name_end"]
    root_module_name = source_bytes[mod_start:mod_end].decode("utf-8")
    source_sha256 = _sha256_hex(source_bytes)

    long_id_map = _decode_long_identity_map(vm_emit_result)

    record_names, rec_by_index, records, record_lookup = _nominal_table(vm_emit_result, "record", long_id_map)
    finite_names, fin_by_index, finites, finite_lookup = _nominal_table(vm_emit_result, "finite")
    rec_fields_by_id = {
        identity: [_semantic_id_str(f["name"]) for f in flist(row["fields"])]
        for identity, row in record_lookup.items()
    }
    fin_variants_by_id = {
        identity: {
            int(v["discriminant"]): (
                _semantic_id_str(v["identity"]),
                [_semantic_id_str(f["name"]) for f in flist(v["fields"])],
            )
            for v in flist(row["variants"])
        }
        for identity, row in finite_lookup.items()
    }

    ssa_record_types = []
    for rec_id, rec in records:
        rec_fields = [
            [_semantic_id_str(fld["name"]), _body_type(fld["ty"], record_names, finite_names, rec_by_index, fin_by_index)]
            for fld in flist(rec["fields"])
        ]
        rec_fields = _ordered(rec_fields, key=lambda item: item[0])
        ssa_record_types.append(_fragment(4, dict(identity=rec_id, name=record_names[rec_id], fields=rec_fields)))

    ssa_finite_types = []
    for fin_id, fin in finites:
        ssa_variants = []
        for var in flist(fin["variants"]):
            var_payload = [
                [_semantic_id_str(fld["name"]), _body_type(fld["ty"], record_names, finite_names, rec_by_index, fin_by_index)]
                for fld in flist(var["fields"])
            ]
            ssa_variants.append(_fragment(6, dict(identity=_semantic_id_str(var["identity"]),
                                                  name=_semantic_id_str(var["name"]),
                                                  disc=int(var["discriminant"]), payload=var_payload)))
        ssa_variants = _ordered(ssa_variants, key=lambda item: item["discriminant"])
        ssa_finite_types.append(_fragment(5, dict(identity=fin_id, name=finite_names[fin_id], variants=ssa_variants)))

    ssa_functions = []
    callables = []
    generic_entrypoints = []
    exports = []
    required_capabilities = set()
    functions = flist(vm_emit_result["functions"])
    specs = [_specialized_fn_name("", flist(fn.get("nat_args"))) for fn in functions]
    name_inputs = [(_semantic_id_str(fn["identity"]), spec[0])
              for fn, spec in zip(functions, specs, strict=True)]
    identities, declaring_modules = _closure_names(name_inputs, None if allow_multi_module else root_module_name)
    declarations = dict(zip(name_inputs, identities, strict=True))

    for fn, names, (_, canonical_args, spellings) in zip(functions, identities, specs, strict=True):
        decl_module, base_fn_name, fn_name, sem_id = names.owner, names.base, names.name, names.semantic
        fn_ssa_id = names.ssa
        if spellings:
            generic_entrypoints.append(_fragment(7, dict(module=decl_module, base=base_fn_name, args=spellings,
                                                         canonical=canonical_args, function=fn_ssa_id)))

        def value_row(identity, ty, block, producer=None):
            return _structure(5, dict(identity=identity, block=block, producer=producer,
                                      ty=_body_type(ty, record_names, finite_names, rec_by_index, fin_by_index)))

        scope = _Scope(fn_ssa_id)
        entry_blk_id = _ssa_blk_id(scope, 0)
        ssa_inputs = [value_row(_ssa_val_id(scope, val["id"]), val["ty"], entry_blk_id)
                      for val in flist(fn["inputs"])]
        ssa_outputs = [value_row(_symbol(scope, 4), fn["result_type"], entry_blk_id)]
        ssa_blocks = []
        for blk in flist(fn["blocks"]):
            blk_id = _ssa_blk_id(scope, blk["id"])
            blk_params = [value_row(_ssa_val_id(scope, p["id"]), p["ty"], blk_id)
                          for p in flist(blk["parameters"])]
            ssa_insts = []
            for inst in flist(blk["instructions"]):
                inst_id = _ssa_inst_id(scope, blk["id"], inst["id"])
                inputs = [_ssa_val_id(scope, item["value"]) for item in flist(inst["inputs"])]
                kind = _vm_inst_kind(inst, record_names, finite_names, rec_by_index, fin_by_index,
                                     rec_fields_by_id, fin_variants_by_id, inputs, declarations)
                output = value_row(_ssa_val_id(scope, inst["result"]), inst["ty"], blk_id, inst_id)
                ssa_insts.append(_structure(6, dict(identity=inst_id, kind=kind, inputs=inputs, output=output)))

                host = ssa_insts[-1]["kind"].get("HostCall") if isinstance(ssa_insts[-1]["kind"], dict) else None
                if host:
                    capability = _symbol(scope, 5, name=host["capability"])
                    required_capabilities.add(capability)
                    ssa_insts[-1]["capability_uses"] = [{"capability": capability, "semantic_declaration": capability}]
                    ssa_insts[-1]["effects"] = [_symbol(scope, 6, name=host["operation"])]

            target = _ssa_blk_id(scope, blk["failure_target"]) if blk["has_failure_target"] else None
            ssa_blocks.append(_structure(3, dict(identity=blk_id, parameters=blk_params, instructions=ssa_insts,
                                                 terminator=_vm_terminator(scope, blk["terminator"]),
                                                 failure_target=target), flag=blk["is_error_path"]))

        iterations = _vm_bounded_iterations(scope, flist(fn.get("bounded_iterations")),
                                            record_names, finite_names, rec_by_index, fin_by_index)
        ssa_functions.append(_structure(4, dict(identity=fn_ssa_id, semantic=sem_id, inputs=ssa_inputs,
                                                outputs=ssa_outputs, blocks=ssa_blocks, iterations=iterations),
                                        flag=bool(iterations)))
        callables.append(_fragment(8, dict(module=decl_module, name=fn_name, function=fn_ssa_id, semantic=sem_id)))
        if test_declaration is not None and sem_id == test_declaration["callable"]:
            if test_declaration["kind"] != 100 or ssa_inputs:
                raise ValueError("invalid native test declaration")
            # Domain-separate the Gen 9 SSA contract from the older Language
            # value-contract fingerprint. The VM checks this exact binding.
            material = _fragment(9, dict(semantic=sem_id, outputs=[row["ty"] for row in ssa_outputs]))
            signature = artifact_digest(material, sort_keys=True)
            callables[-1]["test_binding"] = _fragment(10, dict(
                semantic=sem_id, declaration=names.declaration, signature="sha256:" + signature,
                module=decl_module, name=fn_name,
                case=names.case_prefix + test_declaration["declaration_sha256"]))
        exports.append(fn_ssa_id)
        if len(ssa_functions) % 64 == 0:
            _bind_symbols(ssa_functions[-64:])

    _bind_symbols(ssa_functions[len(ssa_functions) // 64 * 64:])
    required_capabilities = list(required_capabilities)
    _bind_symbols(required_capabilities)

    generic_entrypoints = _ordered(
        generic_entrypoints,
        key=lambda e: (
            e["generic_module"],
            e["generic_function"],
            e["args_spellings"],
            e["canonical_args"],
            e["function"],
        )
    )

    module_sem_id, hir_fingerprint, ssa_module_id, lowering_refs = _provenance(
        root_module_name, source_sha256, closure_source_digests, allow_multi_module,
        declaring_modules, generic_entrypoints, producer_entry, ssa_producer_entry,
        emitter_source_sha256, compiler_revision, producer_identity, stage0_revision)

    ssa_module = _fragment(1, dict(identity=ssa_module_id, semantic=module_sem_id, hir=hir_fingerprint,
                                   records=ssa_record_types, finites=ssa_finite_types, functions=ssa_functions),
                           bool(ssa_record_types), bool(ssa_finite_types))
    ssa_fingerprint = artifact_digest(ssa_module)
    dag_module = dag_encode(ssa_module)

    # Keys inside `target` must be sorted because Rust deserializes `target`
    # into `serde_json::Value` (BTreeMap) before recomputing `canonical_bytes()`.
    has_bounded_iters = any(bool(fn.get("bounded_iterations")) for fn in ssa_functions)
    target_meta = _fragment(2, {}, has_bounded_iters)
    bindings = dict(identity=ssa_module_id, fingerprint=ssa_fingerprint, target=target_meta, refs=lowering_refs,
                    callables=callables, generic=generic_entrypoints, dag=dag_module,
                    capabilities=_ordered(required_capabilities, str), exports=exports)
    generic = bool(generic_entrypoints)
    content = _fragment(3, bindings, generic)
    bindings["digest"] = f"sha256:{artifact_digest(content)}"
    artifact = _fragment(3, bindings, generic, True)
    return (artifact, ssa_module) if retain_ssa else artifact
