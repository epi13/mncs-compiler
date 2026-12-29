"""Check finite updates separately from active and exhausted return paths."""

from collections import Counter
import copy
import json
import math
import operator
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source = Path(__file__).with_name("finite_recurrences.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


def floats(records):
    return [r for r in records if "float-finite:" in r["identity"]]


program = json.loads(read("canonicalize", source)["json"])
regions = {f["name"]: f["body"]["bounded_iterations"][0] for f in program["functions"]}
records = read("obligations", source)["obligations"]
verification = subprocess.run(
    [cli, "verify", str(source)], capture_output=True, timeout=120
)
if verification.returncode != 1 or Counter(
    (r["obligation"], r["status"]) for r in json.loads(verification.stdout)
) != Counter((r["identity"], r["status"]) for r in records):
    raise SystemExit(
        "Unresolved float guards must retain matching verification records"
    )

expected = Counter()
for name in ("grow", "limit", "varied", "early", "rounded", "overflow", "opaque"):
    expected[
        name, "update", "UNKNOWN" if name in ("overflow", "opaque") else "PASS"
    ] += 1
    if name not in ("overflow", "opaque"):
        expected[name, "exit", "UNKNOWN" if name == "rounded" else "PASS"] += 1
expected["early", "active", "UNKNOWN"] += 1
actual = Counter()
for r in floats(records):
    _, name, block, _ = r["subject"].split("::")
    loop = regions[name]
    phase = (
        "exit"
        if block == loop["exit"]
        else "update"
        if block == loop["backedge"]
        else "active"
    )
    actual[name, phase, r["status"]] += 1
    if bool(r.get("fallback")) != (r["status"] == "UNKNOWN"):
        raise SystemExit(f"Unexpected fallback {r}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, values, answer in [
        ("grow", [], 2.0**32 + 1),
        ("limit", [], 2.0**1022),
        ("overflow", [], None),
        ("rounded", [], None),
        ("varied", [True, False] * 16, 1.0 / 48),
        ("early", [False] * 32, 1.0 / 32),
        ("early", [True] * 32, None),
    ]:
        args = (
            [{"sequence": {"values": [{"boolean": {"value": x}} for x in values]}}]
            if values
            else []
        )
        path.write_text(json.dumps(args), encoding="ascii")
        result = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.recurrences",
                "--function",
                name,
                "--args",
                str(path),
                "--step-budget",
                "50000",
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if answer is None:
            op = "mul" if name == "overflow" else "div"
            if (
                result.returncode != 1
                or call["status"] != "runtime_failure"
                or f"float {op}" not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing {name} trap {call}")
        elif result.returncode or call["returned"][0]["float"][
            "bits"
        ] != int.from_bytes(struct.pack(">d", answer), "big"):
            raise SystemExit(f"Wrong binary64 result {name} {call}")

    # Preserve the annotation while changing the executable counter.
    altered = copy.deepcopy(program)
    body = next(f["body"] for f in altered["functions"] if f["name"] == "limit")
    pre = next(b for b in body["blocks"] if b["id"] == regions["limit"]["preheader"])
    length = pre["terminator"]["branch"]["arguments"][1]
    init = next(op for op in pre["operations"] if op["results"][0]["id"] == length)
    init["kind"]["constant"]["value"] = 1024
    path.write_text(json.dumps(altered), encoding="utf-8")
    checks = [
        r["status"]
        for r in floats(read("obligations", path)["obligations"])
        if "::limit::" in r["subject"]
    ]
    if checks != ["UNKNOWN", "UNKNOWN"]:
        raise SystemExit(f"Counter mismatch trusted {checks}")
print(
    "Verified 13 recurrence obligations, four exact results, three traps and altered trip count"
)
lines = ["mncs 0.13;", "module proofs.floatsweep;"]
expected = {}
for op, fn in [
    ("+", operator.add),
    ("-", operator.sub),
    ("*", operator.mul),
    ("/", operator.truediv),
]:
    for delta in [0.5, 2.0, 1.0e307]:
        for n in [17, 32, 128, 1023, 1024]:
            name = "f" + str(len(expected))
            lines.append(
                f"fn {name}() -> (result: f64) {{ iterate k up_to {n} carrying s: f64 = 1.0 {{ next s = s {op} {delta}; }} return s; }}"
            )
            x = 1.0
            for _ in range(n):
                x = fn(x, delta)
                if not math.isfinite(x):
                    break
            expected[name] = "PASS" if math.isfinite(x) else "UNKNOWN"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "sweep.mncs"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    observed = Counter(
        (r["subject"].split("::")[1], r["status"])
        for r in floats(read("obligations", path)["obligations"])
    )
    if observed != Counter(expected.items()):
        raise SystemExit(
            f"Unexpected arithmetic results {observed - Counter(expected.items())}, missing {Counter(expected.items()) - observed}"
        )
    update = "s" + " + 1.0" * 36
    path.write_text(
        f"""mncs 0.13;
module proofs.floatsweep;
fn large() -> (result: f64) {{
    iterate k up_to 1024 carrying s: f64 = 1.0 {{ next s = {update}; }}
    return s + 1.0;
}}
""",
        encoding="utf-8",
    )
    body = json.loads(read("canonicalize", path)["json"])["functions"][0]["body"]
    loop = body["bounded_iterations"][0]
    checks = Counter(
        (r["subject"].split("::")[2], r["status"])
        for r in floats(read("obligations", path)["obligations"])
    )
    # Replay exhausted. The first body and exit additions need checks.
    # Once checked, adding 1 to any finite binary64 rounds to a finite value.
    if checks != Counter({
        (loop["backedge"], "UNKNOWN"): 1,
        (loop["backedge"], "PASS"): 35,
        (loop["exit"], "UNKNOWN"): 1,
    }):
        raise SystemExit(f"Unexpected continuation facts {checks}")
    # A large increment can overflow even after a successful addition.
    path.write_text(path.read_text().replace("+ 1.0", "+ 1.0e308"), encoding="utf-8")
    checks = [r["status"] for r in floats(read("obligations", path)["obligations"])]
    if checks != ["UNKNOWN"] * 37:
        raise SystemExit(f"Unexpected budget fallback {checks}")
print("Verified 60 binary64 cases and bounded replay fallback")

# Hoisting the comparison must preserve its relation to the original
# operands, without suppressing the comparison or eager arithmetic traps.
selected = source.with_name("float_select.mncs")
bodies = json.loads(read("canonicalize", selected)["json"])["functions"]
loops = {f["name"]: f["body"]["bounded_iterations"][0] for f in bodies}
expected = Counter()
for name in ("guarded", "inside", "repeated", "zero", "tiny", "eager", "unrelated", "prefix"):
    loop = loops[name]
    expected[name, loop["backedge" if name == "repeated" else "preheader"], "UNKNOWN"] += 1
    expected[name, loop["backedge" if name in ("inside", "eager") else "exit"],
             "PASS" if name in ("guarded", "inside", "repeated") else "UNKNOWN"] += 1
for phase, status in (("preheader", "UNKNOWN"), ("backedge", "PASS"), ("exit", "UNKNOWN")):
    expected["underflow", loops["underflow"][phase], status] += 1
rows = read("obligations", selected)["obligations"]
actual = Counter()
for row in floats(rows):
    _, name, block, _ = row["subject"].split("::")
    actual[name, block, row["status"]] += 1
    if bool(row.get("fallback")) != (row["status"] == "UNKNOWN"):
        raise SystemExit(f"Incorrect selection fallback {row}")
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
verified = subprocess.run([cli, "verify", selected], capture_output=True, timeout=120)
if verified.returncode != 1 or Counter(
    (r["obligation"], r["status"]) for r in json.loads(verified.stdout)
) != Counter((r["identity"], r["status"]) for r in rows):
    raise SystemExit("Floating selection verification disagrees with obligations")

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "args.json"
    for name, values, answer in [
        ("guarded", [2.0], 0.5), ("guarded", [-0.0], 1.0),
        ("repeated", [2.0], 0.5), ("inside", [4.0], 0.25),
        ("inside", [0.0], 1.0), ("zero", [-0.0], "float div"),
        ("tiny", [5e-324], "float div"), ("eager", [1e308], "float mul"),
        ("unrelated", [1.0, 0.0], "float div"),
        ("underflow", [5e-324], "float div"), ("underflow", [2.0], 1.0),
        ("prefix", [2.0], "float div"), ("prefix", [2.0, 1], 0.5),
    ]:
        args = [{"float": {"value": x}} for x in values]
        if name == "prefix":
            args[1:] = [{"sequence": {"values": [{"integer": {"value": 0}}] * (len(values)-1)}}]
        path.write_text(json.dumps(args))
        result = subprocess.run(
            [cli, "call", selected, "--module", "proofs.floatselect",
             "--function", name, "--args", path], capture_output=True, timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if isinstance(answer, str):
            if (result.returncode != 1 or call["status"] != "runtime_failure"
                    or answer not in call["failure_reason"]):
                raise SystemExit(f"Missing trap {name} {call}")
        elif result.returncode or call["returned"][0]["float"]["bits"] != int.from_bytes(
            struct.pack(">d", answer), "big"
        ):
            raise SystemExit(f"Wrong binary64 result {name} {call}")
print("Verified 19 floating selection obligations, seven results and six traps")

# Reuse only an earlier successful check on the same block visit.
reuse = source.with_name("finite_reuse.mncs")
reuse_records = read("obligations", reuse)["obligations"]
checks = floats(reuse_records)
verified = subprocess.run([cli, "verify", reuse], capture_output=True, timeout=120)
if verified.returncode != 1 or Counter(
    (r["obligation"], r["status"]) for r in json.loads(verified.stdout)
) != Counter((r["identity"], r["status"]) for r in reuse_records):
    raise SystemExit("Verifier disagrees with repeated arithmetic obligations")
expected = Counter({
    ("roots", "UNKNOWN"): 5, ("roots", "PASS"): 2,
    ("product", "UNKNOWN"): 1, ("product", "PASS"): 1,
    ("changed", "UNKNOWN"): 2, ("reversed", "UNKNOWN"): 2,
    ("branch", "UNKNOWN"): 2,
    ("swapped_changed", "UNKNOWN"): 2,
    ("swapped_add", "UNKNOWN"): 1, ("swapped_add", "PASS"): 1,
    ("swapped_sub", "UNKNOWN"): 1, ("swapped_sub", "PASS"): 1,
    ("swapped_mul", "UNKNOWN"): 1, ("swapped_mul", "PASS"): 1,
})
if Counter((r["subject"].split("::")[1], r["status"]) for r in checks) != expected:
    raise SystemExit(f"Unexpected repeated arithmetic checks {checks}")
for record in checks:
    if record["status"] != "PASS":
        continue
    prior = [r for r in checks if r["status"] == "UNKNOWN"
             and r["subject"] in record["dependencies"]]
    if len(prior) != 1 or record.get("fallback") or record["freshness"] != "current":
        raise SystemExit(f"Missing first arithmetic check {record}")
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "args.json"
    for name, values, op in [
        ("roots", [2.0, -0.0, 1.0], "div"),
        ("reversed", [0.0, 1.0], "div"),
        ("changed", [1e200, 1e200], "mul"),
        ("product", [1e308, 2.0], "mul"),
        ("swapped_add", [1e308, 1e308], "add"),
        ("swapped_sub", [1e308, -1e308], "sub"),
        ("swapped_mul", [1e308, 2.0], "mul"),
        ("swapped_changed", [1e308, -1e308], "sub"),
        ("reversed", [1e-308, 1e308], "div"),
    ]:
        path.write_text(json.dumps([{"float": {"value": x}} for x in values]))
        result = subprocess.run(
            [cli, "call", reuse, "--module", "proofs.reuse",
             "--function", name, "--args", path], capture_output=True, timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if (result.returncode != 1 or call["status"] != "runtime_failure"
                or f"float {op}" not in call["failure_reason"]):
            raise SystemExit(f"Missing arithmetic trap {name} {call}")
    # Proof symmetry must never turn into value reuse for subtraction.
    for x, y in [(2.0, 5.0), (5.0, 2.0), (0.0, -0.0), (-0.0, 0.0)]:
        path.write_text(json.dumps([{"float": {"value": v}} for v in (x, y)]))
        call = json.loads(subprocess.check_output(
            [cli, "call", reuse, "--module", "proofs.reuse",
             "--function", "swapped_sub", "--args", path], timeout=120,
        ))["call"]
        if call["returned"][0]["float"]["bits"] != int.from_bytes(struct.pack(">d", y - x), "big"):
            raise SystemExit(f"Reversed subtraction changed bits {x} {y} {call}")
print("Verified 23 arithmetic obligations, nine retained traps and four subtraction results")
