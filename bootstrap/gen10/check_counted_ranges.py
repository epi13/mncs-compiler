"""Exercise counted arithmetic, exit bounds, traps and altered control flow."""

from collections import Counter
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
fixture = Path(__file__).with_name("counted_ranges.mncs")


def read(command, source):
    return json.loads(subprocess.check_output([cli, command, str(source)], timeout=120))


records = read("obligations", fixture)["obligations"]
expected = Counter()
for name in ("up", "down", "varied", "too_short", "edge", "underflow", "overflow"):
    expected[
        name,
        "integer-overflow",
        "UNKNOWN" if name in ("underflow", "overflow") else "PASS",
    ] += 1
    if name not in ("edge", "overflow"):
        expected[
            name,
            "sequence-index-bounds",
            "UNKNOWN" if name in ("too_short", "underflow") else "PASS",
        ] += 1
actual = Counter()
for r in records:
    if r["method"] in (
        "language-range-arithmetic-sound",
        "symbolic-Checked",
        "runtime-checked-sequence-index",
        "language-exact-sequence-range",
    ):
        actual[
            r["subject"].split("::")[1], r["identity"].split(":")[4], r["status"]
        ] += 1
if actual != expected:
    raise SystemExit(f"Missing {expected - actual}, unexpected {actual - expected}")
print(f"Verified {sum(actual.values())} counted arithmetic and exit checks")

with tempfile.TemporaryDirectory() as directory:
    args = Path(directory) / "args.json"
    args.write_text("[]", encoding="ascii")
    for name in ("edge", "overflow"):
        result = subprocess.run(
            [
                cli,
                "call",
                str(fixture),
                "--module",
                "proofs.counted",
                "--function",
                name,
                "--args",
                str(args),
            ],
            capture_output=True,
            timeout=120,
        )
        call = json.loads(result.stdout)["call"]
        if name == "edge":
            if result.returncode or call["returned"][0]["integer"]["value"] != 255:
                raise SystemExit(f"Incorrect last representable step {call}")
        elif (
            result.returncode != 1
            or call["status"] != "runtime_failure"
            or "integer add" not in call["failure_reason"]
        ):
            raise SystemExit(f"Missing overflow trap {call}")

    # These edits leave the operation names and loop metadata intact.
    original = json.loads(read("canonicalize", fixture)["json"])
    path = Path(directory) / "altered.json"
    for mutation in (
        "stride",
        "test",
        "increment",
        "count",
        "exit",
        "threshold",
        "outside",
    ):
        program = copy.deepcopy(original)
        pre, header, step, _ = next(
            f for f in program["functions"] if f["name"] == "up"
        )["body"]["blocks"]
        if mutation == "stride":
            step["operations"][-2]["kind"]["constant"]["value"] = 2
        elif mutation == "test":
            header["operations"][1]["kind"]["integer_compare"]["predicate"] = "ge"
        elif mutation == "increment":
            step["operations"][-1]["kind"]["integer"]["operator"] = "add"
        elif mutation == "count":
            pre["operations"][1]["kind"]["constant"]["value"] = 33
        elif mutation in ("exit", "outside"):
            if mutation == "outside":
                pre["operations"][1]["kind"]["constant"]["value"] = 65
                header["operations"][0]["kind"]["constant"]["value"] = 65
            # For exit, the false edge of remaining > 0 passes the unsigned counter
            # itself, so the index is zero even without a recurrence proof.
            header["terminator"]["conditional_branch"]["else_arguments"] = [
                header["parameters"][1]["id"]
            ]
        else:
            header["operations"][0]["kind"]["constant"]["value"] = 1
        path.write_text(json.dumps(program), encoding="utf-8")
        checks = [
            r
            for r in read("obligations", path)["obligations"]
            if "::up::" in r["subject"]
        ]
        for token in ("iteration_decrement", "sequence-index-bounds"):
            selected = [
                r for r in checks if token in r["subject"] or token in r["identity"]
            ]
            status = (
                "PASS"
                if (
                    token == "iteration_decrement"
                    and mutation in ("count", "exit", "threshold", "outside")
                )
                or (token == "sequence-index-bounds" and mutation == "exit")
                else "UNKNOWN"
            )
            if len(selected) != 1 or selected[0]["status"] != status:
                raise SystemExit(f"Unexpected {mutation} evidence {selected}")
print("Verified the u8 boundary and seven altered control-flow cases")

# Cross both u8 boundaries for increasing and decreasing recurrences.
lines = ["mncs 0.13;", "module proofs.steps;"]
cases = {}
for sign in ("+", "-"):
    for seed in (0, 1, 15, 127, 240, 254, 255):
        for delta in (1, 2, 7):
            for trips in (1, 2, 15, 16, 32):
                name = f"f{len(cases)}"
                lines.append(
                    f"fn {name}() -> (result: u8) {{ "
                    f"iterate k up_to {trips} carrying s: u8 = {seed} {{ "
                    f"next s = s {sign} {delta}; }} return s; }}"
                )
                value = seed
                for _ in range(trips):
                    value += delta if sign == "+" else -delta
                    if not 0 <= value <= 255:
                        break
                cases[name] = "PASS" if 0 <= value <= 255 else "UNKNOWN"
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "steps.mncs"
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    sweep = read("obligations", path)["obligations"]
observed = Counter(
    (r["subject"].split("::")[1], r["status"])
    for r in sweep
    if "integer-overflow:" in r["identity"]
    and "iteration_decrement" not in r["subject"]
    and "counted_index" not in r["subject"]
)
if observed != Counter(cases.items()):
    raise SystemExit(f"Incorrect counted steps {observed - Counter(cases.items())}")
print(f"Verified {len(cases)} counted u8 recurrences")
