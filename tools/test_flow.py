#!/usr/bin/env python3
"""CFG/typed-expression differential against the pinned Rust Stage-0 oracle.

The native flow module consumes the existing declaration tree and proof.
Python only moves request values and compares emitted facts with the oracle.
"""
from probe_paths import select_backend
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP_TARGET = Path(os.environ.get("MNCS_BOOTSTRAP_TARGET_DIR", ROOT / ".bootstrap" / "target"))
os.chdir(ROOT)
OUT = ROOT / ".build"
OUT.mkdir(exist_ok=True)

os.environ["MNCS_PROBE_MODULES"] = "source,lexer,parser,segment,decl,flow"
os.environ["MNCS_PROBE_EXECUTION_MODULES"] = "mncs.compiler.flow.v1"
os.environ.setdefault("MNCS_PROBE_BACKEND", select_backend(ROOT, "flow"))


def blob(data):
    return {"sequence": {"values": [{"byte": {"value": n}} for n in data]}}


# CP-0021: flow entry points consume the logical paged source; this suite
# transports each case as one canonical single-page composition.
PAGE_BOUND = 1024
STRIDE_BOUND = 1024


def integer(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def pages_value(chunks):
    return {"sequence": {"values": [blob(chunk) for chunk in chunks]}}


def logical_args(data, stride=STRIDE_BOUND):
    total = len(data)
    assert total <= STRIDE_BOUND
    pages = [data] if total else []
    return [pages_value(pages), integer(stride), integer(total)]


def decode(value):
    if "record" in value:
        return {key: decode(item) for key, item in value["record"]["fields"]}
    if "finite" in value:
        finite = value["finite"]
        return {
            "$v": finite["discriminant"],
            "$p": {key: decode(item) for key, item in finite.get("payload", [])},
        }
    if "sequence" in value:
        return [decode(item) for item in value["sequence"]["values"]]
    if "boolean" in value:
        return value["boolean"]["value"]
    return next(iter(value.values()))["value"]


def flist(value, cons=1):
    result = []
    while value["$v"] == cons:
        result.append(value["$p"]["head"])
        value = value["$p"]["tail"]
    assert value["$v"] == 0, value
    return result


class Probe:
    def __init__(self):
        source_bound = max(len(source.encode()) for _, source, _, _, _ in CASES)
        lengths = [source_bound]
        env = os.environ.copy()
        if env.get("MNCS_PROBE_BACKEND") == "reference_interpreter":
            env.pop("MNCS_PROBE_BACKEND", None)
        env["MNCS_PROBE_GENERIC_SEEDS"] = json.dumps([
            {
                "module": "mncs.compiler.flow.v1",
                "function": "lower_unit",
                "type_arguments": [{"kind": "nat", "value": PAGE_BOUND}, {"kind": "nat", "value": STRIDE_BOUND}],
            }
            for length in lengths
        ])
        env.setdefault('MNCS_PROBE_CACHE_DIR', str(ROOT / '.build' / 'probe-cache'))
        self.proc = subprocess.Popen(
            [os.environ.get("MNCS_PROBE_BIN", str(BOOTSTRAP_TARGET / "release" / "mncs-compiler-stage0-probe"))],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env=env,
        )
        self.digest = hashlib.sha256()
        self.requests = 0
        self.steps = []

    def send(self, request):
        self.proc.stdin.write(json.dumps(request) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        assert line, f"Stage-0 probe terminated: {self.proc.poll()}"
        result = json.loads(line)
        # Semantic-only digest: execution responses digest returned values;
        # status responses digest topology counts; oracle responses are
        # backend-independent and digest whole. Backend names, artifact
        # identities, and step counts are recorded separately.
        if 'returned' in result:
            payload = result['returned']
        elif 'retained_sessions' in result:
            payload = {'modules': result.get('modules'), 'retained_sessions': result['retained_sessions']}
        else:
            payload = result
        self.digest.update(json.dumps([request, payload], sort_keys=True).encode())
        self.requests += 1
        return result

    def run(self, source):
        raw = source.encode()
        request = {
            "schema_version": "0.1",
            "target": {"module": "mncs.compiler.flow.v1", "function": "lower_unit"},
            "arguments": logical_args(raw),
            "type_arguments": [{"kind": "nat", "value": PAGE_BOUND}, {"kind": "nat", "value": STRIDE_BOUND}],
            "step_budget": 8_000_000,
        }
        result = self.send(request)
        assert result["status"] == "returned", result
        self.steps.append(result["steps"])
        return decode(result["returned"][0])

    def close(self):
        self.proc.stdin.close()
        assert self.proc.wait(timeout=60) == 0


CASES = [
    (
        "fallthrough_join",
        "mncs 0.18; module pressure.flow; fn f(x: bool) -> (r: u64) { let y: u64 = 1; if x { return y; } return 2; }",
        0,
        (1, 2),
        0,
    ),
    (
        "multiple_functions",
        "mncs 0.18; module pressure.flow; fn f(x: bool) -> (r: u64) { if x { return 1; } return 2; } fn g() -> (r: bool) { return true; }",
        0,
        (1, 3),
        0,
    ),
    (
        "unreachable_join",
        "mncs 0.18; module pressure.flow; fn f(x: bool) -> (r: u64) { if x { return 1; } else { return 2; } return 3; }",
        1,
        None,
        0,
    ),
    (
        "nested_unreachable_joins",
        "mncs 0.18; module pressure.flow; fn f(x: bool, y: bool) -> (r: u64) { if x { if y { return 1; } else { return 2; } } else { return 3; } return 4; }",
        2,
        None,
        0,
    ),
    (
        "bounded_iteration_counted",
        "mncs 0.18; module pressure.flow; fn f() -> (r: u64) { iterate i up_to 4 carrying state: u64 = 0 { next state = state + 1; } return state; }",
        0,
        None,
        1,
    ),
    (
        "bounded_iteration_sequence",
        "mncs 0.18; module pressure.flow; fn f(source: [byte; up_to 8]) -> (r: u64) { iterate i over source carrying total: u64 = 0 { let item: u64 = source[i] as u64; next total = item; } return total; }",
        0,
        None,
        1,
    ),
    (
        "nested_bounded_iteration",
        "mncs 0.18; module pressure.flow; fn f() -> (r: u64) { iterate i up_to 4 carrying outer: u64 = 0 { iterate j up_to 2 carrying inner: u64 = outer { next inner = inner; } next outer = inner; } return outer; }",
        0,
        None,
        2,
    ),
]


def oracle_diagnostics(items):
    return sorted(
        (item["code"], item["span"]["start"], item["span"]["end"])
        for item in items
        if item["code"].startswith(("MNE", "MNB"))
    )


def native_diagnostics(items):
    return sorted((f"MNB{item['code']:03}", item["start"], item["end"]) for item in flist(items))


def graph_shape(flow):
    assert flow["proof"]["ok"] is True
    functions = flist(flow["functions"])
    assigned_ops = []
    all_blocks = []
    elided_typed_expressions = 0
    elided_typed_operations = 0
    for fn in functions:
        blocks = flist(fn["blocks"])
        assert fn["verified"] is True
        assert fn["block_count"] == len(blocks)
        ids = [block["id"] for block in blocks]
        assert sorted(ids) == list(range(len(blocks))), ids
        known = set(ids)
        all_blocks.extend(blocks)
        for block in blocks:
            expressions = flist(block["expressions"])
            typed_operations = 0
            for expression in expressions:
                ops = flist(expression["ops"])
                assert expression["op_count"] == len(ops) and ops, expression
                assert expression["start"] <= expression["end"]
                assert expression["role"] in (1, 2, 3, 4, 5, 6)
                assigned_ops.append(expression["ops"])
                for op in ops:
                    assert expression["start"] <= op["$p"]["start"] <= op["$p"]["end"] <= expression["end"], (expression, op)
                typed_operations += len(ops)
            assert block["instructions"] == typed_operations, block
            if block["kind"] == 1:
                assert block["succ_count"] == 2
                assert block["succ0"] in known and block["succ1"] in known
                if block["is_iteration_header"]:
                    assert expressions == []
                    assert (block["iteration_start"], block["iteration_end"]) == (block["term_start"], block["term_end"])
                else:
                    assert expressions and expressions[-1]["role"] == 2
                    assert (expressions[-1]["start"], expressions[-1]["end"]) == (block["term_start"], block["term_end"])
            elif block["kind"] == 2:
                assert block["succ_count"] == 1 and block["succ0"] in known
                if block["is_iteration_backedge"]:
                    assert block["succ0"] == block["iteration_header_id"]
                    assert (block["iteration_start"], block["iteration_end"]) in {
                        (header["iteration_start"], header["iteration_end"])
                        for header in blocks if header["is_iteration_header"] and header["id"] == block["iteration_header_id"]
                    }
            else:
                assert block["kind"] in (3, 4) and block["succ_count"] == 0
                if block["kind"] == 3:
                    assert expressions and expressions[-1]["role"] == 3
                    assert (expressions[-1]["start"], expressions[-1]["end"]) == (block["term_start"], block["term_end"])
        for expression in flist(fn.get("elided_expressions", [])):
            ops = flist(expression["ops"])
            assert expression["role"] == 6 and expression["op_count"] == len(ops) and ops, expression
            assert expression["start"] <= expression["end"]
            for op in ops:
                assert expression["start"] <= op["$p"]["start"] <= op["$p"]["end"] <= expression["end"], (expression, op)
            assigned_ops.append(expression["ops"])
            elided_typed_expressions += 1
            elided_typed_operations += len(ops)
    proof_ops = flist(flow["proof"]["tops"])
    canonical_ops = lambda values: sorted(json.dumps(value, sort_keys=True) for value in values)
    assert canonical_ops(assigned_ops) == canonical_ops(proof_ops), (len(assigned_ops), len(proof_ops))
    return {
        "functions": len(functions),
        "blocks": len(all_blocks),
        "branches": sum(block["kind"] == 1 for block in all_blocks),
        "jumps": sum(block["kind"] == 2 for block in all_blocks),
        "returns": sum(block["kind"] == 3 for block in all_blocks),
        "typed_expressions": sum(len(flist(block["expressions"])) for block in all_blocks),
        "typed_operations": sum(block["instructions"] for block in all_blocks),
        "elided_typed_expressions": elided_typed_expressions,
        "elided_typed_operations": elided_typed_operations,
        "iteration_headers": sum(block["is_iteration_header"] for block in all_blocks),
        "iteration_backedges": sum(block["is_iteration_backedge"] for block in all_blocks),
        "unreachable_sink_blocks": sum(block["kind"] == 4 and not block["reachable"] for block in all_blocks),
    }


def suite():
    probe = Probe()
    results = []
    try:
        execution_status = probe.send({"execution_status": True})
        if execution_status.get("backend") == "cranelift":
            assert execution_status["retained_sessions"] == 1, execution_status
        source_bound = max(len(source.encode()) for _, source, _, _, _ in CASES)
        cases = [
            (name, source.ljust(source_bound), expected_mnb_count, expected_shape, expected_iterations)
            for name, source, expected_mnb_count, expected_shape, expected_iterations in CASES
        ]
        for name, source, expected_mnb_count, expected_shape, expected_iterations in cases:
            native1 = probe.run(source)
            native2 = probe.run(source)
            assert native1 == native2, name
            oracle1 = probe.send({"elaborate": source})
            oracle2 = probe.send({"elaborate": source})
            assert oracle1 == oracle2, name
            got = native_diagnostics(native1["diagnostics"])
            want = oracle_diagnostics(oracle1)
            assert got == want, (name, got, want)
            assert len(want) == expected_mnb_count, (name, want, expected_mnb_count)
            assert all(code == "MNB038" and start == 0 and end == len(source) for code, start, end in want), (name, want)
            assert native1["graph_ok"] is True
            assert native1["valid"] is (expected_mnb_count == 0)
            shape = graph_shape(native1)
            if expected_shape:
                assert (shape["branches"], shape["returns"]) == expected_shape, (name, shape)
                ssa1 = probe.send({"ssa": source})
                ssa2 = probe.send({"ssa": source})
                assert ssa1 == ssa2, name
                ssa = ssa1["ssa"]
                assert ssa is not None, ssa1
                ref_fns = ssa["functions"]
                ref_shape = {
                    "branches": sum("ConditionalBranch" in block["terminator"] for fn in ref_fns for block in fn["blocks"]),
                    "returns": sum("Return" in block["terminator"] for fn in ref_fns for block in fn["blocks"]),
                }
                assert (shape["branches"], shape["returns"]) == (
                    ref_shape["branches"], ref_shape["returns"]
                ), (name, shape, ref_shape)
            stage0_iterations = []
            if expected_iterations:
                ssa1 = probe.send({"ssa": source})
                ssa2 = probe.send({"ssa": source})
                assert ssa1 == ssa2, name
                assert ssa1.get("ssa") is not None, (name, ssa1)
                stage0_iterations = [
                    loop for function in ssa1["ssa"]["functions"]
                    for loop in function.get("bounded_iterations", [])
                ]
                assert len(stage0_iterations) == expected_iterations, (name, stage0_iterations)
                assert shape["iteration_headers"] == expected_iterations, (name, shape)
                assert shape["iteration_backedges"] == expected_iterations, (name, shape)
            results.append(
                {
                    "case": name,
                    "diagnostics": got,
                    "native_graph": shape,
                    "stage0_ssa_shape": expected_shape,
                    "stage0_bounded_iterations": [
                        {"bound": loop.get("bound"), "domain": loop.get("domain"), "has_header": bool(loop.get("header")), "has_backedge": bool(loop.get("backedge"))}
                        for loop in stage0_iterations
                    ],
                    "deterministic_repetitions": 2,
                }
            )
        return {
            "requests": probe.requests,
            "result_sha256": probe.digest.hexdigest(),
            "execution_steps_total": sum(probe.steps),
            "execution_steps_max": max(probe.steps),
            "execution_mode": ("retained_" + (execution_status["backend"] or "unknown")) if execution_status["retained_sessions"] else "reference_interpreter",
            "retained_execution_sessions": execution_status["retained_sessions"],
            "cases": results,
        }
    finally:
        probe.close()


if __name__ == "__main__":
    started = time.monotonic()
    result = suite()
    report = {
        "schema_version": 1,
        "stage0_revision": json.loads(Path("mncs-language.lock.json").read_text())["revision"],
        "stage0_reference_mode": os.environ.get("MNCS_PROBE_REFERENCE_MODE", "locked"),
        "source_profile": "0.18",
        "identical_native_repetitions": 2,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "scope": "MNCS typed expression operations assigned to CFG blocks and join reachability vs current Rust Stage-0 diagnostics and SSA control shape",
        **result,
    }
    (OUT / "flow-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
