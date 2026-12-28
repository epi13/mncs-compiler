"""Check conditional proofs by operation, including join and backedge controls."""

from collections import Counter
import itertools
import json
import operator
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from urllib.parse import unquote

cli = sys.argv[1]
source = Path(__file__).with_name("branch_ranges.mncs")


def read(command, path):
    return json.loads(subprocess.check_output([cli, command, str(path)], timeout=120))


records = read("obligations", source)["obligations"]
result = subprocess.run([cli, "verify", str(source)], capture_output=True, timeout=120)
if result.returncode != 1 or Counter(
    (o["identity"], o["status"]) for o in records
) != Counter((o["obligation"], o["status"]) for o in json.loads(result.stdout)):
    raise SystemExit(
        "Unresolved branch checks must retain matching verification records"
    )

program = json.loads(read("canonicalize", source)["json"])
kinds = {}
for fn in program["functions"]:
    for b in fn["body"]["blocks"]:
        for op in b["operations"]:
            kinds[fn["name"], b["id"], op["id"]] = next(iter(op["kind"]))
expected = Counter()


def expect(kind, status, names):
    for name in names.split():
        expected[name, kind, status] += 1


expect("integer", "PASS", "load short nested looped divide")
expect("sequence_project", "PASS", "load nested after looped joined")
expect(
    "sequence_project", "UNKNOWN", "foreign short unsafejoin looped merged inclusive"
)
expect(
    "float_compare",
    "UNKNOWN",
    "reciprocal tiny floatafter floatmerge boundedfloat unrelated joinfloat joinzero",
)
expect("float_compare", "PASS", "boundedfloat")
expect("float", "PASS", "reciprocal floatafter boundedfloat joinfloat")
expect("float", "UNKNOWN", "tiny floatmerge unrelated joinzero")
observed = Counter()
for o in records:
    if ":operation:" not in o["subject"] or o["method"] in (
        "language-bounded-iteration-counter-decrement",
        "language-explicit-Wrapping-semantics",
    ):
        continue
    _, name, block, op = o["subject"].split("::")
    kind = kinds[name, block, unquote(op)]
    if (
        name == "looped"
        and kind == "sequence_project"
        and (block == "b3") != (o["status"] == "UNKNOWN")
    ):
        raise SystemExit("Loop guard escaped to exhaustion")
    if kind == "float_compare" and block == "entry" and o["status"] != "UNKNOWN":
        raise SystemExit("Input guard incorrectly proved itself")
    if bool(o.get("fallback")) != (o["status"] == "UNKNOWN"):
        raise SystemExit(f"Bad guard evidence {o}")
    observed[name, kind, o["status"]] += 1
if observed != expected:
    raise SystemExit(f"Missing {expected - observed}, unexpected {observed - expected}")
print(f"Verified {sum(observed.values())} branch obligations")

# All thresholds and lengths are <= 9. The last representative covers
# every larger value. Both outcomes of each predicate are reachable.
ops = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
}
lines = ["mncs 0.13;", "module proofs.edges;"]
cases = {}
for op, reverse, truth, limit, n in itertools.product(
    ops, [True, False], [True, False], [1, 7, 8], [7, 8, 9]
):
    name = f"edge{len(cases)}"
    condition = f"limit {op} x" if reverse else f"x {op} limit"
    first, last = ("a[x]", "0") if truth else ("0", "a[x]")
    lines.append(
        f"fn {name}(x: u64, a: [u64; {n}]) -> (result: u64) {{ "
        f"let limit: u64 = {limit}; if {condition} {{ return {first}; }} else {{}} return {last}; }}"
    )
    safe = all(
        x < n
        for x in [*range(10), 2**64 - 1]
        if (ops[op](limit, x) if reverse else ops[op](x, limit)) == truth
    )
    cases[name] = "PASS" if safe else "UNKNOWN"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "edges.mncs"
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    sweep = read("obligations", path)["obligations"]
actual = Counter(
    (o["subject"].split("::")[1], o["status"])
    for o in sweep
    if "sequence-index-bounds:" in o["identity"]
)
if actual != Counter(cases.items()):
    raise SystemExit(f"Incorrect edge checks {actual - Counter(cases.items())}")
print(f"Verified {len(cases)} true and false edge comparisons")

# Same inputs on guarded and unguarded paths must still execute differently.
with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    for name, x, n, answer in [
        ("load", 7, 9, 108),
        ("load", 2**64 - 1, 9, 0),
        ("short", 7, 8, None),
        ("after", 8, 8, 0),
        ("merged", 8, 8, None),
        ("nested", 9, 8, 107),
        ("joined", 8, 8, 100),
        ("unsafejoin", 8, 8, None),
        ("looped", 9, 8, 107),
        ("looped", 32, 8, None),
    ]:
        values = [
            {"integer": {"value": x}},
            {
                "sequence": {
                    "values": [{"integer": {"value": 100 + i}} for i in range(n)]
                }
            },
        ]
        args.write_text(json.dumps(values), encoding="ascii")
        run = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.branches",
                "--function",
                name,
                "--args",
                str(args),
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(run.stdout)["call"]
        if answer is None:
            if (
                run.returncode != 1
                or call["status"] != "runtime_failure"
                or "out of bounds" not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing bounds trap {name} {call}")
        elif run.returncode or call["returned"][0]["integer"]["value"] != answer:
            raise SystemExit(f"Wrong branch result {name} {call}")
print("Verified six guarded results and four bounds traps")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "float.json"
    for name, x, answer in [
        ("reciprocal", 2.0, 0.5),
        ("floatafter", 0.0, 0.0),
        ("joinfloat", -0.0, 1.0),
        ("tiny", 1e-320, None),
        ("floatmerge", 0.0, None),
        ("joinzero", 0.0, None),
    ]:
        args.write_text(json.dumps([{"float": {"value": x}}]), encoding="ascii")
        run = subprocess.run(
            [
                cli,
                "call",
                str(source),
                "--module",
                "proofs.branches",
                "--function",
                name,
                "--args",
                str(args),
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(run.stdout)["call"]
        if answer is None:
            if (
                run.returncode != 1
                or call["status"] != "runtime_failure"
                or "float div" not in call["failure_reason"]
            ):
                raise SystemExit(f"Missing division trap {name} {call}")
        elif run.returncode or call["returned"][0]["float"]["bits"] != int.from_bytes(
            struct.pack(">d", answer), "big"
        ):
            raise SystemExit(f"Wrong floating result {name} {call}")
print("Verified three binary64 results and three division traps")
