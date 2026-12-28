"""Exercise compiler-owned suite closure through real application-build requests."""
import json
import tempfile
from pathlib import Path

from test_application_build_test_inventory import (
    MODULE, PROBE, SOURCE, app, request, require_inventory, sha,
)


def main():
    source = SOURCE.replace("fn selected_entry", "use suite.middle as mid;\nfn selected_entry")
    source = source.replace("return 7;", "return mid.value();")
    modules = {
        "suite.middle": "mncs 0.18; module suite.middle.v1; use suite.leaf as dep; "
                        "fn value() -> (r: u64) { return dep.answer(); }",
        "suite.leaf": "mncs 0.18; module suite.leaf.v1; fn answer() -> (r: u64) { return 7; }",
        "suite.unused": "mncs 0.18; module suite.unused;",
    }
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        probe = app.Probe(root / "program", executable=PROBE, application_cache_dir=root / "app")

        def build(**changes):
            req = dict(request(source, modules=modules), **changes)
            response, _ = probe.send({"compile_application": req})
            closure = require_inventory(response)["resolution_closure"]
            assert closure["complete"] is True
            rows = closure["modules"]
            assert [row["module"] for row in rows] == ["suite.leaf.v1", "suite.middle.v1", MODULE]
            for row in rows:
                text = req["root_source"] if row["module"] == MODULE else modules[row["source_path"]]
                assert row["artifact_identity"] == sha(text.encode())
            assert closure["closure_digest"] == sha(
                json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            )
            return closure

        try:
            baseline = build()
            assert build() == baseline
            assert build(root_source_id="other/checkout.mncs") == baseline
            modules["suite.unused"] += "\n"
            assert build() == baseline
            changed = build(capabilities=["test_artifact.read"])
            assert changed["compile_configuration"] != baseline["compile_configuration"]
            assert changed["closure_digest"] == baseline["closure_digest"]
            assert build(root_source=source + "\n")["closure_digest"] != baseline["closure_digest"]
            modules["suite.leaf"] = modules["suite.leaf"].replace("7;", "9;")
            edited = build()
            assert edited["closure_digest"] != baseline["closure_digest"]
            assert edited["compile_configuration"] == baseline["compile_configuration"]
            del modules["suite.leaf"]
            rejected, _ = probe.send({"compile_application": request(source, modules=modules)})
            assert rejected["status"] != "verified" and not rejected.get("source_test_inventory")
            print(json.dumps(baseline, sort_keys=True))
        finally:
            probe.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions for inventory qualification")
    main()
