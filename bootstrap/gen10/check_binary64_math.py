"""Execute the Numerics P-017 probe and validate guarded unary math."""
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, real, run


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    tests = []
    for i, x in enumerate((-1000., -1., -0., 0., 1., 20., 700., 710.)):
        answer = real(math.log(1 + math.exp(x))) if x < 710 else None
        tests.append(case(f"softplus_{i}", "softplus", [real(x)], answer, module="probe.p017.v1"))
    run(Path(sys.argv[2]), tests, root)

    source = Path(__file__).with_name("binary64_math.mncs")
    tests = []

    def check(fn, x, answer=None):
        tests.append(case(f"{fn}_{len(tests)}", fn, [real(x)],
                          None if answer is None else real(answer), module="proofs.math"))

    for x in (-1000., -1., -0., 0., 1., 700., 709., 710., 1000.):
        check("exponential", x, math.exp(x) if x < 710 else None)
        check("stable", x, max(0., x) + math.log(1 + math.exp(-abs(x))))
    for x in (-1., -0., 0., 5e-324, 0.25, 1., 2., sys.float_info.max):
        check("logarithm", x, math.log(x) if x > 0 else None)
        check("root", x, math.sqrt(x) if x >= 0 else None)
        check("positive", x, math.log(x) if x > 0 else 0)
        check("nonnegative", x, math.sqrt(x) if x >= 0 else 0)
    for x in (-2.5, -1.75, -0.5, -0.25, -0., 0., 0.25, 0.5, 1.75, 2.5, 2**53):
        for fn, op in (("down", math.floor), ("up", math.ceil), ("toward_zero", math.trunc),
                       ("nearest", lambda y: math.floor(abs(y) + 0.5))):
            check(fn, x, math.copysign(abs(op(x)), x))
    check("upper", 700., math.exp(700.))
    check("upper", 710., 0.)
    check("unsafe_log", -0.)
    check("unsafe_root", -1.)
    check("unsafe_exp", 710.)
    for fn in ("exponential", "logarithm", "root", "down", "up", "nearest", "toward_zero"):
        for x in (math.inf, -math.inf, math.nan):
            check(fn, x)
    run(source, tests, root)

    shadow = root / "shadow.mncs"
    shadow.write_text("""mncs 0.16;
module proofs.shadow;
fn log(x: f64) -> (result: f64) { return x; }
fn use_log(x: f64) -> (result: f64) { return log(x); }
""")
    run(shadow, [case("declared", "use_log", [real(-1)], real(-1), module="proofs.shadow")], root)

    inventory = json.loads(subprocess.check_output([sys.argv[1], "language-inventory"], timeout=60))
    names = {"exp", "log", "sqrt", "floor", "ceil", "round", "trunc"}
    if Counter(r["name"] for r in inventory["intrinsics"]
               if r["name"] in names and r["kind"] == "float" and r["arity"] == 1) != Counter(names):
        raise SystemExit("Missing binary64 intrinsic or inconsistent arity")

    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    expected = Counter()
    for name in ("exponential", "logarithm", "root", "down", "up", "nearest", "toward_zero",
                 "stable", "positive", "nonnegative", "upper"):
        expected[name, "UNKNOWN"] = 1
    for name in ("positive", "nonnegative", "upper"):
        expected[name, "PASS"] = 1
    for name in ("unsafe_log", "unsafe_exp", "unsafe_root"):
        expected[name, "UNKNOWN"] = 2
    expected["stable", "PASS"] = 8
    actual = Counter((row["subject"].split("::")[1], row["status"]) for row in rows
                     if ":float-finite:" in row["identity"])
    if actual != expected:
        raise SystemExit((expected - actual, actual - expected))
    verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
    if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
            verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
        raise SystemExit("Unary math verification disagrees with obligations")
    invalid = root / "invalid.mncs"
    for expr, code in (("exp(x, x)", "MNE250"), ("log(x)", "MNE117"), ("other.sqrt(x)", "MNE131")):
        invalid.write_text("mncs 0.16; module wrong.math; fn wrong(x: u64) -> (result: f64) "
                           f"{{ return {expr}; }}")
        denied = subprocess.run([sys.argv[1], "obligations", invalid], capture_output=True, timeout=60)
        if not denied.returncode or not any(r["code"] == code for r in json.loads(denied.stdout)):
            raise SystemExit((expr, denied.stdout[:500]))
