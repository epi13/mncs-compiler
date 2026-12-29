"""Replay MNCS-LANG-510A137D824C with a Gen-10 CLI and five backends."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

FIXTURE = Path(__file__).with_name("profile_capacity.mncs")
BACKENDS = ("mncs-portable-wasm-mvp", "mncs-research-bytecode", "mncs-c11",
            "mncs-llvm-ir", "mncs-cranelift")
PROPERTIES = {"full": "sum", "suffix": "sum", "empty": "sum", "wide": "wide_sum"}
LIMITS = {"0.18-sequence-1024": 1024, "0.18-sequence-1025": "MNE105",
          "0.19-sequence-4097": "MNE105", "0.19-iterate-1024": 1024,
          "0.19-iterate-1025": "MNE142", "0.19-iterate-4096": "MNE142"}


def verify(report):
    if (report["subject_module"] != "proof.capacity" or report["cases_per_predicate"] != 1
            or report["summary"] != {"pass": 24, "fail": 0, "unknown": 0, "unsupported": 0}):
        raise ValueError("unexpected conformance summary")
    predicates = report["predicates"]
    if len(predicates) != len(PROPERTIES) or {p["predicate"]: p["operation"] for p in predicates} != PROPERTIES:
        raise ValueError("missing or duplicated capacity property")
    for p in predicates:
        case, = p["cases"]
        if (p["status"] != "tested" or case["determinism_stable"] is not True
                or sorted(r["backend"] for r in case["backends"]) != sorted(BACKENDS)):
            raise ValueError("backend coverage or determinism")
        for row in [case["reference"], *case["backends"]]:
            if (row["status"] != "returned" or row["verdict"] != "pass"
                    or row["observed"] != [{"boolean": {"value": True}}]
                    or row["observed"][0]["boolean"]["value"] is not True):
                raise ValueError("capacity property did not return true")


def boundary(cli, root, key, expected):
    version, kind, n = key.split("-")
    if kind == "iterate":
        body = (f"iterate i up_to {n} carrying total: u64 = 0 "
                "{ next total = total + 1; } return total;")
    else:
        body = f"let a: [byte; {n}] = [7; {n}]; return a.len;"
    source = root / "limit.mncs"
    source.write_text(f"mncs {version}; module proof.limit; fn count() -> (result: u64) {{ {body} }}")
    result = subprocess.run([cli, "call", source, "--module", "proof.limit", "--function",
                             "count", "--args", "args.json"], cwd=root, capture_output=True, timeout=60)
    data = json.loads(result.stdout)
    if isinstance(expected, int):
        result.check_returncode()
        call = data["call"]
        if call["status"] != "returned" or call["returned"][0]["integer"]["value"] != expected:
            raise ValueError(key)
    elif result.returncode != 4 or f'code: "{expected}"' not in data["diagnostics"]:
        raise ValueError((key, result.returncode, data))
    return expected


def replay(cli, root):
    (root / "args.json").write_text("[]")
    report = json.loads(subprocess.check_output([
        cli, "conformance", FIXTURE.resolve(), "--seed", "7", "--cases", "1",
        "--step-budget", "1000000", "--backends", ",".join(BACKENDS)], cwd=root, timeout=180))
    verify(report)
    limits = {k: boundary(cli, root, k, v) for k, v in LIMITS.items()}
    return dict(pressure="MNCS-LANG-510A137D824C", cli_sha256=sha256(cli.read_bytes()).hexdigest(),
                fixture_sha256=sha256(FIXTURE.read_bytes()).hexdigest(), limits=limits, report=report)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(replay(Path(sys.argv[1]).resolve(), Path(tmp)), indent=2))
