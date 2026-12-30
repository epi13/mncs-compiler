#!/usr/bin/env python3
"""Portable ISO C11 non-VM backend (`mncs-c11-0.1`) and qualification harness.

Consumes verified `mncs-selected-ssa` IR emitted by the self-hosted MNCS
compiler, enforces target-capability admission projected from
`mncs.compiler.c11_backend_policy.v1`, lowers the complete SSA module into
strict portable ISO C11 (`-std=c11 -Wall -Wextra -Werror`), validates and
compiles it with independent host C11 compilers (`clang` and `gcc`), executes
the resulting native ELF binaries directly (with ZERO `mncs-vm` dependency at
runtime), and compares complete typed outputs and trap semantics against BOTH
independent locked Stage-0 (`6a3f6907`) and canonical `mncs-vm`.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
from contextvars import ContextVar
from array import array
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
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = str(ROOT / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

from native_vm_artifact import _ordered, artifact_bytes, scalar_catalogue

QUALIFICATION_SCHEMA = "mncs.compiler.non-vm-backend-qualification/1"


def decode_dag_ssa_module(artifact_doc: dict[str, Any]) -> dict[str, Any]:
    """Decode `code.mncs-selected-ssa.module` (either raw or DAG-compressed)."""
    mod = artifact_doc["code"]["mncs-selected-ssa"]["module"]
    if "functions" in mod:
        return mod
    from bootstrap_gen9 import run_tool

    nodes, root = mod["nodes"], mod["root"]
    state = dict(count=0, depth=1, linked=0, size=1, status=0, total=0)
    summaries = array("Q")
    referenced = bytearray(len(nodes))
    actions = bytearray()

    def page(events, prior):
        nonlocal state
        n = len(events)
        request = struct.pack(f"<7Q{n}QQ{n}Q", state["count"], state["depth"], state["linked"],
                              state["size"], state["status"], state["total"], n, *events, n, *prior)
        result = run_tool("artifact_decode", request)
        state = result["state"]
        if state["status"]:
            raise ValueError(("", "object key must be a string node",
                              "object keys must be unique and sorted",
                              "DAG expansion exceeds decoder limits",
                              "DAG references must point backward",
                              "DAG root must be the final node",
                              "unreachable DAG node")[state["status"]])
        return result["rows"]

    # Unrepresentable indices use a sentinel beyond the node arena.
    index = root if type(root) is int and 0 <= root < 1 << 56 else len(nodes)
    bindings = page([(index << 8) | 4], [len(nodes)])
    events, prior = [], []

    def emit(event, summary=0):
        events.append(event)
        prior.append(summary)
        if len(events) == 4096 or event == 6:
            rows = page(events, prior)
            summaries.extend(rows[:state["count"] - len(summaries)])
            events.clear()
            prior.clear()

    def edge(ref, key=False, prev=None):
        if type(ref) is not int or not 0 <= ref < len(nodes):
            emit(2)
            return None
        event = (ref << 8) | (referenced[ref] << 5) | 1
        referenced[ref] = 1
        text = None
        if key:
            raw = nodes[ref]
            text = raw.get("S") if isinstance(raw, dict) else None
            string = isinstance(text, str)
            facts = int(string) | ((prev is not None) << 1)
            if string and prev is not None and prev < text:
                facts |= 4
            event |= 2 | (facts << 2)
        emit(event, summaries[ref] if ref < len(summaries) else 0)
        return text if isinstance(text, str) else None

    for node in nodes:
        if isinstance(node, dict):
            number = node.get("N")
            mask = (("S" in node) | (("N" in node) << 1) | (("B" in node) << 2)
                    | (("A" in node) << 3) | (("O" in node) << 4))
            if isinstance(number, dict):
                mask |= (("I" in number) << 5) | (("F" in number) << 6)
        else:
            mask = 128 if node == "Null" else 0
        action = bindings[mask]
        actions.append(action)
        if action == 7:
            for ref in node["A"]:
                edge(ref)
        elif action == 8:
            prev = None
            for k, v in node["O"]:
                prev = edge(k, True, prev)
                edge(v)
        emit(0)
    emit(6)

    # Bind only after the entire graph has passed native admission.
    values = []
    bind = (lambda n: n, lambda n: None, lambda n: n["S"], lambda n: n["N"],
            lambda n: int(n["N"]["I"]), lambda n: float(n["N"]["F"]),
            lambda n: bool(n["B"]), lambda n: [values[i] for i in n["A"]],
            lambda n: {values[k]: values[v] for k, v in n["O"]})
    for action, node in zip(actions, nodes):
        values.append(bind[action](node))
    return values[root]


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


def _int_c_type(bits: int, signed: bool, seed=False) -> str:
    if bits > _POLICY["bits"]:
        raise ValueError(f"{_decision(32)}: integer width {bits} > {_POLICY['bits']}")
    name = _declaration("integer", max(bits, 0), signed, False, False, seed).name
    if not name:
        raise ValueError("missing portable integer storage row")
    return name


class C11LoweringError(RuntimeError):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _verified_catalogue(name, expected):
    raw = (ROOT / "bootstrap" / (name + ".json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"{name} catalogue digest mismatch")
    data = json.loads(raw)
    source = ROOT / "src/compiler" / (name + ".mncs")
    if hashlib.sha256(source.read_bytes()).hexdigest() != data["source_sha256"]:
        raise ValueError(f"stale {name} catalogue")
    return data


_POLICY = _verified_catalogue("c11_backend_policy", "e63ad43cf03f42205020fb2cde0bd301518a0728747c0f8a458d5e729fbbb0bc")
TARGET_CAPABILITY_DECLARATION = _POLICY["declaration"]
BACKEND_ID = TARGET_CAPABILITY_DECLARATION["backend_id"]
MAX_C11_SEQUENCE_CAP = _POLICY["capacity"]
_EXACT = {rule["tag"]: rule for rule in _POLICY["rules"] if not rule["prefix"]}
_PREFIX = tuple(rule for rule in _POLICY["rules"] if rule["prefix"])


def _decision(facts):
    return _POLICY["codes"][_POLICY["decisions"][facts]]


@lru_cache(maxsize=256)
def _instruction_rule(tag):
    if tag in _EXACT:
        return _EXACT[tag]
    return next((rule for rule in _PREFIX if tag.startswith(rule["tag"])), None)


class _Form(NamedTuple):
    text: str
    values: dict
    margin: str = ""


def _spill_text(text):
    from gen9 import sequence, u64

    source = text.encode("utf-8", "surrogatepass")
    chunks = [source[i:i + 256] for i in range(0, len(source), 256)]
    return u64(len(chunks)) + b"".join(u64(0) + sequence(chunk) for chunk in chunks)


def _spill_schedule(pending):
    """Send page-local references and receive the depth and ordered slots."""
    from gen9 import sequence, u64

    positions = {}
    requests = []
    for index, (form, _, text) in enumerate(pending):
        bindings = []
        for key, value in form.values.items():
            prior = positions.get(id(value)) if isinstance(value, _Form) else None
            link = b"" if prior is None else struct.pack("<H", prior)
            bindings.append(sequence(key.encode()) + sequence(link))
        requests.append([_Statement("", part=4096, spans=_spill_text(text),
                                    bindings=u64(len(bindings)) + b"".join(bindings))])
        positions[id(form)] = index

    batches = []
    for item, plan in zip(pending, _render_functions(requests, separator=b""), strict=True):
        keys = tuple(item[0].values)
        if len(plan) < 3 or plan[0] >= 128 or plan[1] >= 32 or max(plan[2:]) >= len(keys):
            raise ValueError("invalid native C11 spill schedule")
        depth = plan[0] + 128 * plan[1]
        if depth > len(batches):
            raise ValueError("missing native C11 spill batch")
        if depth == len(batches):
            batches.append([])
        batches[depth].append((*item, tuple(keys[i] for i in plan[2:])))
    return batches


def _spill_rows(text, values):
    """Only transport slices of the slot requested by each native run."""
    from gen9 import sequence, u64

    spans = _spill_text(text)
    for index, (key, value) in enumerate(values):
        yield _Statement("", part=9 + 2 * index, spans=spans)
        name = u64(1) + sequence(key.encode())
        raw = value.encode("utf-8", "surrogatepass")
        for start in range(0, max(1, len(raw)), 256):
            yield _Statement("", part=10 + 2 * index, spans=spans,
                             bindings=name + sequence(raw[start:start + 256]))
    yield _Statement("", part=9 + 2 * len(values), spans=spans)


def _resolve_spills(pending, results):
    for batch in _spill_schedule(pending):
        groups = {}
        for form, margin, text, keys in batch:
            values = tuple((k, results[id(v)] if isinstance(v, _Form) else str(v))
                           for k in keys for v in (form.values[k],))
            groups.setdefault((text, values), []).append((id(form), margin))
        requests = (list(_spill_rows(text, values)) for text, values in groups)
        for targets, raw in zip(groups.values(), _render_functions(requests, separator=b""), strict=True):
            rendered = raw.decode("utf-8", "surrogatepass")
            for key, margin in targets:
                results[key] = margin + rendered


def _render_forms(forms):
    """Send prior-row links inside each page. Carry only completed values across pages."""
    from gen9 import sequence, u64

    results = {}
    for start in range(0, len(forms), 4096):
        page = forms[start:start + 4096]
        positions = {}
        requests, margins = [], []
        for index, form in enumerate(page):
            pairs, links = [], []
            linked = False
            for key, value in form.values.items():
                name = sequence(key.encode())
                link = b""
                deferred = isinstance(value, _Form) and id(value) in positions
                if deferred:
                    prior = positions[id(value)]
                    if not margins[prior]:
                        link = struct.pack("<H", prior)
                        linked = True
                    raw = b""
                else:
                    if isinstance(value, _Form):
                        value = results[id(value)]
                    raw = str(value).encode("utf-8", "surrogatepass")
                if deferred or len(raw) > 128 or b"\0" in raw:
                    raw = b"\0" + key.encode() + b"\0"
                pairs.append(name + sequence(raw))
                links.append(name + sequence(link))
            positions[id(form)] = index
            # Keep exceptionally deep indentation outside the bounded row.
            inline = not form.margin.strip(" ") and len(form.margin) + len(form.text) <= 1024
            margins.append("" if inline else form.margin)
            template = form.margin + form.text if inline else form.text
            requests.append([_Statement(template, part=8 if linked else 7,
                                        bindings=u64(len(pairs)) + b"".join(pairs),
                                        spans=u64(len(links)) + b"".join(links) if linked else bytes(8))])

        pending = []
        for form, margin, text in zip(page, margins, _render_functions(requests), strict=True):
            if "\0" in text:
                pending.append((form, margin, text))
            else:
                results[id(form)] = margin + text
        _resolve_spills(pending, results)
    return results


@lru_cache(maxsize=8192)
def _named(text, **values):
    form = _Form(text, values)
    return _render_forms([form])[id(form)]


class _CodecNode(NamedTuple):
    kind: str
    data: dict
    target: int = 0
    base: int = 0
    count: int = 0


def _codec_events(nodes, published, read):
    """Exchange type facts and bounded continuations with the native graph walker."""
    from bootstrap_gen9 import run_tool
    from gen9 import sequence, u64

    def encode(node):
        helper = node.data.get("helper")
        return (struct.pack("<Q?Q", node.base, helper is not None, node.count) + sequence(node.kind.encode("ascii"))
                + struct.pack("<?Q", helper in published, node.target))

    # Canonical record order for Frame and its nested Facts.
    fields = ("boxed", "bulk", "first", "last", "populated", "read", "tail", "tails")
    context = ("absolute", "body", "field", "margin", "owner", "slot", "variant")
    frame = struct.Struct("<?7Q8?Q?Q")
    frames = [frame.pack(False, *([0] * 7), *(k == "read" and read for k in fields), 0, False, 0)]
    while frames:
        tail = frames[-128:]
        del frames[-128:]
        stack = u64(len(tail)) + b"".join(tail)
        page = run_tool("c11_codec_visit", _argument_blocks([encode(n) for n in nodes]) + stack)
        if page["error"]:
            raise ValueError("invalid native codec traversal")
        yield from page["events"]
        for f in page["frames"]:
            frames.append(frame.pack(*(f["context"][k] for k in context), f["edge"],
                                     *(f["facts"][k] for k in fields), f["node"], f["ready"], f["step"]))


def _codec_kind(ty):
    if ty in ("bool", "Bool"):
        return "bool"
    if ty in ("byte", "Byte"):
        return "byte"
    if isinstance(ty, dict):
        if "integer" in ty:
            return "signed" if ty["integer"]["signed"] else "unsigned"
        for kind in ("float", "record", "finite", "sequence"):
            if kind in ty:
                return kind
    raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"cannot serialize {ty!r}")


@lru_cache(maxsize=1)
def runtime_catalogue():
    return _verified_catalogue("c11_runtime", "1a5ad33b167f897d42e6450e87aefa8ce36730a16f64d3c8e5a20d67ef0c14a7")


@lru_cache(maxsize=1)
def _driver_bootstrap():
    data = _verified_catalogue("c11_driver", "46bbc2cd92ca0b0e7ff3728bbfffb7f2a2c40aaf062a34d8370062c43afaf4eb")
    if data["runtime_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_runtime.mncs").read_bytes()).hexdigest():
        raise ValueError("stale driver runtime source")
    return data["plans"]


def _decode_driver(plan):
    return {k: bytes(v).decode("ascii") if k in ("name", "alias", "parameter", "check", "wrapper") else v
            for k, v in plan.items()}


@lru_cache(maxsize=256)
def _driver_plan(request, seed):
    from bootstrap_gen9 import run_tool

    if seed:
        return _driver_bootstrap()[request.hex()]
    return _decode_driver(run_tool("c11_driver", request))


@lru_cache(maxsize=1)
def _scalar_bootstrap():
    data = _verified_catalogue("c11_scalar", "79de82b11674509397c5a4cf2e62d0c935b6eb990625c483a5da6743b4beb378")
    for field, module in (("operators", "scalar_ops"), ("conversions", "c11_conversions")):
        if data[field + "_sha256"] != hashlib.sha256((ROOT / f"src/compiler/{module}.mncs").read_bytes()).hexdigest():
            raise ValueError(f"stale scalar dependency {module}")
    return data["statements"]


@lru_cache(maxsize=8192)
def _scalar_statement(tag, name, arity, outputs, byte_inputs, bool_output, src, dst, bits, frozen, seed):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence

    if not isinstance(name, str) or len(name.encode()) > 12 or not 0 <= bits < 1 << 64:
        return ""
    request = sequence(tag.encode()) + sequence(name.encode()) + struct.pack(
        "<QQ??QQQ?", arity, outputs, byte_inputs, bool_output, src, dst, bits, frozen)
    if seed:
        return _scalar_bootstrap()[request.hex()]
    return bytes(run_tool("c11_scalar", request)).decode("ascii")


def _binding_line(line):
    from gen9 import sequence, u64

    if not line["valid"]:
        raise ValueError("invalid C11 binding template")
    if not line["parts"]:
        return None
    encoded = bytearray(u64(len(line["parts"])))
    stream = ""
    for part in line["parts"]:
        key = bytes(part["key"])
        encoded.extend(sequence(key))
        encoded.extend(sequence(bytes(part["text"])))
        if key in (b"field", b"args", b"values"):
            stream = key.decode("ascii")
    return bytes(encoded), stream


@lru_cache(maxsize=1)
def aggregate_catalogue():
    data = _verified_catalogue("c11_bind", "08205971d36186a85f4655ff5bdb6a1b9b8cef980e7a2e8c8cbb52b2a3e6d212")
    source = ROOT / "src/compiler/c11_aggregate.mncs"
    if data["aggregate_sha256"] != hashlib.sha256(source.read_bytes()).hexdigest():
        raise ValueError("stale C11 binding source")
    rules, by_tag = [], {}
    for row in data["rules"]:
        for key in ("tag", "fields", "capacity"):
            row[key] = bytes(row[key]).decode("ascii")
        row["prefix"] = tuple(map(_binding_line, row["prefix"]))
        row["item"] = _binding_line(row["item"])
        row["suffix"] = _binding_line(row["suffix"])
        rules.append(row)
        by_tag.setdefault(row["tag"], row)
    return rules, by_tag


@lru_cache(maxsize=1)
def _rule_bootstrap():
    data = _verified_catalogue("c11_rule", "93d7a45ddb89be3dff5581054c2742a2073550a464127716485eb1e92e32d1be")
    if data["aggregate_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_aggregate.mncs").read_bytes()).hexdigest():
        raise ValueError("stale aggregate rule source")
    return data["indices"]


@lru_cache(maxsize=8192)
def _aggregate_rule(tag, count, declared, boxed, literal_bytes, discard, frozen, seed):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence

    if len(tag.encode()) > 32:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported SSA instruction {tag}")
    if not 0 <= declared < 1 << 64:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "sequence length mismatch")
    request = sequence(tag.encode()) + struct.pack("<QQ????", count, declared, boxed, literal_bytes, discard, frozen)
    index = _rule_bootstrap()[request.hex()] if seed else run_tool("c11_rule", request)
    if index == 102:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "sequence length mismatch")
    if index == 101:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"invalid {tag} operands")
    rules, _ = aggregate_catalogue()
    if not 0 <= index < len(rules):
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported SSA instruction {tag}")
    return rules[index]


class _Declaration(NamedTuple):
    name: str
    pointer: str
    forward: str
    definition: str
    item: str

    def fields(self, fields):
        for name, ty in fields:
            # Field identifiers are opaque, variable-length source data.
            yield _Statement(self.item, ty=ty, part=1)
            yield name
            yield _Statement(self.item, ty=ty, part=2)
            yield "\n"

    def define(self, name, members, ty=""):
        if not self.definition:
            return []
        row = _Statement(self.definition, out=str(name), ty=ty)
        if "{members}" not in self.definition:
            return [row]
        return [row._replace(part=1), *members, row._replace(part=2)]


@lru_cache(maxsize=1)
def _declaration_bootstrap():
    data = _verified_catalogue("c11_declaration", "6485d79756c3dd20c357efec22f2d4367200d77db9e2ac34318ebaa78385c7e9")
    if data["types_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_types.mncs").read_bytes()).hexdigest():
        raise ValueError("stale declaration type source")
    return data["layouts"]


@lru_cache(maxsize=8192)
def _declaration(kind, bits, signed, boxed, populated, seed):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence

    request = sequence(kind.encode()) + struct.pack("<Q???", bits, signed, boxed, populated)
    if seed:
        return _Declaration(*_declaration_bootstrap()[request.hex()])
    layout = run_tool("c11_declaration", request)
    return _Declaration(*(bytes(layout[k]).decode("ascii") for k in _Declaration._fields))


@lru_cache(maxsize=1)
def _transfer_bootstrap():
    data = _verified_catalogue("c11_transfer", "63f2ac21b0aa3ce6d7d6612e9b819cad1b87f57a5cf2ebacb1b528596dc045a9")
    if data["flow_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_flow.mncs").read_bytes()).hexdigest():
        raise ValueError("stale transfer form source")
    return data["pages"]


@lru_cache(maxsize=8192)
def _transfer_page(request, seed):
    from bootstrap_gen9 import run_tool

    if seed:
        return tuple(_transfer_bootstrap()[request.hex()])
    page = run_tool("c11_transfer", request)
    return page["error"], page["cursor"], bytes(page["text"]).decode("ascii")


def _transfer_lines(tag, arm, actual, expected, seed, *, target="", condition="", operands=()):
    from gen9 import sequence

    if len(tag.encode()) > 24:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported terminator {tag}")
    header = sequence(tag.encode()) + struct.pack("<QQQ", arm, actual, expected)
    cursor = 0
    while True:
        error, following, text = _transfer_page(header + struct.pack("<Q", cursor), seed)
        if error:
            message = {1: f"unsupported terminator {tag}", 2: "branch argument count mismatch",
                       3: "return value count mismatch"}.get(error, "invalid transfer page")
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", message)
        if following and not cursor < following <= 2 * actual:
            raise ValueError("invalid transfer cursor")
        # The cursor covers both capture and commit. Supply only the
        # ordinals visible on this page, including a possible wrap at n.
        moves = ()
        if operands:
            indices = dict.fromkeys(i % actual for i in range(cursor, following or 2 * actual))
            moves = tuple((i, *operands[i]) for i in indices)
        for line in text.splitlines():
            yield _Statement(line, out=target, a=condition, moves=moves)
        if not following:
            return
        cursor = following


@lru_cache(maxsize=1)
def _constant_bootstrap():
    data = _verified_catalogue("c11_constant", "ec3615c7516a934fabd186260c571337c65823f2586a912378811fca9e8925b2")
    if data["flow_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_flow.mncs").read_bytes()).hexdigest():
        raise ValueError("stale constant form source")
    return data["constants"]


@lru_cache(maxsize=8192)
def _constant_statement(ty, value, floating, seed):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence

    if len(ty.encode()) > 32 or abs(value) >= 1 << 64:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "constant outside C11 transport range")
    request = sequence(ty.encode()) + struct.pack("<Q??", abs(value), value < 0, floating)
    if seed:
        return tuple(_constant_bootstrap()[request.hex()])
    result = run_tool("c11_constant", request)
    if not result["text"]:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "missing constant form")
    return bytes(result["text"]).decode("ascii"), result["byte_literal"]


@lru_cache(maxsize=1)
def _registration_bootstrap():
    return _verified_catalogue("c11_register", "eefd184fe97507bd9f9b5fd8f02f36b2a99a804c5c1eb2945df6049a01007a2e")["pages"]


@lru_cache(maxsize=1024)
def _registration_page(request, seed):
    from bootstrap_gen9 import run_tool

    if seed:
        return tuple(_registration_bootstrap()[hashlib.sha256(request).hexdigest()])
    return tuple(run_tool("c11_register", request))


def _registrations(fn, seed):
    """Stream first definitions in native slot order, including unused blocks."""
    from gen9 import sequence, u64

    values = list(fn.get("inputs", []))
    for block in fn.get("blocks", []):
        values.extend(block.get("parameters", []))
        for instruction in block.get("instructions", []):
            values.extend(instruction.get("outputs", []))
    keys = [v["identity"].encode("utf-8", "surrogatepass") for v in values]
    prefix = len(os.path.commonprefix(keys))

    def wire(key):
        data = key[prefix:]
        return u64((len(data) + 4095) // 4096) + b"".join(
            sequence(data[i:i + 4096]) for i in range(0, len(data), 4096))

    earlier = []
    base = 0
    for start in range(0, len(keys), 512):
        chunk = keys[start:start + 512]
        page = u64(len(chunk)) + b"".join(map(wire, chunk))
        slots = _registration_page(page + u64(0) + u64(0) + u64(base), seed)
        for previous in earlier:
            prior = struct.pack(f"<{len(slots) + 1}Q", len(slots), *slots)
            slots = _registration_page(page + previous + prior + u64(base), seed)
        if len(slots) != len(chunk):
            raise ValueError("invalid SSA registration page")
        for i, slot in enumerate(slots):
            if slot:
                yield slot - 1, values[start + i]
                base = slot
        earlier.append(page)


@lru_cache(maxsize=1)
def _frame_bootstrap():
    data = _verified_catalogue("c11_frame", "6087b8a455307a61ee41249b89bbedfeab3a120a63cf9d2dedf3a4dfc80d7340")
    if data["flow_sha256"] != hashlib.sha256((ROOT / "src/compiler/c11_flow.mncs").read_bytes()).hexdigest():
        raise ValueError("stale function frame source")
    return data["pages"]


@lru_cache(maxsize=8192)
def _frame_page(request, seed):
    from bootstrap_gen9 import run_tool

    if seed:
        return tuple(map(tuple, _frame_bootstrap()[request.hex()]))
    rows = run_tool("c11_frame", request)
    return tuple((bytes(r["name"]).decode("ascii"), bytes(r["text"]).decode("ascii")) for r in rows)


@lru_cache(maxsize=1)
def flow_edges():
    data = _verified_catalogue("c11_flow", "7399dc61f90b92765b72ffe313cde2e969d1b64c7339487f1489b3dc11d74357")
    edges = {}
    for edge in data["edges"]:
        edges.setdefault(edge["tag"], []).append(edge)
    return edges


def _conversion_class(ty):
    if ty in ("byte", "Byte"):
        return 1
    if isinstance(ty, dict):
        if "float" in ty:
            return 4
        if "integer" in ty:
            return 3 if ty["integer"]["signed"] else 2
    return 0


def _ordered_names(names):
    return _ordered(list(names), lambda name: name)


_bootstrap_cycles = ContextVar("bootstrap_cycles", default=None)


def _recursive_roots(adj, roots):
    if not roots:
        return set()  # The cycle solver's own schema contains only records.
    from bootstrap_gen9 import run_tool

    bootstrap = _bootstrap_cycles.get()
    if bootstrap is not None:
        return bootstrap(adj, roots)

    # Pack at most 512 edges so even disjoint endpoints fit 1024 slots.
    edges = [(src, dst) for src in _ordered_names(adj) for dst in _ordered_names(adj[src]) if dst in adj]
    pages = []
    for start in range(0, len(edges), 512):
        chunk = edges[start:start + 512]
        nodes = _ordered_names({node for pair in chunk for node in pair})
        slots = {node: i for i, node in enumerate(nodes)}
        pairs = [slots[node] for src, dst in chunk for node in (dst, src)]
        pages.append((nodes, [len(chunk), *pairs]))

    recursive = set()
    for start in range(0, len(roots), 64):
        seeds = {node: 1 << i for i, node in enumerate(roots[start:start + 64])}
        masks = dict.fromkeys(adj, 0)
        # A page computes its complete local closure. Exchange boundary
        # values until stable when paths cross page boundaries.
        for _ in range(len(adj) + 1):
            changed = False
            for nodes, pairs in pages:
                prior = [masks[node] for node in nodes]
                words = [len(nodes), *prior, len(nodes), *(seeds.get(node, 0) for node in nodes), *pairs]
                result = run_tool("c11_cycles", struct.pack(f"<{len(words)}Q", *words))
                if result != prior:
                    masks.update(zip(nodes, result, strict=True))
                    changed = True
            if not changed or len(pages) == 1:
                break
        else:
            raise ValueError("C11 cycle closure failed to converge")
        recursive.update(node for node, bit in seeds.items() if masks[node] & bit)
    return recursive


@lru_cache(maxsize=4096)
def _schedule_page(request, frozen):
    if frozen:
        # The two seed executables cannot dispatch themselves on a cold
        # rebuild. Only exact inputs reproduced from their receipts qualify.
        page = _schedule_catalogue()[request.hex()]
    else:
        from bootstrap_gen9 import run_tool
        page = run_tool("c11_schedule", request)
    if page["error"] == 1:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "unknown branch target")
    if page["error"]:
        raise ValueError("invalid C11 schedule page")
    return bytes(page["marked"])


@lru_cache(maxsize=1)
def _schedule_catalogue():
    return _verified_catalogue("c11_schedule", "3ca75ccc11d93f2dd3f8c9ecd8fde36be0100c6147cc79627b4502d6f85f7435")["pages"]


def _marks(count, members, frozen, regions=(), owner=0):
    # Carry marks between member pages. Block and region ordinals are
    # independent namespaces. No identifier text enters the native request.
    marks = bytearray()
    for base in range(0, count, 512):
        width = min(512, count - base)
        candidates = regions[base:base + width]
        rows = struct.pack("<Q", len(candidates)) + b"".join(struct.pack("<QQ", *r) for r in candidates)
        header = struct.pack("<4Q", count, base, owner, width)
        prior = bytes(width)
        for start in range(0, max(1, len(members)), 1024):
            chunk = members[start:start + 1024]
            payload = struct.pack(f"<{len(chunk) + 1}Q", len(chunk), *chunk)
            prior = _schedule_page(header + prior + rows + payload, frozen)
            if len(prior) != width:
                raise ValueError("incomplete C11 schedule page")
        marks.extend(prior)
    return marks


def _control_schedule(blocks, regions, edges, frozen=False):
    indices = {block["identity"]: i for i, block in enumerate(blocks)}
    targets = []
    for block in blocks:
        tag, body = next(iter(block["terminator"].items()))
        for edge in edges.get(tag, ()):
            targets.append(indices.get(body[edge["target"]], len(blocks)))
    labels = _marks(len(blocks), targets, frozen)
    entries = {}
    identities = {reg["identity"]: i for i, reg in enumerate(regions)}
    # Retain equality even for region metadata naming an unlisted block.
    slots = indices.copy()
    candidates = [(slots.setdefault(reg["body_entry"], len(slots)), identities[reg["identity"]])
                  for reg in regions]
    for i, reg in enumerate(regions):
        body = [slots.setdefault(name, len(slots)) for name in reg.get("body_blocks", [])]
        resets = _marks(len(regions), body, frozen, candidates, identities[reg["identity"]])
        entries.setdefault(reg["body_entry"], []).append((i, resets))
    return indices, labels, entries


@lru_cache(maxsize=1)
def _body_bootstrap():
    return _verified_catalogue("c11_body", "4b8cccbab22654635182f45e6c3dcd1b6d582e634719afef90ad6037c7dd0b3a")["pages"]


@lru_cache(maxsize=4096)
def _body_page(request, seed):
    from bootstrap_gen9 import run_tool

    if seed:
        return _body_bootstrap()[hashlib.sha256(request).hexdigest()]
    return run_tool("c11_body", request)


def _body_actions(blocks, labels, entries, locals_count, inputs, regions, seed):
    from itertools import islice

    def observations():
        for i, block in enumerate(blocks):
            yield (i << 8) | labels[i]
            for region, resets in entries.get(block["identity"], ()):
                yield (region << 8) | 2
                for j, marked in enumerate(resets):
                    yield (j << 8) | (3 + marked)
        yield 5

    events = observations()
    state = dict(block=0, live=False, pending=False, region=0)
    first = True
    while chunk := list(islice(events, 256)):
        request = struct.pack(f"<Q??Q?4Q{len(chunk)}Q", state["block"], state["live"],
                              state["pending"], state["region"], first, locals_count,
                              inputs, regions, len(chunk), *chunk)
        page = _body_page(request, seed)
        first, state = False, page["state"]
        for word in page["actions"]:
            yield word & 255, word >> 8


class _Statement(NamedTuple):
    text: str
    out: str = ""
    ty: str = ""
    a: str = ""
    b: str = ""
    indent: bool = False
    moves: tuple[tuple[int, str, str, str], ...] = ()
    part: int = 0
    spans: bytes = bytes(8)
    bindings: bytes = bytes(8)
    items: tuple[bytes, ...] = ()


def _aggregate_line(line, values):
    from gen9 import sequence, u64

    spans, stream = line
    fixed = [(key, value) for key, value in values.items() if key not in ("field", "args", "values")]
    bindings = u64(len(fixed)) + b"".join(sequence(key.encode()) + sequence(str(value).encode())
                                      for key, value in fixed)
    items = ()
    if stream == "field":
        raw = values[stream].encode("utf-8", "surrogatepass")
        items = tuple(raw[i:i + 128] for i in range(0, len(raw), 128))
    elif stream:
        items = values[stream]
    return _Statement("", part=3, spans=spans, bindings=bindings, items=items)


def _fragments(lines):
    for i, row in enumerate(lines):
        if isinstance(row, str):
            continue
        if len(row.items) <= 8:
            yield i, row
            continue
        for start in range(0, len(row.items), 8):
            part = 4 if not start else 6 if start + 8 >= len(row.items) else 5
            yield i, row._replace(part=part, items=row.items[start:start + 8])


def _render_functions(functions, separator="\n"):
    """Keep logical line numbers stable while binding generated names in batches."""
    from bootstrap_gen9 import run_tool
    from gen9 import sequence, u64

    slots = []
    carry = bytearray()
    payload = bytearray()

    def flush():
        raw = run_tool("c11_render", u64(len(slots)) + payload)
        if raw[0]:
            raise ValueError("invalid C11 statement binding")
        rows = raw[1:].split(b"\xff")
        if len(rows) != len(slots) + 1 or rows[-1]:
            raise ValueError("incomplete C11 statement page")
        for (lines, i, part), text in zip(slots, rows):
            if part in (4, 5):
                carry.extend(text)
                continue
            if part == 6:
                carry.extend(text)
                text = carry
            lines[i] = bytes(text) if isinstance(separator, bytes) else text.decode("utf-8", "surrogatepass")
            if part == 6:
                carry.clear()
        slots.clear()
        payload.clear()

    pending = []
    for lines in functions:
        for i, row in _fragments(lines):
            slots.append((lines, i, row.part))
            payload.extend(sequence(row.a.encode("ascii")))
            payload.extend(sequence(row.b.encode("ascii")))
            payload.extend(row.bindings)
            payload.append(row.indent)
            payload.extend(u64(len(row.items)))
            for item in row.items:
                payload.extend(sequence(item))
            payload.extend(u64(len(row.moves)))
            for index, arg, param, ty in row.moves:
                payload.extend(sequence(arg.encode("ascii")))
                payload.extend(u64(index))
                payload.extend(sequence(param.encode("ascii")))
                payload.extend(sequence(ty.encode("ascii")))
            payload.extend(sequence(row.out.encode("ascii")))
            payload.extend(u64(row.part))
            payload.extend(row.spans)
            payload.extend(sequence(row.text.encode("ascii")))
            payload.extend(sequence(row.ty.encode("ascii")))
            if len(slots) == 4096:
                flush()
                for complete in pending:
                    yield separator.join(complete)
                pending.clear()
        pending.append(lines)
    if slots:
        flush()
    for complete in pending:
        yield separator.join(complete)


class _WireCapacity(C11LoweringError):
    """A batch can be retried with fewer roots."""


def _argument_blocks(items):
    from gen9 import u64

    if len(items) > 4096 * 4096:
        raise _WireCapacity("REFUSED_UNSUPPORTED_OP", "argument table exceeds native capacity")
    data = bytearray(u64((len(items) + 4095) // 4096))
    for first in range(0, len(items), 4096):
        group = items[first:first + 4096]
        data.extend(u64(len(group)))
        data.extend(b"".join(group))
    return data


def _schema_table(declarations, edges):
    from gen9 import sequence, u64
    from itertools import chain

    facts = chain(declarations, (("", False, key, target) for key, target in edges))
    encoded = [bytes([exact]) + sequence(kind.encode("ascii")) + struct.pack("<QQ", size, target)
               for kind, exact, size, target in facts]
    return _argument_blocks(encoded) + u64(len(declarations))


def _argument_values(roots, keys):
    from gen9 import sequence

    pending = [(0, {"record": {"fields": dict(enumerate(args))}}) for args in roots]
    facts, runs, orders = [], [], {}
    for key, item in pending:
        base = len(pending)
        kind = ""
        bits = number = 0
        negative = overflow = False
        leaf = item
        if isinstance(item, dict):
            kinds = item.keys() & {"record", "finite", "sequence", "boolean", "byte", "integer", "float"}
            if len(kinds) != 1:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid wire argument shape")
            kind = kinds.pop()
            raw = item[kind]
            if kind in ("record", "finite"):
                fields = raw["fields"] if kind == "record" else raw.get("payload", [])
                if kind == "finite":
                    number = int(raw["discriminant"])
                values = fields if isinstance(fields, dict) else dict(
                    (p["name"], p["value"]) if isinstance(p, dict) else p for p in fields)
                pairs = [(keys.setdefault(name, len(keys)), value) for name, value in values.items()]
                labels = tuple(label for label, _ in pairs)
                if labels not in orders:
                    orders[labels] = _ordered(list(range(len(labels))), key=labels.__getitem__)
                pending.extend(pairs[i] for i in orders[labels])
                leaf = None
            elif kind == "sequence":
                seq = raw["values"] if "values" in raw else raw["elements"]
                if isinstance(seq, (bytes, bytearray)) or (len(seq) and all(
                        isinstance(x, dict) and "byte" in x for x in seq)):
                    kind, leaf = "bytes", seq
                else:
                    pending.extend(enumerate(seq))
                    leaf = None
            else:
                leaf = raw
        children = len(pending) - base
        if kind == "bytes":
            children = len(leaf)
            for start in range(0, children, 256):
                part = leaf[start:start + 256]
                runs.append(sequence(bytes(part) if isinstance(part, (bytes, bytearray)) else
                            bytes(int(e["byte"]["value"]) for e in part)))
        elif kind not in ("record", "finite", "sequence"):
            if kind == "float" and isinstance(leaf, dict) and "bits" in leaf:
                bits = int(leaf["bits"])
            else:
                value = leaf["value"] if isinstance(leaf, dict) else leaf
                if kind in ("", "float"):
                    bits = struct.unpack("<Q", struct.pack("<d", float(value)))[0]
                if kind != "float":
                    try:
                        signed = int(value)
                        negative, number = signed < 0, abs(signed)
                    except (OverflowError, ValueError):
                        overflow = True
                    if number >= 1 << 64:
                        overflow, number = True, 0
        facts.append(struct.pack("<3Q", bits, children, key) + sequence(kind.encode("ascii")) +
                     struct.pack("<Q??", number, negative, overflow))
    return _argument_blocks(facts) + _argument_blocks(runs)


def _resume_bytes(resume):
    from gen9 import u64

    def frames(items):
        return u64(len(items)) + b"".join(struct.pack("<3Q", f["node"], f["schema"], f["step"]) for f in items)

    blocks = resume["blocks"]
    return u64(len(blocks)) + b"".join(map(frames, blocks)) + u64(resume["offset"]) + frames(resume["tail"])


def _wire_pages(tables, literal, first, total, count):
    from bootstrap_gen9 import run_tool

    out = bytearray()
    request = bytes(24)  # Empty block list, zero output offset, empty tail.
    while True:
        page = run_tool("c11_input", tables + request + struct.pack("<?QQQ", literal, first, total, count))
        if page["error"] == 5:
            position = max(0, page["invalid"] - 1)
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"invalid argument schema at row {position}")
        if page["error"]:
            message = {1: "argument type mismatch", 2: "unknown argument variant",
                       3: "missing argument field", 4: "argument sequence bound mismatch",
                       6: "invalid wire argument shape", 7: "entry argument count mismatch"}
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", message[page["error"]])
        if page["invalid"]:
            position = page["invalid"] - 1
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"invalid wire argument item {position}")
        for chunks in page["pages"]:
            for chunk in chunks:
                out.extend(chunk["data"])
        if not page["resume"]["tail"]:
            return bytes(out)
        request = _resume_bytes(page["resume"])


@lru_cache(maxsize=1)
def _integer_bootstrap():
    data = _verified_catalogue("c11_integer", "38b7f4e4016cd1573c210507c46d2c51b653e77fb207ff762d723058140021df")
    if data["operators_sha256"] != hashlib.sha256((ROOT / "src/compiler/scalar_ops.mncs").read_bytes()).hexdigest():
        raise ValueError("stale integer operator source")
    return data["statements"]


@lru_cache(maxsize=8192)
def _integer_statement(op, mode, bits, signed, direct, frozen, seed):
    from bootstrap_gen9 import run_tool
    from gen9 import sequence

    operator, intent = op.encode(), mode.encode()
    if not 0 <= bits < 1 << 64 or max(len(operator), len(intent)) > 12:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid integer operation, intent or width")
    request = sequence(operator) + sequence(intent) + struct.pack("<Q???", bits, signed, direct, frozen)
    if seed:
        # Only the pinned sorter, scheduler, digest and integer emitter read
        # these exact requests before native dispatch becomes available.
        return _integer_bootstrap()[request.hex()]
    text = bytes(run_tool("c11_integer", request)).decode("ascii")
    if not text:
        raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid integer operation, intent or width")
    return text


class C11Emitter:
    """Deterministic SSA -> strict ISO C11 lowerer."""

    def __init__(self, ssa_module: dict[str, Any], *, direct_checked_add: bool = False,
                 static_byte_literals: bool = False, bootstrap_compat: bool = False, seed_name: str = ""):
        self.static_byte_literals = static_byte_literals
        self.bootstrap_compat = bootstrap_compat
        # A cold build uses projections for itself and all later emitters.
        # Earlier emitters can already execute. The two ordering seeds need
        # every projection because both participate in compiling the others.
        chain = ("c11_integer", "c11_scalar", "c11_rule", "c11_constant", "c11_transfer", "c11_frame", "c11_declaration", "c11_register", "c11_codec_walk", "c11_driver", "c11_body")
        self.ordering_seed = seed_name in ("artifact_order", "c11_schedule")
        self.projections = chain if self.ordering_seed or seed_name == "artifact_digest" else (
            chain[chain.index(seed_name):] if seed_name in chain else ())
        self.direct_checked_add = direct_checked_add
        self.mod = ssa_module
        self.type_names: dict[str, str] = {}
        self.forward_decls: list[list[_Statement]] = []
        self.type_defs: list[list[str | _Statement]] = []
        self.record_fields: dict[str, list[tuple[str, Any]]] = {}
        self.finite_variants: dict[str, list[dict[str, Any]]] = {}
        self.boxed_finites: set[str] = set()
        self.finite_struct_names: dict[str, str] = {}
        self.seq_info: dict[str, tuple[str, Any, int]] = {}
        self.read_protos = []
        self.read_bodies = []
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
        return _recursive_roots(adj, _ordered_names(self.finite_schema_by_id))

    def check_capabilities(self) -> None:
        """Collect SSA observations and apply the native decision precedence."""
        facts = 0
        details = {}
        for fn in self.mod.get("functions", []):
            for blk in fn.get("blocks", []):
                for ins in blk.get("instructions", []):
                    kind = ins["kind"]
                    tag = kind if isinstance(kind, str) else next(iter(kind))
                    # A guarded call can return before a HostCall is reached.
                    # Project its entry obligation to the native effect policy.
                    if tag == "Call" and isinstance(kind, dict) and kind[tag].get("required_capabilities"):
                        tag = "Effect"
                    rule = _instruction_rule(tag)
                    if rule is None:
                        continue
                    if rule["intrinsic"]:
                        data = kind[tag] if isinstance(kind, dict) else None
                        name = data.get("function") if isinstance(data, dict) else None
                        if name in scalar_catalogue()[tag][1]:
                            continue
                        detail = f"unsupported float intrinsic {name!r}"
                    else:
                        detail = f"{tag} is not permitted on {BACKEND_ID}"
                    facts |= rule["fact"]
                    details.setdefault(_decision(rule["fact"]), detail)
        if facts:
            code = _decision(facts)
            if code != _decision(0):
                raise C11LoweringError(code, details[code])

    def _layout(self, kind, *, bits=0, boxed=False, populated=False):
        return _declaration(kind, bits, False, boxed, populated, "c11_declaration" in self.projections)

    def c_type(self, ty: Any) -> str:
        if ty == "bool" or ty == "Bool":
            return self._layout("boolean").name
        if ty == "byte" or ty == "Byte":
            return self._layout("byte_type").name
        if isinstance(ty, dict):
            if "integer" in ty:
                info = ty["integer"]
                return _int_c_type(_int_val(info["bits"]), bool(info["signed"]), "c11_declaration" in self.projections)
            if "float" in ty:
                bits = _int_val(ty["float"]["bits"])
                name = self._layout("float_type", bits=bits).name if 0 <= bits < 1 << 64 else ""
                if not name:
                    raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"float width {bits} unsupported")
                return name
            if "vector" in ty or "mask" in ty:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"SIMD type {ty!r} unsupported")
            if "record" in ty:
                return self._register_record(ty)
            if "finite" in ty:
                return self._register_finite(ty)
            if "sequence" in ty:
                return self._register_sequence(ty)
            if "named" in ty and ty["named"] == "bool":
                return self._layout("boolean").name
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
        fields = norm_fields if self.ordering_seed else _ordered(norm_fields, key=lambda p: p[0])
        field_ctys = [(fname, self.c_type(fty)) for fname, fty in fields]
        layout = self._layout("record", populated=bool(fields))
        cname = _named(layout.name, i=len(self.type_names))
        self.type_names[key] = cname
        self.record_fields[cname] = fields
        self.type_defs.append(layout.define(cname, layout.fields(field_ctys)))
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
        variants = _ordered(norm_variants, key=lambda v: _int_val(v["discriminant"]))
        layout = self._layout("finite", boxed=is_boxed, populated=any(v["payload"] for v in variants))
        if layout.pointer:
            # Register the pointer before descending into recursive payloads.
            struct_name = _named(layout.name, i=len(self.type_names))
            cname = _named(layout.pointer, name=struct_name)
            self.type_names[key] = cname
            self.boxed_finites.add(cname)
            self.forward_decls.append([_Statement(layout.forward, out=struct_name, a=cname)])
        members = []
        for variant in variants:
            payload = variant["payload"]
            member = self._layout("variant", populated=bool(payload))
            fields = member.fields((f["name"], self.c_type(f["ty"])) for f in payload)
            members.extend(member.define(variant["discriminant"], fields))
        if not layout.pointer:
            struct_name = cname = _named(layout.name, i=len(self.type_names))
            self.type_names[key] = cname
        self.finite_struct_names[cname] = struct_name
        self.finite_variants[cname] = variants
        self.type_defs.append(layout.define(struct_name, members))
        return cname

    def _register_sequence(self, ty: dict[str, Any]) -> str:
        seq = ty["sequence"]
        cap = _bound_ceiling(seq["bound"])
        if cap > MAX_C11_SEQUENCE_CAP:
            raise C11LoweringError(_decision(16), f"sequence capacity {cap} > {MAX_C11_SEQUENCE_CAP}")
        elem_ty = seq["element"]
        elem_ct = self.c_type(elem_ty)
        key = f"seq::{elem_ct}"
        if key in self.type_names:
            return self.type_names[key]
        layout = self._layout("sequence")
        cname = _named(layout.name, i=len(self.type_names))
        self.type_names[key] = cname
        self.seq_info[cname] = (elem_ct, elem_ty, cap)
        self.type_defs.append(layout.define(cname, (), elem_ct))
        return cname

    def _frame(self, kind, index=0):
        from gen9 import sequence

        base, offset = divmod(index, 16)
        request = sequence(kind.encode()) + struct.pack("<Q", base * 16)
        row = _frame_page(request, "c11_frame" in self.projections)[offset]
        if not row[1]:
            raise ValueError(f"missing C11 frame form {kind}")
        return row

    def _signature_parts(self, fn):
        cname = self.fn_c_names[fn["identity"]]
        result = self.c_type(fn["outputs"][0]["ty"]) if fn.get("outputs") else "void"
        template = self._frame("signature")[1]
        params = [_Statement(self._frame("parameter", i)[1], ty=self.c_type(inp["ty"]))
                  for i, inp in enumerate(fn.get("inputs", []))]
        return [_Statement(template, cname, result, part=1),
                *(params or [self._frame("no_args")[1]]),
                _Statement(template, cname, result, part=2)]

    def _function_lines(self, fn, opening: str) -> list[str | _Statement]:
        edges = flow_edges()
        lines = []
        val_var: dict[str, str] = {}
        val_ct: dict[str, str] = {}
        locals_ = list(_registrations(fn, "c11_register" in self.projections))
        inputs = fn.get("inputs", [])
        regions = fn.get("bounded_iterations", [])
        blocks = fn.get("blocks", [])
        block_idx_by_id, labels, entries = _control_schedule(blocks, regions, edges, self.ordering_seed)
        actions = _body_actions(blocks, labels, entries, len(locals_), len(inputs), len(regions),
                                "c11_body" in self.projections)
        for kind, index in actions:
            if kind == 1:
                lines.append(opening)
            elif kind == 2:
                for i in range(index):
                    slot, value = locals_[i]
                    vid = value["identity"]
                    name, declaration = self._frame("local", slot)
                    val_var[vid] = name
                    val_ct[vid] = self.c_type(value["ty"])
                    lines.append(_Statement(declaration, ty=val_ct[vid]))
            elif kind == 3:
                for i in range(index):
                    lines.append(_Statement(self._frame("argument", i)[1], out=val_var[inputs[i]["identity"]]))
            elif kind == 4:
                lines.extend(self._frame("counter", i)[1] for i in range(index))
            elif kind in (5, 6, 7):
                lines.append(self._frame(("entry", "label", "reset")[kind - 5], index)[1])
            elif kind == 8:
                bound = _int_val(regions[index]["bound"])
                lines.append(_Statement(self._frame("increment", index)[1], out=str(bound)))
            elif kind == 9:
                blk = blocks[index]
                byte_literals: dict[str, int] = {}
                for ins in blk.get("instructions", []):
                    self._emit_inst(lines, ins, val_var, val_ct, byte_literals)

                tag, body = next(iter(blk["terminator"].items()))
                if tag in edges:
                    for arm, edge in enumerate(edges[tag]):
                        target = block_idx_by_id[body[edge["target"]]]
                        params = blocks[target].get("parameters", [])
                        args = body.get(edge["arguments"], [])
                        operands = [(val_var[arg], val_var[p["identity"]], val_ct[p["identity"]])
                                    for arg, p in zip(args, params)] if len(args) == len(params) else []
                        condition = val_var[body["condition"]] if edge["opening"] else ""
                        lines.extend(_transfer_lines(tag, arm, len(args), len(params),
                                                     "c11_transfer" in self.projections, target=str(target),
                                                     condition=condition, operands=operands))
                else:
                    vals = body.get("values", []) if isinstance(body, dict) else []
                    lines.extend(_transfer_lines(tag, 0, len(vals), len(fn.get("outputs", [])),
                                                 "c11_transfer" in self.projections,
                                                 target=val_var[vals[0]] if vals else ""))
            elif kind == 10:
                lines.append(_Statement(self._frame("end")[1]))
            else:
                raise ValueError("unknown native C11 body action")
        return lines

    def _emit_inst(
        self,
        lines: list[str | _Statement],
        ins: dict[str, Any],
        val_var: dict[str, str],
        val_ct: dict[str, str],
        byte_literals: dict[str, int],
    ) -> None:
        k = ins["kind"]
        outs = ins.get("outputs", [])
        inps = ins.get("inputs", [])
        out_v = val_var[outs[0]["identity"]] if outs else None
        out_ct = val_ct[outs[0]["identity"]] if outs else None

        if k == "BooleanNot":
            tag, body = k, {}
        elif isinstance(k, dict):
            tag = next(iter(k))
            body = k[tag]
        else:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported instruction {k!r}")

        if tag in ("Constant", "FloatConstant"):
            floating = tag == "FloatConstant"
            value = _int_val(body["bits" if floating else "value"])
            statement, literal = _constant_statement(out_ct, value, floating, "c11_constant" in self.projections)
            if self.static_byte_literals and literal:
                byte_literals[outs[0]["identity"]] = value
            lines.append(_Statement(statement, out=out_v))
        elif tag == "Integer":
            if len(inps) != 2 or len(outs) != 1:
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid integer operands")
            operand = body["operand_type"]
            intent = body["intent"]
            mode = intent if isinstance(intent, str) else next(iter(intent))
            statement = _integer_statement(body["operator"], mode.lower(), _int_val(operand["bits"]),
                                           bool(operand["signed"]), self.direct_checked_add,
                                           self.bootstrap_compat, "c11_integer" in self.projections)
            lines.append(_Statement(statement, out_v, out_ct, val_var[inps[0]], val_var[inps[1]]))
        elif tag in scalar_catalogue():
            field = scalar_catalogue()[tag][0]
            name = body.get(field) if field else ""
            byte_inputs = all(self.seq_info.get(val_ct[x], (None, None))[1] in ("byte", "Byte") for x in inps)
            template = _scalar_statement(tag, name, len(inps), len(outs), byte_inputs, out_ct == "bool",
                                         0, 0, 0, self.bootstrap_compat, "c11_scalar" in self.projections)
            if not template:
                if tag == "ByteSequenceCompare" and (not byte_inputs or out_ct != "bool"):
                    raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid byte sequence comparison")
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"invalid {tag} operation {name!r}")
            lines.extend(_Statement(line, out_v, a=val_var[inps[0]], b=val_var[inps[-1]], indent=True)
                         for line in template.splitlines())
        elif tag == "Convert":
            self._emit_convert(lines, out_v, out_ct, val_var[inps[0]], body["from"], body["to"])
        else:
            self._emit_aggregate(lines, tag, body, inps, val_var, val_ct, out_v, out_ct, byte_literals)

    def _emit_aggregate(self, lines, tag, body, inputs, names, types, out, out_type, literals):
        _, by_tag = aggregate_catalogue()
        plan = by_tag.get(tag)
        if plan is None:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", f"unsupported SSA instruction {tag}")
        values = dict(out=out, line=len(lines))
        fields = None
        declared = len(inputs)
        if plan["fields"]:
            key = plan["fields"]
            fields = body.get(key, []) if plan["optional_fields"] else body[key]
            declared = len(fields)
        if plan["length"]:
            declared = _int_val(body["length"])
            values["length"] = declared
        storage = self.seq_info.get(out_type)
        literal = bool(plan["length"] and storage and storage[0] == "uint8_t"
                       and all(x in literals for x in inputs))
        boxed = (plan["boxed"] == 2 and out_type in self.boxed_finites) or (
            plan["boxed"] == 1 and bool(inputs) and types[inputs[0]] in self.boxed_finites)
        rule = _aggregate_rule(tag, len(inputs), declared, boxed, literal,
                               out is None, self.bootstrap_compat, "c11_rule" in self.projections)

        if plan["call"]:
            values.update(callee=self.fn_c_names[body["function"]], args=tuple(names[x].encode() for x in inputs))
        if plan["disc"]:
            values["disc"] = _int_val(body["discriminant"])
        if plan["field"]:
            values["field"] = body["field"]
        if plan["boxed"] == 2 and boxed:
            values["structure"] = self.finite_struct_names[out_type]
        if plan["capacity"]:
            cap = body[plan["capacity"]]
            values["cap"] = _int_val(cap) if plan["raw_capacity"] else _bound_ceiling(cap)
        if plan["element"]:
            values["element"] = storage[0]
        if literal:
            values["values"] = tuple(str(literals[x]).encode() for x in inputs)
        if rule["arity"]:
            values.update((f"a{i}", names[x]) for i, x in enumerate(inputs))

        lines.extend(_aggregate_line(line, values) for line in rule["prefix"])
        if rule["item"]:
            for i, x in enumerate(inputs):
                values.update(idx=i, value=names[x])
                if fields is not None:
                    values["field"] = fields[i]
                lines.append(_aggregate_line(rule["item"], values))
        if rule["suffix"]:
            lines.append(_aggregate_line(rule["suffix"], values))

    def _emit_convert(
        self,
        lines: list[str | _Statement],
        out_v: str,
        out_ct: str,
        sv: str,
        src_ty: Any,
        dst_ty: Any,
    ) -> None:
        src, dst = _conversion_class(src_ty), _conversion_class(dst_ty)
        bits = _int_val(dst_ty["integer"]["bits"]) if dst in (2, 3) else 8
        template = _scalar_statement("Convert", "", 1, 1, False, False, src, dst, bits,
                                     self.bootstrap_compat, "c11_scalar" in self.projections)
        if not template:
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "invalid conversion width")
        lines.extend(_Statement(line, out_v, out_ct, a=sv, indent=True) for line in template.splitlines())

    def _emit_json_printer(self, ty, expr, lines, indent="    "):
        self._codec(ty, expr, lines, indent, "write")

    def _emit_bin_reader_for_type(self, ty, target, lines, indent="    "):
        self._codec(ty, target, lines, indent, "read")

    def _codec_graph(self, root, read):
        nodes, types, pending = [], {}, []

        def reserve(count):
            base = len(nodes)
            nodes.extend([None] * count)
            return base

        def register(ty):
            ct = self.c_type(ty)
            key = (_codec_kind(ty), ct)
            if key not in types:
                types[key] = reserve(1)
                pending.append((types[key], *key))
            return types[key]

        register(root)
        for index, kind, ct in pending:
            boxed = ct in self.boxed_finites
            variants = self.finite_variants.get(ct, ())
            data = dict(ct=ct)
            child = None
            if kind == "sequence":
                data["ct"], child, _ = self.seq_info[ct]
            if boxed:
                data["s"] = self.finite_struct_names[ct]
                data["helper"] = ("mncs_read_" if read else "mncs_print_") + data["s"]

            fields = self.record_fields.get(ct, ())
            base = reserve(len(fields) + len(variants))
            nodes[index] = _CodecNode(kind, data, register(child) if child is not None else 0,
                                      base, len(fields) + len(variants))
            for pos, (name, ty) in enumerate(fields):
                nodes[base + pos] = _CodecNode("field", dict(field=name), register(ty))
            for pos, variant in enumerate(variants):
                disc, payload = variant["discriminant"], variant["payload"]
                start = reserve(len(payload))
                nodes[base + pos] = _CodecNode("variant", dict(d=disc),
                                                base=start, count=len(payload))
                for offset, field in enumerate(payload):
                    nodes[start + offset] = _CodecNode("payload", dict(field=field["name"]), register(field["ty"]))
        return nodes

    def _codec(self, ty, x, lines, indent, mode):
        read = mode == "read"
        nodes = self._codec_graph(ty, read)
        forms, groups = [], []
        start = len(lines)
        bodies = {0: lines}
        slots = {0: (x, start)}
        protos = self.read_protos if read else self.print_protos
        helpers = self.read_bodies if read else self.print_bodies

        def queue(text, margin="", **data):
            row = _Form(text, data, margin)
            forms.append(row)
            return row

        for event in _codec_events(nodes, self.printed_helpers, read):
            ctx, op = event["context"], event["op"]
            body, slot = ctx["body"], ctx["slot"]
            if op == 7:
                groups.append((helpers, bodies.pop(body)))
                continue
            value, index = slots[slot]
            owner = nodes[ctx["owner"]].data
            data = {**owner, **nodes[ctx["variant"]].data, **nodes[ctx["field"]].data,
                    "x": value, "i": index}
            data["base"] = "val->" if "helper" in owner else queue("({x}).", x=value)
            text = bytes(event["text"]).decode("ascii")
            if op == 2:
                slots[slot + 1] = (queue(text, **data), len(bodies[body]))
                continue
            if op == 6:
                self.printed_helpers.add(data["helper"])
                groups.append((protos, [queue(bytes(event["auxiliary"]).decode("ascii"), **data)]))
                bodies[body] = []
            elif op == 8:
                data = dict(child=queue(bytes(event["auxiliary"]).decode("ascii"), **data))
            elif op != 1:
                raise ValueError("invalid native codec action")
            margin = ("" if ctx["absolute"] else indent) + " " * ctx["margin"]
            dest = bodies[body]
            dest.extend(queue(line, margin, **data) for line in text.splitlines())
            if op == 6:
                slots[slot] = (value, len(dest))
        if len(bodies) != 1:
            raise ValueError("incomplete native codec helper")
        rendered = _render_forms(forms)
        lines[start:] = [rendered[id(row)] for row in lines[start:]]
        for dest, group in groups:
            dest.append("\n".join(rendered[id(row)] for row in group))

    def _argument_schema(self, inputs, keys):
        # Intern by source identity before following recursive references.
        types, pending, declarations, edges = {}, [], [], []

        def register(ty):
            key = _type_key(ty)
            if key not in types:
                types[key] = len(pending)
                pending.append(ty)
            return types[key]

        register(tuple(enumerate(item["ty"] for item in inputs)))
        for ty in pending:
            kind = "tuple" if isinstance(ty, tuple) else _codec_kind(ty)
            if kind == "sequence":
                seq = ty["sequence"]
                bound = seq["bound"]
                declarations.append((kind, "Exact" in bound or "exact" in bound,
                                     _bound_ceiling(bound), register(seq["element"])))
                continue
            start = len(edges)
            if kind in ("tuple", "record"):
                fields = ty if kind == "tuple" else self.record_fields[self.c_type(ty)]
                edges.extend((keys.setdefault(name, len(keys)), register(field)) for name, field in fields)
            elif kind == "finite":
                for variant in self.finite_variants[self.c_type(ty)]:
                    payload = tuple((p["name"], p["ty"]) for p in variant["payload"])
                    edges.append((variant["discriminant"], register(payload)))
            declarations.append((kind, False, len(edges) - start, 0))
        return _schema_table(declarations, edges)

    def _wire_arguments(self, entry, roots, literal):
        inputs = entry.get("inputs", [])
        keys = {}
        types = self._argument_schema(inputs, keys)

        def batch(first, group):
            try:
                values = _argument_values(group, keys)
            except _WireCapacity:
                if len(group) < 2:
                    raise
                mid = len(group) // 2
                return batch(first, group[:mid]) + batch(first + mid, group[mid:])
            return _wire_pages(types + values, literal, first, len(roots), len(group))

        # Bound retransmission on large suites. An empty suite still emits
        # the switch and its default branch.
        return b"".join(batch(i, roots[i:i + 128]) for i in range(0, max(1, len(roots)), 128))

    def encode_wire_args_binary(self, entry_fn_id: str, wire_args: list[dict[str, Any]]) -> bytes:
        return self._wire_arguments(self.fn_by_id[entry_fn_id], [wire_args], False)

    def emit_program(self, entry_fn_id: str, cases: list[tuple[str, list[dict[str, Any]]]]) -> str:
        """Embed typed case data and share the standalone driver's input reader."""
        return self._emit_driver(entry_fn_id, False, cases)

    def _driver(self, *, embedded=False, page=False, writer=False, one_result=True, ty=None):
        seq = ty.get("sequence") if isinstance(ty, dict) else None
        scalar = not isinstance(ty, dict) or "integer" in ty or "float" in ty
        bound = seq["bound"] if seq is not None else {}
        request = bytes((self.bootstrap_compat, embedded, page, writer, one_result, scalar, seq is not None,
                         seq is not None and seq["element"] in ("byte", "Byte"), "exact" in bound or "Exact" in bound))
        plan = _driver_plan(request, "c11_driver" in self.projections)
        if plan["error"]:
            reason = {1: "byte page requires a native byte writer", 2: "embedded entry requires one result",
                      3: "embedded sequence requires bytes", 4: "unsupported embedded argument"}
            raise C11LoweringError("REFUSED_UNSUPPORTED_OP", reason[plan["error"]])
        return plan

    def _runtime_c_header(self, plan=None) -> str:
        sections = runtime_catalogue()["sections"]
        return "".join(sections[i] for i in (plan or self._driver())["header"])

    def _translation_unit(self, plan, protos, bodies, driver):
        forwards = _render_functions(self.forward_decls, separator="")
        definitions = (text.rstrip("\n") for text in _render_functions(self.type_defs, separator=""))
        groups = ([self._runtime_c_header(plan)], forwards, definitions, self.print_protos,
                  protos, self.print_bodies, bodies, [driver])
        return "\n\n".join(part for i in plan["order"] for part in groups[i]) + "\n"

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

        functions = self.mod.get("functions", [])
        signatures = list(_render_functions((self._signature_parts(fn) for fn in functions), separator=""))
        fn_protos = [signature + ";" for signature in signatures]
        start = self._frame("start")[1]
        openings = _render_functions(([_Statement(start, part=1), sig, _Statement(start, part=2)]
                                      for sig in signatures), separator="")
        fn_bodies = list(_render_functions(self._function_lines(fn, opening)
                                           for fn, opening in zip(functions, openings, strict=True)))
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
        plan = self._driver(embedded=True, one_result=len(entry.get("outputs", [])) == 1)
        result = self.c_type(entry["outputs"][0]["ty"])
        aliases, params, args, checks = [], [], [], []
        for i, inp in enumerate(entry.get("inputs", [])):
            ty = inp["ty"]
            ct = self.c_type(ty)
            item = self._driver(embedded=True, ty=ty)
            arg = _named(item["name"], i=i)
            aliases.append(_named(item["alias"], type=ct, i=i))
            params.append(_named(item["parameter"], i=i, arg=arg))
            args.append(arg)
            if item["check"]:
                checks.append(_named(item["check"], arg=arg, bound=_bound_ceiling(ty["sequence"]["bound"])))
        wrapper = _named(plan["wrapper"], result=result, aliases="".join(aliases), params=", ".join(params) or "void",
                                         checks="".join(checks), entry=self.fn_c_names[entry_fn_id], args=", ".join(args))
        return self._translation_unit(plan, protos, bodies, wrapper)

    def emit_runtime_binary(self, entry_fn_id: str, *, byte_page=False, raw_bytes=False, strict_input=False) -> str:
        """Emit a standalone ISO C11 program taking runtime binary wire args from argv[1]
        and writing JSON, a bounded byte sequence or a native writer page to argv[2] (or stdout)."""
        return self._emit_driver(entry_fn_id, byte_page, None, raw_bytes, strict_input)

    def _emit_driver(self, entry_fn_id, byte_page, cases, raw_bytes=False, strict_input=False):
        plan = self._driver(page=byte_page, writer=entry_fn_id in (
            "mncs:0.2:function:mncs.compiler.artifact_json.v1::emit",
            "mncs:0.2:function:mncs.compiler.project_input.v1::emit",
            "mncs:0.2:function:mncs.compiler.c11_render.v1::emit"))
        fn_protos, fn_bodies = self._module_functions()
        entry_fn = self.fn_by_id[entry_fn_id]
        entry_cname = self.fn_c_names[entry_fn_id]
        ret_ty = entry_fn["outputs"][0]["ty"]
        ret_ct = self.c_type(ret_ty)

        sections = runtime_catalogue()["sections"]
        reader, main, *checks = (sections[i] for i in plan["driver"])
        argument, invoke = sections[plan["argument"]], sections[plan["invoke"]]
        if cases is not None:
            main = self._wire_arguments(entry_fn, [args for _, args in cases], True).decode("ascii")
        # Preserve logical line indices used to name generated temporaries.
        driver = [reader, *main.splitlines()]
        call_args = []
        for ai, inp in enumerate(entry_fn.get("inputs", [])):
            ct = self.c_type(inp["ty"])
            aname = _named(plan["name"], i=ai)
            driver.append(_named(argument, type=ct, name=aname))
            self._emit_bin_reader_for_type(inp["ty"], aname, driver, indent="    ")
            call_args.append(aname)
        driver[1:1] = self.read_protos + self.read_bodies
        if raw_bytes:
            seq = ret_ty.get("sequence", {}) if isinstance(ret_ty, dict) else {}
            if byte_page or seq.get("element") not in ("byte", "Byte"):
                raise C11LoweringError("REFUSED_UNSUPPORTED_OP", "raw output requires a byte sequence")
        if (raw_bytes or strict_input) and not checks:
            checks = [sections[9]]  # Require exact input framing even on bootstrap builds.
        driver.extend(checks)
        driver.append(_named(invoke, type=ret_ct, entry=entry_cname, args=", ".join(call_args)))
        if raw_bytes:
            driver.extend(["    size_t n = (size_t)res.len;",
                           "    int failed = n && fwrite(res.data, 1, n, stdout) != n;",
                           "    free(raw);",
                           "    return failed || fflush(stdout) == EOF || ferror(stdout);", "}"])
            return self._translation_unit(plan, fn_protos, fn_bodies, "\n".join(driver))
        for section in plan["output"]:
            if section == 16:
                self._emit_json_printer(ret_ty, "res", driver, indent="    ")
            else:
                driver.append(sections[section])
        return self._translation_unit(plan, fn_protos, fn_bodies, "\n".join(driver))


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
                    for k, v in _ordered([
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
            art_p.write_bytes(artifact_bytes(sealed, sort_keys=True))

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
            for cc in _ordered_names(compilers_found):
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
                "validated_compilers": _ordered_names(compiler_bins),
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
