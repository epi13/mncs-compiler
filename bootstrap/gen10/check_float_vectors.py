"""Exercise Numerics P-010 and compare exact IEEE-754 lane bits."""
from collections import Counter
import json
import operator
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def real(x):
    return {"float": {"bits": struct.unpack(">Q", struct.pack(">d", x))[0], "type": {"bits": 64}}}


def vector(xs):
    return {"vector": {"values": [real(x) for x in xs]}}


def words(xs):
    return {"vector": {"values": [
        {"integer": {"value": x, "type": {"bits": 32, "signed": False}}} for x in xs
    ]}}


def index(i):
    return {"integer": {"value": i, "type": {"bits": 64, "signed": False}}}


def case(name, fn, args, answer=None):
    return dict(id=name, request=dict(schema_version="0.1", target=dict(module="fvec.probe", function=fn),
                                     arguments=args, step_budget=16384),
                expected_status="runtime_failure" if answer is None else "returned",
                expected=[] if answer is None else [answer])


def run(source, tests):
    corpus = root / (source.stem + ".json")
    corpus.write_text(json.dumps(dict(schema_version="0.2", name=source.stem, cases=tests)))
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        proc = subprocess.run([sys.argv[1], "experiment", "run", source, "--backend", backend,
                               "--corpus", corpus, "--output-dir", root / backend / source.stem],
                              capture_output=True, timeout=180)
        report = json.loads(proc.stdout)
        if not isinstance(report, dict) or report.get("backend", {}).get("name") != backend:
            raise SystemExit((backend, str(report)[:800], proc.stderr[:400]))
        pending = {t["id"]: t for t in tests}
        for row in report["cases"]:
            test = pending.pop(row["case_id"])
            if row["status"] != test["expected_status"] or row["returned"] != test["expected"]:
                raise SystemExit((backend, row["case_id"], row["status"], row["returned"], row.get("failure_reason")))
        if pending or proc.returncode:
            raise SystemExit((backend, pending.keys(), proc.returncode, proc.stderr[:500]))
        print(backend, source.stem, len(tests), "passed", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = Path(__file__).with_name("float_vectors.mncs")
    a = [-0.0, 5e-324, -3.25, 2.5]
    b = [0.0, -5e-324, 1.5, 7.0]
    args = root / "typed.json"
    values = [1.5, -0.0, 0.25, -3.0]
    args.write_text(json.dumps([{"vector": {"values": [{"float": {"value": x}} for x in values]}},
                                {"float": {"value": 2.0}}]))
    call = json.loads(subprocess.check_output([
        sys.argv[1], "call", source, "--module", "fvec.probe", "--function", "scale",
        "--args", args], timeout=60))["call"]
    if call["returned"] != [vector([2*x for x in values])]:
        raise SystemExit(call)
    first = [case("first", "first_lane", [vector(a)], real(a[0]))]
    if len(sys.argv) > 2:
        run(Path(sys.argv[2]), first)
    tests = first + [
        case("packed", "integers", [words([2**32-1, 2, 3, 4]), words([1, 2, 3, 4])],
             words([0, 4, 6, 8])),
        case("build", "build", [real(a[0]), real(a[1])], vector([a[0], a[1], a[1], a[0]])),
        case("scale", "scale", [vector(a), real(-2)], vector([-2*x for x in a])),
        case("add", "add", [vector(a), vector(b)], vector([x+y for x, y in zip(a, b)])),
        case("difference", "difference", [vector(a), vector(b)], vector([x-y for x, y in zip(a, b)])),
        case("mask", "choose", [{"mask": {"lanes": [True, False, False, True]}}, vector(a), vector(b)],
             vector([a[0], b[1], b[2], a[3]])),
    ]
    for i in range(4):
        tests.append(case(f"lane{i}", "lane", [vector(a), index(i)], real(a[i])))
        tests.append(case(f"update{i}", "update", [vector(a), index(i), real(9)],
                          vector(a[:i] + [9] + a[i+1:])))
        large = a.copy()
        large[i] = sys.float_info.max
        tests.append(case(f"overflow{i}", "scale", [vector(large), real(2)]))
    tests.append(case("past_end", "lane", [vector(a), index(4)]))
    tests.append(case("bad_update", "update", [vector(a), index(4), real(9)]))
    tests.extend([
        case("order", "sum", [vector([1e30, 1, -1e30, 2])], real(2)),
        case("sum_overflow", "sum", [vector([sys.float_info.max]*2 + [-sys.float_info.max, 0])]),
        case("min", "smallest", [vector(a)], real(-3.25)),
        case("max", "largest", [vector(b)], real(7)),
        case("min_zero", "smallest", [vector([-0., 0., 1., 2.])], real(-0.)),
        case("max_zero", "largest", [vector([0., -0., -1., -2.])], real(0.)),
    ])
    for predicate in ("eq", "ne", "lt", "le", "gt", "ge"):
        compare = getattr(operator, predicate)
        mask = {"mask": {"lanes": [compare(x, y) for x, y in zip(a, b)]}}
        tests.append(case(predicate, "cmp_" + predicate, [vector(a), vector(b)], mask))
    tests.extend([
        case("minimum", "minimum", [vector(a), vector(b)], vector(list(map(min, a, b)))),
        case("maximum", "maximum", [vector(a), vector(b)], vector(list(map(max, a, b)))),
        case("blend", "blend", [vector(a), vector(b)],
             vector([x if x < y else y for x, y in zip(a, b)])),
    ])
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    checks = Counter((r["subject"].split("::")[1], r["status"]) for r in rows
                     if ":float-finite:" in r["identity"])
    # Comparisons also require finite inputs. Each binary operation has
    # four checked lanes and each left fold has three checked steps.
    binary = ("scale", "add", "difference", "minimum", "maximum", "blend",
              "cmp_eq", "cmp_ne", "cmp_lt", "cmp_le", "cmp_gt", "cmp_ge")
    expected = Counter({(name, "UNKNOWN"): 4 for name in binary})
    expected.update({(name, "UNKNOWN"): 3 for name in ("sum", "smallest", "largest")})
    if checks != expected:
        raise SystemExit(checks)
    for operation in ("vec_add_wrap(v, v)", "vec_mul_sat(v, v)", "reduce_sum_wrap(v)"):
        bad = root / "invalid.mncs"
        ty = "f64" if operation.startswith("reduce") else "vec<f64, 4>"
        bad.write_text(f"mncs 0.16; module bad.probe; fn bad(v: vec<f64, 4>) -> (result: {ty}) "
                       f"{{ return {operation}; }}")
        denied = subprocess.run([sys.argv[1], "obligations", bad], capture_output=True, timeout=60)
        if not denied.returncode or not any(r["code"] == "MNE209" for r in json.loads(denied.stdout)):
            raise SystemExit(operation)
    # Raw corpus values can carry nonfinite bits. Arithmetic and
    # comparisons must trap even when only the last lane is affected.
    for i, x in enumerate([float("inf"), float("-inf"), float("nan")]):
        v = vector([0, 1, 2, x])
        tests.extend([case(f"bad{i}", "scale", [v, real(1)]),
                      case(f"bad_cmp{i}", "cmp_eq", [v, v]),
                      case(f"bad_min{i}", "smallest", [v])])
    run(source, tests)
