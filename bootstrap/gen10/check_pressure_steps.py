"""Replay the Environment pressure entry at its derived reference step ceiling."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
source, library = (Path(s).resolve() for s in sys.argv[2:])
if Path(cli).is_file():
    cli = str(Path(cli).resolve())


def run(*args):
    raw = subprocess.check_output([cli, *args], timeout=120,
                                  env=dict(os.environ, MNCS_LIBRARY_PATH=str(library)))
    return json.loads(raw)


def seq(xs):
    return dict(sequence=dict(values=xs))


def data(text):
    return seq([dict(byte=dict(value=b)) for b in text.encode()])


def integer(n):
    return dict(integer=dict(type=dict(bits=64, signed=False), value=n))


def replay(root):
    os.chdir(root)
    program = json.loads(run("canonicalize", source)["json"])
    Path("program.json").write_text(json.dumps(program))
    ledger = run("obligations", "program.json")["obligations"]
    argv_reads = [r for r in ledger if "::run::" in r["subject"] and "sequence-index-bounds" in r["identity"]]
    assert len(argv_reads) == 7 and all(r["status"] == "PASS" and
        r["method"] == "language-guarded-sequence-range" for r in argv_reads)
    assert all(r["status"] == "PASS" for r in ledger if "integer-overflow" in r["identity"])
    assert any("::run::" in r["subject"] and r["method"] == "language-range-arithmetic-sound"
               for r in ledger)
    for name in ("encode_digest_64", "encode_fingerprint_32", "format_sha256_id"):
        accesses = [r for r in ledger if f":mncs.std.hex.v1::{name}::" in r["subject"]
                    and any(k in r["identity"] for k in ("sequence-index-bounds", "sequence-replace-bounds"))]
        assert len(accesses) == 3 and all(r["status"] == "PASS" for r in accesses), accesses
        assert sum("sequence-replace-bounds" in r["identity"] for r in accesses) == 2
    report = run("iteration-steps", "program.json")
    bounds = next(row["bounds"] for row in report["returningCalls"]
                  if row["subject"] == "mncs:0.2:function:mncs.environment.pressure_sync.v1::run")
    assert bounds == dict(minSteps=16, maxSteps=88086292, exact=False)
    context = next(r for r in program["record_types"] if r["name"] == "ApplicationContext")
    fields = dict(application_identity=data("a" * 32), argv_count=integer(3),
                  argv=seq([data(s) for s in ["inventory.json", "commons.json", "plan.json"]]),
                  environment=seq([]), environment_count=integer(0), current_dir=data("."), stdin=data(""))
    arg = dict(record=dict(type_identity=context["identity"], name=context["name"],
                           fields=[[f["name"], fields[f["name"]]] for f in context["fields"]]))
    request = dict(schema_version="0.1", arguments=[arg], step_budget=bounds["maxSteps"],
                   target=dict(module="mncs.environment.pressure_sync.v1", function="run"),
                   policy=dict(effects="realize"),
                   host_grants=[dict(capability="snapshot", locator=str(root), bytes=[])])
    # Invalid lengths must return before any snapshot access, even with no grant.
    for n in (0, 1, 2, 4):
        values = dict(fields, argv_count=integer(n), argv=seq([data(str(i)) for i in range(n)]))
        short = dict(record=dict(arg["record"], fields=[[f["name"], values[f["name"]]] for f in context["fields"]]))
        Path("request.json").write_text(json.dumps(dict(request, arguments=[short], host_grants=[])))
        result = run("execute", "program.json", "request.json")
        assert result["steps"] == bounds["minSteps"]
        assert dict(result["returned"][0]["record"]["fields"])["exit_code"]["integer"]["value"] == 2
    Path("request.json").write_text(json.dumps(request))
    row = dict(repository="demo", path="reports", identity="a", revision="a"*40, sha256="b"*64)
    authority = dict(schema_version="mncs.commons/1", revision="c"*40, visible=["p"],
                     observations=[dict(source=row, pressure="p", accepted=True)])
    Path("commons.json").write_text(json.dumps(authority))
    output = Path("plan.json")
    for sources, code, decisions in [
        ([row], 0, [0]),
        ([dict(row, revision="d"*40), dict(row, identity="b")], 5, [2, 1]),
        ([row, row], 3, None),
        ([dict(row, sha256="x"*64)], 3, None),
    ]:
        output.unlink(missing_ok=True)
        Path("inventory.json").write_text(json.dumps(dict(schema_version="mncs.pressures/1", sources=sources)))
        result = run("execute", "program.json", "request.json")
        assert result["status"] == "returned" and bounds["minSteps"] <= result["steps"] <= bounds["maxSteps"]
        assert dict(result["returned"][0]["record"]["fields"])["exit_code"]["integer"]["value"] == code
        if decisions is None:
            assert not output.exists()
        else:
            plan = json.loads(output.read_bytes())
            assert plan["sources"] == sources and plan["decisions"][:len(sources)] == decisions
            assert plan["current"] == decisions.count(0)
        print(code, decisions, result["steps"])


with tempfile.TemporaryDirectory() as directory:
    previous = Path.cwd()
    try:
        replay(Path(directory).resolve())
    finally:
        os.chdir(previous)
