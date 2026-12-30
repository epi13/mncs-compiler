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


def case(name, fn, args, answer=None, *, module="fvec.probe"):
    return dict(id=name, request=dict(schema_version="0.1", target=dict(module=module, function=fn),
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

    source = Path(__file__).with_name("lane_ranges.mncs")
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    expected = Counter()
    for name, count in {"scale": 5, "masked": 1, "unbounded": 1, "replaced": 1,
                        "untouched": 1, "sum": 3, "past": 3, "blend": 3}.items():
        expected[name, "float-finite", "PASS"] = count
    for name in ("wider", "original", "possible", "bad_blend", "overflow"):
        expected[name, "float-finite", "UNKNOWN"] = 1
    for name in ("scale", "masked", "wider", "untouched", "possible", "sum", "packed", "overflow"):
        expected[name, "vector-lane-bounds", "PASS"] = 1
    for name in ("unbounded", "past"):
        expected[name, "vector-lane-bounds", "UNKNOWN"] = 1
    actual = Counter()
    for row in rows:
        kind = row["identity"].split(":")[-2]
        if kind not in ("float-finite", "vector-lane-bounds"):
            continue
        actual[row["subject"].split("::")[1], kind, row["status"]] += 1
        if bool(row["fallback"]) != (row["status"] == "UNKNOWN"):
            raise SystemExit(row)
    if actual != expected:
        raise SystemExit((expected - actual, actual - expected))
    verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
    if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
            verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
        raise SystemExit("Vector verification disagrees with obligations")

    # A self-contained safe consumer must verify cleanly. Widening the
    # mask by one bit must reopen just its lane bound.
    safe = root / "scale.mncs"
    scale, marker, _ = source.read_text().partition("\nfn masked(")
    if not marker or scale.count("i & 3") != 1:
        raise SystemExit("Missing scale proof fixture")
    for mask, code in ((3, 0), (7, 1)):
        safe.write_text(scale.replace("i & 3", f"i & {mask}"))
        result = subprocess.run([sys.argv[1], "verify", safe], capture_output=True, timeout=60)
        unknown = [r["obligation"].split(":")[-2] for r in json.loads(result.stdout)
                   if r["status"] != "PASS"]
        if result.returncode != code or unknown != (["vector-lane-bounds"] if code else []):
            raise SystemExit((mask, result.returncode, unknown))

    tests = []

    def lane(fn, args, answer=None):
        tests.append(case(f"{fn}_{len(tests)}", fn, args, answer, module="proofs.lanes"))

    huge = real(sys.float_info.max)
    for i in (0, 1, 2, 3, 4, 2**64 - 1):
        arg = index(i)
        lane("scale", [arg], real(2 * (1 + i % 4) + 1))
        lane("masked", [arg, huge], real(2 + i % 2))
        lane("wider", [arg, huge], None if i % 3 == 2 else real(2 * (1 + i % 3)))
        lane("unbounded", [arg], real(3) if i < 4 else None)
        lane("untouched", [arg, huge], real(3))
        lane("possible", [arg, huge], None if i % 2 else real(4))
        lane("sum", [arg], real(14))
        lane("past", [arg], None if i % 5 == 4 else real(14))
        lane("packed", [arg], index(10 + i % 4))
        lane("overflow", [arg], None if i % 4 == 3 else real(2 * (1 + i % 4)))
    lane("replaced", [huge], real(5))
    lane("original", [huge])
    for bits in range(16):
        mask = {"mask": {"lanes": [bool(bits & (1 << i)) for i in range(4)]}}
        lane("blend", [mask], real(12 - 2 * bits.bit_count()))
        lane("bad_blend", [mask, huge], real(2) if bits & 1 else None)
    run(source, tests)

    source = Path(__file__).with_name("lane_flow.mncs")
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    expected = Counter()
    for fn in ("guarded", "from_lane", "finite_change", "carried", "joined"):
        expected[fn, "PASS"] = 3 if fn == "joined" else 1
    for fn in ("wider", "clobbered", "changing", "growing", "opaque"):
        expected[fn, "UNKNOWN"] = 1
    actual = Counter((r["subject"].split("::")[1], r["status"]) for r in rows
                     if ":float-finite:" in r["identity"])
    if expected != actual:
        raise SystemExit((expected - actual, actual - expected))
    verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
    if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
            verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
        raise SystemExit("Cross-block verification disagrees with obligations")
    tests = []

    def flow(fn, args, answer=None):
        item = case(f"{fn}_{len(tests)}", fn, args, answer, module="proofs.lane_flow")
        item["request"]["step_budget"] = 131072
        tests.append(item)

    for i in (0, 1, 2, 3, 4, 2**64 - 1):
        arg = index(i)
        flow("guarded", [arg, huge], real(2 * (i + 1) if i < 2 else 0))
        flow("wider", [arg, huge], None if i == 2 else real(2 * (i + 1) if i < 2 else 0))
        flow("joined", [arg], real(8))
        flow("from_lane", [arg], real(2 * (1 + i % 4) if i else 0))
    flow("carried", [huge], real(4))
    flow("clobbered", [huge])
    flow("clobbered", [real(3)], real(6))
    flow("finite_change", [], real(6))
    flow("changing", [])
    flow("growing", [])
    flow("opaque", [vector([1, sys.float_info.max, 1, 1])])
    flow("opaque", [vector([1, 3, 1, 1])], real(6))
    run(source, tests)

    # 4 x 64 lanes fit the edge budget. One additional lane must
    # discard the facts rather than leave a partial predecessor state.
    for count, status in ((4, "PASS"), (5, "UNKNOWN")):
        body = ["mncs 0.16;", "module proofs.capacity;",
                "fn capacity(p: bool) -> (result: f64) {"]
        for i in range(count):
            width = 64 if i < 4 else 1
            body.append(f"    let v{i}: vec<f64, {width}> = splat(1.0);")
        body.extend(["    if p { return 0.0; } else {}",
                     "    return extract_lane(v0, 0) * 2.0;", "}"])
        cap = root / "capacity.mncs"
        cap.write_text("\n".join(body))
        rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", cap],
                                                  timeout=60))["obligations"]
        if [r["status"] for r in rows if ":float-finite:" in r["identity"]] != [status]:
            raise SystemExit((count, rows))

    source = Path(__file__).with_name("lane_reuse.mncs")
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    expected = Counter()
    for fn in ("repeat", "guarded", "constant", "local", "larger", "sibling", "other",
               "changed", "bypass", "different"):
        passed = int(fn in ("repeat", "guarded", "constant", "local"))
        expected[fn, "float-finite", "PASS"] = passed
        expected[fn, "float-finite", "UNKNOWN"] = 2 - passed
    for fn, passed, unknown in (
        ("repeat", 1, 1), ("larger", 1, 1), ("guarded", 1, 1), ("other", 1, 1),
        ("changed", 2, 1), ("bypass", 0, 2), ("both", 1, 2), ("narrow", 0, 2),
        ("wide", 1, 1), ("different", 0, 2), ("local", 2, 0),
    ):
        expected[fn, "vector-lane-bounds", "PASS"] = passed
        expected[fn, "vector-lane-bounds", "UNKNOWN"] = unknown
    actual = Counter()
    for row in rows:
        fn = row["subject"].split("::")[1]
        kind = row["identity"].split(":")[-2]
        if kind not in ("float-finite", "vector-lane-bounds"):
            continue
        actual[fn, kind, row["status"]] += 1
        if bool(row["fallback"]) != (row["status"] == "UNKNOWN"):
            raise SystemExit(row)
        if kind == "vector-lane-bounds" and fn != "local" and row["status"] == "PASS":
            witnesses = set(row["dependencies"]) - {row["subject"]}
            if row["method"] != "language-prior-vector-lane" or len(
                    [w for w in witnesses if ":operation:" in w]) != (2 if fn == "both" else 1):
                raise SystemExit(row)
    if actual != expected:
        raise SystemExit((expected - actual, actual - expected))
    verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
    if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
            verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
        raise SystemExit("Repeated lane verification disagrees with obligations")
    tests = []

    def reuse(fn, args, answer=None):
        tests.append(case(f"{fn}_{len(tests)}", fn, args, answer, module="proofs.lane_reuse"))

    mixed = vector([2, 0, 4, 0])
    short = vector([8, 9])
    tiny = struct.unpack(">d", struct.pack(">Q", 2**52 + 1))[0]
    small = vector([tiny, 0, 0, 0])
    reuse("repeat", [small, index(0)], real(2 / tiny))
    reuse("larger", [small, index(0)])
    reuse("constant", [mixed], real(0.25))
    reuse("sibling", [mixed])
    reuse("other", [mixed, vector([0, 1, 1, 1]), index(0)])
    reuse("different", [mixed, index(0), index(1)])
    reuse("different", [mixed, index(0), index(4)])
    reuse("changed", [mixed, index(0)])
    for i in (0, 1, 2, 3, 4, 2**64-1):
        idx = index(i)
        answer = real(1 if i == 0 else 0.5) if i in (0, 2) else None
        reuse("repeat", [mixed, idx], answer)
        reuse("local", [mixed, idx], real(2 / [2, 0, 4, 0][i % 4]) if i % 2 == 0 else None)
        reuse("guarded", [mixed, idx], real([0.5, 0, 0.25, 0][i]) if i < 4 else None)
        reuse("narrow", [mixed, short, idx], real(8+i) if i < 2 else None)
        reuse("wide", [short, mixed, idx], real(2 if i == 0 else 0) if i < 2 else None)
        for flag in (True, False):
            args = [mixed, idx, {"boolean": {"value": flag}}]
            reuse("bypass", args, answer)
            reuse("both", args, real([2, 0, 4, 0][i]) if i < 4 else None)
    run(source, tests)
