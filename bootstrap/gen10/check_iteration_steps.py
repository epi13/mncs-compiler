"""Exact reference execution steps for normally exhausted Commons loop paths."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def fixtures(program, n):
    records = {v["name"]: v for v in program["record_types"]}
    enums = {v["name"]: v for v in program["finite_types"]}

    def seq(items):
        return {"sequence": {"values": items}}

    def value(name):
        if name == "bool":
            return {"boolean": {"value": False}}
        if name in ("u64", "i64"):
            return {"integer": {"value": 0, "type": {"bits": 64, "signed": name == "i64"}}}
        if name.startswith("["):
            return seq([])
        if name in enums:
            enum = enums[name]
            first = enum["variants"][0]
            return {"finite": dict(type_identity=enum["identity"],
                                   variant_identity=first["identity"],
                                   discriminant=first["discriminant"])}
        record = records[name]
        return {"record": dict(type_identity=record["identity"], name=name,
                               fields=[[f["name"], value(f["type"])] for f in record["fields"]])}

    def populated(name, field, item):
        result = value(name)
        pair, = [p for p in result["record"]["fields"] if p[0] == field]
        pair[1] = seq([item] * n)
        return result

    data = seq([{"byte": {"value": 1}}] * n)
    row = populated("PressureQueryRow", "transitions", value("PressureTransitionInput"))
    severity = value("PressureSeverity")
    return {
        "bytes_equal": [data, data],
        "contains_repository": [seq([data] * n), data],
        "advance_pressure_lifecycle": [row, value("PressureLifecycleState")],
        "pressure_lifecycle_projection": [row],
        "profile_matches": [populated("PressureQueryRow", "observation_language_profiles", data), data],
        "severity_matches": [seq([severity] * n), severity],
        "query_pressure_rows": [populated("PressureQueryRequest", "rows", row)],
        "query_pressure_view": [populated("PressureViewRequest", "rows", row)],
    }


def formula(body):
    """From first header entry through the exhausted edge, excluding exit."""
    loop, = body["bounded_iterations"]
    blocks = {b["id"]: b for b in body["blocks"]}
    header, back = loop["header"], loop["backedge"]
    require(loop["body_blocks"] == [back] and loop["body_entry"] == back
            and len({header, back, loop["exit"]}) == 3, "nonlinear traversal")
    head, tail = blocks[header], blocks[back]
    branch = head["terminator"]["conditional_branch"]
    jump = tail["terminator"]["branch"]
    require(branch["then_target"] == back and branch["else_target"] == loop["exit"]
            and jump["target"] == header, "wrong exhaustion path")
    counter = loop["header_counter"]
    pre = blocks[loop["preheader"]]
    start = pre["terminator"]["branch"]
    require(start["target"] == header and head["parameters"][1]["id"] == counter,
            "counter binding")
    length, = [op for op in pre["operations"]
               if any(v["id"] == start["arguments"][1] for v in op["results"])]
    require(length["kind"]["sequence_length"]["bound"] == {"up_to": loop["bound"]},
            "domain length")
    zero, test = head["operations"]
    one, decrement = tail["operations"][-2:]
    word = {"bits": 64, "signed": False}
    for op, number in [(zero, 0), (one, 1)]:
        require(op["kind"] == {"constant": {"type": {"integer": word}, "value": number}},
                "counter constant")
    require(test["kind"] == {"integer_compare": {"operand_type": word, "predicate": "gt"}}
            and test["operands"] == [counter, zero["results"][0]["id"]]
            and branch["condition"] == test["results"][0]["id"], "counter guard")
    require(decrement["kind"] == {"integer": {"operator": "sub", "intent": "checked",
                                              "operand_type": word}}
            and decrement["operands"] == [counter, one["results"][0]["id"]]
            and jump["arguments"][1] == decrement["results"][0]["id"], "counter update")
    calls = [op["kind"]["call"]["function_name"] for op in tail["operations"]
             if "call" in op["kind"]]
    # Each completed reference block charges one step per operation and
    # one for its terminator. Call operations additionally charge the callee.
    fixed = len(head["operations"]) + 1
    return dict(maxTrips=loop["bound"], header=header, body=back, exit=loop["exit"], finalHeader=fixed,
                perTrip=fixed + len(tail["operations"]) + 1, callsPerTrip=calls)


def replay(program, observed, name, n, cost):
    obs = observed["observation"]
    require(observed["validation"]["valid"] and obs["completeness"]["status"] == "complete"
            and not obs["completeness"]["truncated"]
            and observed["execution"]["status"] == "returned", "incomplete execution")
    functions = {f["name"]: f["body"] for f in program["functions"]}
    frames = {f["identity"]: f for f in obs["frames"]}
    root, = [key for key, f in frames.items() if not f.get("parent")]
    paths = {key: [] for key in frames}
    for event in obs["events"]:
        if event["kind"] == "block_enter":
            paths[event["frame"]].append(event["block"].split("::")[-1])
    path = paths[root]
    start = path.index(cost["header"])
    traversal = [cost["header"], cost["body"]] * n + [cost["header"]]
    end = start + len(traversal)
    require(path[start:end+1] == traversal + [cost["exit"]], "wrong trip count or exit")
    require(frames[root]["function"].endswith("::" + name), "wrong root function")
    totals = {}
    calls = []
    nested = outside = 0
    for key, frame in frames.items():
        fn = frame["function"].split("::")[-1]
        blocks = {b["id"]: b for b in functions[fn]["blocks"]}
        totals[key] = sum(len(blocks[b]["operations"]) + 1 for b in paths[key])
    for key in sorted(frames, key=lambda k: frames[k]["depth"], reverse=True):
        if key != root:
            totals[frames[key]["parent"]] += totals[key]
    for key, frame in frames.items():
        if frame.get("parent") == root:
            if frame["call_operation"].split("::")[-2] == cost["body"]:
                calls.append(frame["function"].split("::")[-1])
                nested += totals[key]
            else:
                outside += totals[key]
    require(calls == cost["callsPerTrip"] * n, "unexpected traversal calls")
    blocks = {b["id"]: b for b in functions[name]["blocks"]}
    outside += sum(len(blocks[b]["operations"]) + 1 for b in path[:start] + path[end:])
    local = cost["finalHeader"] + n * cost["perTrip"]
    total = outside + local + nested
    require(total == totals[root] == observed["execution"]["steps"], "step mismatch")
    return dict(trips=n, local=local, nested=nested, outside=outside, total=total)


def equal_length_case(body, cost, n):
    """Compute the call-free equal-length path without a bounded trace."""
    blocks = {b["id"]: b for b in body["blocks"]}
    entry = blocks[body["entry"]]
    left, right, compare = entry["operations"]
    branch = entry["terminator"]["conditional_branch"]
    for op, arg in [(left, "left"), (right, "right")]:
        require("sequence_length" in op["kind"] and op["operands"] == [arg], "length guard")
    require(compare["kind"]["integer_compare"]["predicate"] == "ne"
            and compare["operands"] == [left["results"][0]["id"], right["results"][0]["id"]]
            and branch["condition"] == compare["results"][0]["id"], "wrong length test")
    require(not cost["callsPerTrip"] and 0 <= n <= cost["maxTrips"], "not a leaf traversal")
    outside = [entry]
    target = branch["else_target"]
    while target != cost["header"]:
        require(len(outside) <= len(blocks), "cyclic preheader")
        outside.append(blocks[target])
        target = outside[-1]["terminator"]["branch"]["target"]
    outside.append(blocks[cost["exit"]])
    require("return" in outside[-1]["terminator"] and
            not any("call" in op["kind"] for b in outside for op in b["operations"]), "leaf exit")
    extra = sum(len(b["operations"]) + 1 for b in outside)
    local = cost["finalHeader"] + n * cost["perTrip"]
    return dict(trips=n, local=local, nested=0, outside=extra, total=local + extra)


def check_inclusive(cost, case):
    bounds = cost["inclusive"]
    require(bounds is not None, "missing child frame bounds")
    lo, hi = bounds["minPerTrip"], bounds["maxPerTrip"]
    require(cost["perTrip"] <= lo <= hi and bounds["exactPerTrip"] == (lo == hi),
            "invalid inclusive range")
    fixed, trips = cost["finalHeader"], case["trips"]
    actual = case["local"] + case["nested"]
    require(fixed + trips * lo <= actual <= fixed + trips * hi, "child cost outside prediction")
    require(bounds["ceiling"] == fixed + cost["maxTrips"] * hi, "incorrect inclusive ceiling")


def main(cli, source):
    def run(*args, code=0):
        p = subprocess.run([cli, *args], capture_output=True, timeout=120)
        require(p.returncode == code, (args, p.stderr[:300]))
        return json.loads(p.stdout)

    # An exponentially large dynamic call tree has only 65 static functions.
    # Each fN pays two calls, one addition and one return plus two f(N-1)s.
    with tempfile.TemporaryDirectory() as tmp:
        source_path = Path(tmp) / "depth.mncs"
        lines = ["mncs 0.13;", "module proofs.depth;",
                 "fn f0(x: u64) -> (result: u64) { return x; }"]
        for i in range(1, 65):
            lines.append(f"fn f{i}(x: u64) -> (result: u64) {{ return f{i-1}(x) +% f{i-1}(x); }}")
        depths = [2, 60, 61, 63, 64]
        for n in depths:
            lines.append(f"fn test{n}(x: u64) -> (result: u64) {{ iterate i up_to 2 carrying "
                         f"y: u64 = x {{ next y = f{n}(y); }} return y; }}")
        source_path.write_text("\n".join(lines))
        rows = run("iteration-steps", source_path)["iterations"]
        require(len(rows) == len(depths), "missing call tree costs")
        for row in rows:
            cost = row["formula"]
            n = int(row["function"][4:])
            per_trip = cost["perTrip"] + 5 * 2**n - 4
            ceiling = cost["finalHeader"] + 2 * per_trip
            if ceiling >= 2**64:
                require(cost["inclusive"] is None, "overflowing child estimate")
            else:
                require(cost["inclusive"] == dict(minPerTrip=per_trip, maxPerTrip=per_trip,
                        exactPerTrip=True, ceiling=ceiling), "lost duplicate child call")

    program = json.loads(run("canonicalize", source)["json"])
    loops = {f["name"]: formula(f["body"]) for f in program["functions"]
             if f["body"].get("bounded_iterations")}
    require(len(loops) == 8 and loops.keys() == fixtures(program, 1).keys(), "loop coverage")
    report = run("iteration-steps", source)
    derived = report["iterations"]
    calls = {r["function"]: r["bounds"] for r in report["returningCalls"]}
    require(calls["bytes_equal"]["maxSteps"] == 2828 and
            calls["contains_repository"]["maxSteps"] == 90823, "wrong whole-call maxima")
    require(len(derived) == len(loops) and {r["function"] for r in derived} == loops.keys(),
            "compiler traversal inventory")
    predictions = {r["function"]: r["formula"] for r in derived}
    for row in derived:
        cost = row["formula"]
        require(row["status"] == "DERIVED" and cost["minTrips"] == 0
                and all(cost[k] == v for k, v in loops[row["function"]].items()),
                "compiler and independent cost formulas disagree")
    template = next(f["body"] for f in program["functions"] if f["name"] == "bytes_equal")
    for field in ("header", "backedge"):
        changed = deepcopy(template)
        target = changed["bounded_iterations"][0][field]
        block = next(b for b in changed["blocks"] if b["id"] == target)
        block["operations"][-2]["kind"]["constant"]["value"] += 1
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed.json"
            altered = deepcopy(program)
            next(f for f in altered["functions"] if f["name"] == "bytes_equal")["body"] = changed
            path.write_text(json.dumps(altered))
            altered_costs = run("iteration-steps", path)
            rows = {r["function"]: r for r in altered_costs["iterations"]}
            for call in altered_costs["returningCalls"]:
                if call["function"] in ("bytes_equal", "contains_repository"):
                    require(call["bounds"] is None, "broken countdown supplied whole-call estimate")
            row = rows["bytes_equal"]
            require(row["status"] == "UNKNOWN" and row["formula"] is None, "altered counter accepted")
            caller = rows["contains_repository"]
            require(caller["status"] == "DERIVED" and caller["formula"]["inclusive"] is None,
                    "invalid child countdown leaked into caller cost")
        try:
            formula(changed)
        except ValueError as error:
            require(str(error) == "counter constant", error)
        else:
            raise ValueError("accepted altered countdown")
    with tempfile.TemporaryDirectory() as tmp:
        path, req = Path(tmp) / "program.json", Path(tmp) / "request.json"
        path.write_text(json.dumps(program))
        for n in (1, 2, 0, 256):
            cases = fixtures(program, n)
            if n in (0, 256):
                cases = {"bytes_equal": cases["bytes_equal"]}
            for name, args in cases.items():
                request = dict(schema_version="0.1", arguments=args, step_budget=100000,
                               target=dict(module="commons.pressure.lifecycle", function=name))
                req.write_text(json.dumps(request))
                if n == 256:
                    case = equal_length_case(template, loops[name], n)
                    expected = [{"boolean": {"value": True}}]
                else:
                    obs = run("observe", path, req, "--capture", "bounded", "--max-events", "4096",
                              "--max-values", "2048", "--max-value-bytes", "65536")
                    case = replay(program, obs, name, n, loops[name])
                    expected = obs["execution"]["returned"]
                    if name == "bytes_equal":
                        require(case == equal_length_case(template, loops[name], n), "leaf mismatch")
                check_inclusive(predictions[name], case)
                require(calls[name]["minSteps"] <= case["total"] <= calls[name]["maxSteps"],
                        "whole-call bounds missed " + name)
                for delta in (0, 1):
                    budget = case["total"] - delta
                    req.write_text(json.dumps(dict(request, step_budget=budget)))
                    result = run("execute", path, req, code=delta)
                    require(result["steps"] == budget and result["status"] ==
                            ("budget_exhausted" if delta else "returned"), "wrong budget boundary")
                    if not delta:
                        require(result["returned"] == expected, "changed result")
                loops[name].setdefault("cases", []).append(case)
    print(json.dumps(dict(scope="reference steps on normal exhaustion", loops=loops),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
