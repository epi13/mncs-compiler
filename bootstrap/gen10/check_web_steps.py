"""Compare derived local charges with complete Web call trees and budget boundaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_iteration_steps import check_inclusive, replay, require


def run(*args, code=0):
    p = subprocess.run([sys.argv[1], *args], capture_output=True, timeout=120)
    require(p.returncode == code, (args, p.stdout[:300], p.stderr[:200]))
    return json.loads(p.stdout)


def fixtures(program):
    def number(x):
        return {"integer": {"value": x, "type": {"bits": 64, "signed": False}}}

    def seq(values):
        return {"sequence": {"values": values}}

    def data(text):
        return seq([{"byte": {"value": c}} for c in text])

    def record(name, **fields):
        ty, = [t for t in program["record_types"] if t["name"] == name]
        return {"record": dict(type_identity=ty["identity"], name=name,
                               fields=[[f["name"], fields[f["name"]]] for f in ty["fields"]])}

    zero, one, three = map(number, [0, 1, 3])
    buf = data(b"a=b")
    if program["module"] == "web.router.v1":
        route = record("Route", handler=one, has_param={"boolean": {"value": False}},
                       method=zero, pattern=data(b"a" + bytes(31)), pattern_len=one, prefix_len=one)
        table = record("RouteTable", count=one, routes=seq([route] * 16))
        return {"prefix_eq": (3, [route, buf, three, zero, one]),
                "param_match": (3, [route, buf, three, zero, three]),
                "route_match": (16, [table, buf, three, zero, zero, one])}
    return {"token_valid": (3, [data(b"GET"), zero, three, three]),
            "key_eq": (3, [buf, three, zero, one, data(b"a"), one]),
            "pairs_valid": (3, [buf, three, zero, three]),
            "query_value": (3, [buf, three, zero, three, data(b"a"), one]),
            "split_target": (3, [data(b"/ab"), zero, three, three])}


def predict_token_budget(program, cost, path, req):
    # The pinned valid one-byte window takes the false edge of every
    # rejecting guard. Count its non-loop blocks without observing a call.
    body, = [f["body"] for f in program["functions"] if f["name"] == "token_valid"]
    blocks = {b["id"]: b for b in body["blocks"]}
    current = body["entry"]
    outside = []
    while current != cost["header"]:
        require(len(outside) < len(blocks), "cyclic preheader")
        block = blocks[current]
        outside.append(block)
        term = block["terminator"]
        current = (term["branch"]["target"] if "branch" in term
                   else term["conditional_branch"]["else_target"])
    outside.append(blocks[cost["exit"]])
    require("return" in outside[-1]["terminator"] and
            not any("call" in op["kind"] for b in outside for op in b["operations"]), "extra call")
    bounds = cost["inclusive"]
    require(bounds["exactPerTrip"] and bounds["minPerTrip"] == bounds["maxPerTrip"] == 80,
            "expected exact token helper cost")
    predicted = sum(1 + len(b["operations"]) for b in outside) + bounds["ceiling"]
    n = cost["maxTrips"]
    args = [{"sequence": {"values": [{"byte": {"value": 65}}] * n}}]
    args += [{"integer": {"type": {"bits": 64, "signed": False}, "value": x}} for x in (0, 1, n)]
    for delta in (0, 1):
        budget = predicted - delta
        req.write_text(json.dumps(dict(schema_version="0.1", arguments=args, step_budget=budget,
            target=dict(module=program["module"], function="token_valid"))))
        result = run("execute", path, req, code=delta)
        require(result["steps"] == budget and result["status"] ==
                ("budget_exhausted" if delta else "returned"), "wrong predicted token budget")
        if not delta:
            require(result["returned"] == [{"boolean": {"value": True}}], "wrong token result")
    return predicted


def main(web, directory):
    cases = {}
    path, req = directory / "program.json", directory / "request.json"
    for module in ("method", "query", "uri", "router"):
        source = Path(web) / "src" / "web" / (module + ".mncs")
        program = json.loads(run("canonicalize", source)["json"])
        path.write_text(json.dumps(program))
        report = run("iteration-steps", path)
        require(report["scope"] == "exhausted_reference_frame", "wrong budget scope")
        inputs = fixtures(program)
        for row in report["iterations"]:
            name, cost = row["function"], row["formula"]
            require(row["status"] == "DERIVED" and name not in cases, name)
            if name == "token_valid":
                predicted = predict_token_budget(program, cost, path, req)
            n, args = inputs[name]
            lo, hi = (16, 16) if name == "route_match" else (0, 1024)
            require((cost["minTrips"], cost["maxTrips"]) == (lo, hi), "capacity as length")
            require(cost["localCeiling"] == cost["finalHeader"] + hi * cost["perTrip"], name)
            request = dict(schema_version="0.1", arguments=args, step_budget=100000,
                           target=dict(module=program["module"], function=name))
            req.write_text(json.dumps(request))
            obs = run("observe", path, req, "--capture", "bounded", "--max-events", "4096",
                      "--max-values", "2048", "--max-value-bytes", "65536")
            case = replay(program, obs, name, n, cost)
            check_inclusive(cost, case)
            for delta in (0, 1):
                budget = case["total"] - delta
                req.write_text(json.dumps(dict(request, step_budget=budget)))
                result = run("execute", path, req, code=delta)
                require(result["steps"] == budget and result["status"] ==
                        ("budget_exhausted" if delta else "returned"), name)
                if not delta:
                    require(result["returned"] == obs["execution"]["returned"], name)
            cases[name] = dict(formula=cost, observed=case)
    cases["token_valid"]["fullBufferBudget"] = predicted
    require(len(cases) == 8, "missing Web traversal")
    print(json.dumps(cases, indent=2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(sys.argv[2], Path(tmp))
