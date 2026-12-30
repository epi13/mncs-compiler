"""Binary real power, argument order, domain checks and arithmetic proofs."""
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
    source = Path(__file__).with_name("binary64_power.mncs")
    tests = []

    def check(fn, operands, result=None):
        tests.append(case(f"{fn}_{len(tests)}", fn, [real(x) for x in operands],
                          None if result is None else real(result), module="probe.power"))

    for base, exponent in (
        (2, 3), (3, 2), (-2, 3), (-2, 4), (-2, -3), (-2, 0.5), (0, 0), (-0., 3),
        (-0., 2), (0, -1), (-0., -3), (0.25, -0.5), (9, 0.5), (2, 0.25),
        (2, 1023), (2, 1024), (2, -1074), (2, -1075), (-2, -1075),
        (sys.float_info.max, 1), (sys.float_info.max, 2), (5e-324, -1),
        (-1, 2**53-1), (-1, 2**53), (0.5, 2.25), (1.25, -3.75),
    ):
        try:
            answer = math.pow(base, exponent)
        except (OverflowError, ValueError):
            answer = None
        check("power", [base, exponent], answer)
    for bad in (math.nan, math.inf, -math.inf):
        check("power", [bad, 0])
        check("power", [1, bad])
    check("same", [3], 27)
    check("same", [-0.5])
    check("mixed", [3, 4], 9)
    check("mixed", [-2, 3])
    check("bounded", [16, 8], 2**32)
    check("bounded", [9, 0.5], 3)
    check("bounded", [-2, 0.5], 0)
    check("signed", [-4], -64)
    check("signed", [-0.], -0.)
    check("inverse", [0.5], 4)
    check("fractional", [1.5])
    check("fractional", [3], -8)
    check("pole", [0])
    check("pole", [-0.5], 4)
    check("again", [2, 3], 8)
    check("again", [-2, 0.5])
    check("reversed", [0.5, -2])
    check("reversed", [2, 3], 9)
    run(source, tests, root)

    shadow = root / "shadow_power.mncs"
    shadow.write_text("""mncs 0.16;
module shadow.power;
fn pow(x: f64, y: f64) -> (result: f64) { return y; }
fn use_pow(x: f64) -> (result: f64) { return pow(x, 3.0); }
""")
    run(shadow, [case("shadow", "use_pow", [real(2)], real(3), module="shadow.power")], root)

    # No unary math imports here. Power alone must register its binary ABI.
    standalone = root / "standalone.mncs"
    standalone.write_text("""mncs 0.19;
module standalone.power;
fn self_power(x: f64) -> (result: f64) { return pow(x, x); }
""")
    run(standalone, [case("self", "self_power", [real(3)], real(27), module="standalone.power")], root)
    inventory = json.loads(subprocess.check_output([sys.argv[1], "language-inventory"], timeout=60))
    if [(r["kind"], r["arity"]) for r in inventory["intrinsics"] if r["name"] == "pow"] != [("float", 2)]:
        raise SystemExit("Expected a single binary power intrinsic")
    rows = json.loads(subprocess.check_output([sys.argv[1], "obligations", source],
                                              timeout=60))["obligations"]
    powers = [row for row in rows if "%24pow%24" in row["subject"]]
    actual = Counter((row["subject"].split("::")[1], row["status"]) for row in powers)
    expected = Counter((name, "PASS") for name in ("bounded", "signed", "inverse", "again"))
    expected.update((name, "UNKNOWN") for name in
                    ("power", "same", "mixed", "fractional", "pole", "again", "reversed", "reversed"))
    if actual != expected:
        raise SystemExit((expected - actual, actual - expected))
    for row in powers:
        if ":float-finite:" not in row["identity"] or bool(row["fallback"]) != (row["status"] == "UNKNOWN"):
            raise SystemExit(row)
    verified = subprocess.run([sys.argv[1], "verify", source], capture_output=True, timeout=60)
    if verified.returncode != 1 or Counter((r["obligation"], r["status"]) for r in json.loads(
            verified.stdout)) != Counter((r["identity"], r["status"]) for r in rows):
        raise SystemExit("Power verifier and obligation report disagree")
    invalid = root / "invalid.mncs"
    for expr, code in (("pow(x)", "MNE250"), ("pow(x, x, x)", "MNE250"),
                       ("pow(x, n)", "MNE117"), ("other.pow(x, x)", "MNE131")):
        invalid.write_text("mncs 0.16; module bad.power; fn bad(x: f64, n: u64) -> (result: f64) "
                           f"{{ return {expr}; }}")
        denied = subprocess.run([sys.argv[1], "obligations", invalid], capture_output=True, timeout=60)
        if not denied.returncode or not any(r["code"] == code for r in json.loads(denied.stdout)):
            raise SystemExit((expr, denied.stdout[:500]))
