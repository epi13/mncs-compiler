"""Check finite default coverage, dispatch sharing, payload scope and lazy traps."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if len(sys.argv) not in (2, 4, 5):
    raise SystemExit("usage: check_finite_default.py CLI [SERVICE BASELINE [RIGHTS]]")
cli = sys.argv[1]
fixture = Path(__file__).with_name("finite_default.mncs")
backends = ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
            "mncs-cranelift", "mncs-portable-wasm-mvp")


def canonical(path):
    data = json.loads(subprocess.check_output([cli, "canonicalize", path], timeout=60))
    return json.loads(data["json"])


def exercise(root, path, cases, expected):
    corpus = root / (path.stem + ".json")
    corpus.write_text(json.dumps({"schema_version": "0.1", "name": path.stem, "cases": cases}))
    for backend in backends:
        report = json.loads(subprocess.check_output([
            cli, "experiment", "run", path, "--backend", backend, "--corpus", corpus,
            "--output-dir", root / path.stem / backend,
        ], timeout=300))
        observed = {row["case_id"]: (row["status"], row["returned"]) for row in report["cases"]}
        if (report["backend"]["name"] != backend or len(report["cases"]) != len(expected)
                or observed != expected):
            raise SystemExit(f"{backend} failed {path.stem}: {observed}")
        print(f"{backend} passed {len(expected)} {path.stem} cases", flush=True)


def case(module, name):
    return {"id": name, "request": {"schema_version": "0.1", "step_budget": 4096,
            "target": {"module": module, "function": name}, "arguments": []}}


def answer(n):
    return ("returned", [{"integer": {"value": n, "type": {"bits": 64, "signed": False}}}])


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / "negative.mncs"
    for arms, code in [
        ("_ => 1, A => 2", "MNE139"), ("_ => 1, _ => 2", "MNE139"),
        ("A => 1, B => 2, _ => 3", "MNE139"), ("A => 1, A => 2, _ => 3", "MNE139"),
        ("Typo => 1, _ => 2", "MNE138"), ("A => 1", "MNE140"),
        ("E._ => 2", "MNE138"), ("_ { .. } => 2", "MNE138"),
        ("_ {} => 2", "MNE138"), ("_ { x } => 2", "MNE138"),
        ("A => 1, _ => true", "MNE141"),
    ]:
        path.write_text("mncs 0.19; module tests.defaults; enum E { A, B } "
                        "fn test_it(x: E) -> (result: u64) { return match x { " + arms + " }; }")
        proc = subprocess.run([cli, "canonicalize", path], capture_output=True, timeout=60)
        if proc.returncode != 2 or code not in {d["code"] for d in json.loads(proc.stdout)}:
            raise SystemExit(f"Expected {code} for {arms}: {proc.stdout[:400]}")
    path.write_text(fixture.read_text().replace("mncs 0.19;", "mncs 0.18;"))
    proc = subprocess.run([cli, "canonicalize", path], capture_output=True, timeout=60)
    if proc.returncode != 2 or "MNE138" not in {d["code"] for d in json.loads(proc.stdout)}:
        raise SystemExit("Earlier profile accepted a finite default")
    path.write_text("mncs 0.19; module tests.defaults; enum E { _, B } "
                    "fn f(x: E) -> (result: u64) { return match x { _ => 0 }; }")
    proc = subprocess.run([cli, "canonicalize", path], capture_output=True, timeout=60)
    if proc.returncode != 2 or "MNE140" not in {d["code"] for d in json.loads(proc.stdout)}:
        raise SystemExit("A literal underscore was incorrectly treated as a default")
    program = canonical(fixture)
    counts = {fn["name"]: len(fn["body"]["blocks"]) for fn in program["functions"]}
    if counts["choose"] != counts["inspect"] or counts["choose"] != counts["legacy"]:
        raise SystemExit(f"Default duplicated across variants: {counts}")
    if len(sys.argv) > 2:
        values = dict(ready=11, waiting=3, data=5, error_packet=9, empty_packet=9,
                      other=2, underscore=1, only=13)
        expected = {name: answer(value) for name, value in values.items()}
        expected["fail_case"] = ("runtime_failure", [])
        exercise(root, fixture, [case("proofs.defaults", name) for name in expected], expected)

        service = Path(sys.argv[2])
        baseline = Path(sys.argv[3])
        original = (baseline / "src/svc/lifecycle.mncs").read_text()
        reduced = (service / "src/svc/lifecycle.mncs").read_text()
        if reduced.count("_ =>") != 14:
            raise SystemExit("Expected production default arms in all lifecycle decisions")
        tables = []
        for match in re.findall(r"return match s\.phase \{(.*?)\n    \};", original, re.S):
            arms = [line.strip().removesuffix(",").split(" => ", 1)
                    for line in match.splitlines() if line.strip()]
            if len(arms) != 9 or len(dict(arms)) != 9 or "_" in dict(arms):
                raise SystemExit("Expected nine explicit reference phases")
            tables.append(dict(arms))
        functions = re.findall(r"fn (\w+)\(s: Svc(, reason: u64)?\) -> \(result: (Transition|bool)\)",
                               original)
        if len(tables) != len(functions) or len(tables) != 14:
            raise SystemExit("Expected fourteen lifecycle decisions")
        corpus = json.loads((baseline / "tests/corpora/lifecycle.json").read_bytes())
        cases = corpus["cases"]
        expected = {c["id"]: ("returned", c["expected"]) for c in cases}
        # Pack all acceptance and predicate bits for each phase. Derive the
        # oracle from explicit arms, independently of the compressed matches.
        if len(expected) != 3:
            raise SystemExit("Expected the three reference lifecycle cases")
        for phase in tables[0]:
            name = "phase_" + phase.lower()
            terms = []
            mask = 0
            for i, ((fn, reason, ty), table) in enumerate(zip(functions, tables)):
                call = fn + ("(s, 42)" if reason else "(s)")
                if ty == "Transition":
                    call += ".accepted"
                terms.append(f"select({call}, {1 << i}, 0)")
                verdict = table[phase]
                if verdict == "true" or "accepted: true" in verdict:
                    mask |= 1 << i
                elif verdict != "false" and "accepted: false" not in verdict:
                    raise SystemExit(verdict)
            reduced += (f"\nfn {name}() -> (result: u64) {{\n"
                        f"    let s: Svc = Svc {{ phase: Phase.{phase}, epoch: 1, note: 2, failures: 3 }};\n"
                        "    return " + " + ".join(terms) + ";\n}\n")
            cases.append(case("svc.lifecycle", name))
            expected[name] = answer(mask)
        path = root / "lifecycle.mncs"
        path.write_text(reduced)
        exercise(root, path, cases, expected)

    if len(sys.argv) > 4:
        language = Path(sys.argv[4]) / "language"
        policy = (language / "rights_policy.mncs").read_text().replace("mncs 0.6;", "mncs 0.19;")
        # Exercise defaults inside nested matches on a second real consumer.
        for common, exception in (("Review", "Blocking"), ("Finding", "None")):
            variants = ["None", "Finding", "Review", "Blocking"]
            branches = [v for v in variants if v != exception]
            expanded = "\n".join(f"      Severity.{v} => Severity.{common}," for v in branches)
            if policy.count(expanded) != 1:
                raise SystemExit(f"Expected one repeated {common} verdict")
            if exception == "Blocking":
                expanded += "\n      Severity.Blocking => Severity.Blocking,"
                replacement = "      Severity.Blocking => Severity.Blocking,\n      _ => Severity.Review,"
            else:
                replacement = "      _ => Severity.Finding,"
            if expanded not in policy:
                raise SystemExit("Unexpected severity table")
            policy = policy.replace(expanded, replacement)
        for name in ("gate-severities", "policy-evaluation"):
            path = root / (name + ".mncs")
            path.write_text(policy)
            cases = json.loads((language / "corpora" / (name + "-corpus.json")).read_bytes())["cases"]
            expected = {c["id"]: ("returned", c["expected"]) for c in cases}
            if len(expected) != 20:
                raise SystemExit("Unexpected Rights golden count")
            exercise(root, path, cases, expected)
