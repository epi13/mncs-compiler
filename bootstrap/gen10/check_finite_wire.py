"""Check the two directions of mncs.application-call/1 on real modules."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def integer(value):
    return {"integer": {"value": value}}


def main(cli, region, sums):
    with tempfile.TemporaryDirectory() as work:
        args = Path(work) / "args.json"

        def call(source, module, function, values, reject=False):
            args.write_text(json.dumps(values), encoding="utf-8")
            proc = subprocess.run(
                [cli, "call", source, "--module", module, "--function", function,
                 "--args", args], capture_output=True, text=True, timeout=90,
            )
            if not proc.stdout:
                raise RuntimeError(proc.stderr)
            result = json.loads(proc.stdout)
            assert result["schema_version"] == "mncs.application-call/1", result
            assert (result["module"], result["function"]) == (module, function)
            if reject:
                assert proc.returncode == 2 and result["status"] == "invalid_request", result
                assert result["error"].startswith("bad_typed_arguments:"), result
                return
            assert proc.returncode == 0 and result["status"] == "returned", result
            assert result["call"]["status"] == "returned", result
            value, = result["call"]["returned"]
            return value

        def status(record):
            fields = record["record"]["fields"]
            assert len(dict(fields)) == len(fields)
            return dict(fields)["status"]

        doc = "mncs.doc.region"
        for index, (variant, begins, ends) in enumerate([("Missing", 0, 0), ("Invalid", 2, 1), ("Valid", 1, 1)]):
            inputs = [integer(v) for v in (10, begins, ends, 1, 2, 4, 5)]
            observed = status(call(region, doc, "classify_fields", inputs))
            body = observed["finite"]
            assert body == {
                "type_identity": "mncs:0.2:finite-type:mncs.doc.region::RegionStatus",
                "variant_identity": "mncs:0.2:finite-variant:mncs.doc.region::RegionStatus::" + variant,
                "discriminant": index,
            }, body
            for name, tag in [("RegionStatus", variant),
                              (body["type_identity"], body["variant_identity"])]:
                request = {"finite": {"type": name, "variant": tag}}
                assert status(call(region, doc, "empty", [request])) == observed
            call(region, doc, "empty", [observed], reject=True)

        for name, tag in [("Other", "Valid"), ("RegionStatus", "Unknown")]:
            call(region, doc, "empty", [{"finite": {"type": name, "variant": tag}}], reject=True)

        module = "examples.profile06_payload_sums"
        gate = {"record": {"type": "Gate", "fields": {"floor": integer(3)}}}
        for score, variant, field, expected, severity in [
            (7, "Accept", "score", 7, 7), (1, "Block", "reason", -2, 2)
        ]:
            body = call(sums, module, "classify", [integer(score), gate])["finite"]
            assert body["variant_identity"].endswith("::Verdict::" + variant)
            assert body["payload"] == [[field, {"integer": {
                "type": {"bits": 32, "signed": True}, "value": expected
            }}]], body
            request = {"type": body["type_identity"], "variant": body["variant_identity"],
                       "payload": {field: integer(body["payload"][0][1]["integer"]["value"])}}
            value = call(sums, module, "severity", [{"finite": request}])
            assert value["integer"]["value"] == severity, value
            request["payload"] = {"wrong": integer(expected)}
            call(sums, module, "severity", [{"finite": request}], reject=True)
        print("PASS: three Doc statuses, two payload variants, seven invalid requests")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    main(*sys.argv[1:])
