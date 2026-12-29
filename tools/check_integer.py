"""Exercise typed integer boundaries through native compilation and VM readback."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import gen9


def cases():
    for width in (8, 16, 32, 64):
        for signed in (False, True):
            name = ("i" if signed else "u") + str(width)
            lower = -(1 << (width - 1)) if signed else 0
            upper = (1 << (width - signed)) - 1
            for value in (lower, upper, lower - 1, upper + 1):
                yield name, f"return {value};", value if lower <= value <= upper else None
    yield "u64", "return 18446744073709551616000;", None
    yield "i64", "return -18446744073709551616;", None
    yield "u64", "return " + "0" * 1024 + "1;", None
    yield "u8", "let x: u8 = 256; return x;", None
    yield "u64", "return 1 + 18446744073709551616;", None
    yield "i64", "return 1 + 9223372036854775808;", None
    yield "u64", "return 18446744073709551615 - 1;", 2**64 - 2
    yield "i8", "return -128 + 1;", -127
    yield "u64", "return 0 -% 1;", 2**64 - 1
    yield "u64", "return -0;", 0


def verify(compiler, vm):
    results = []
    fn = "audit.integer::value"
    with tempfile.TemporaryDirectory() as tmp:
        args = Path(tmp) / "args"
        args.write_text("[]")
        for index, (ty, body, value) in enumerate(cases()):
            raw = (
                f"mncs 0.19; module audit.integer; fn value() -> (r: {ty}) "
                f"{{ {body} }}\n"
            ).encode()
            out = Path(tmp) / f"{index}.json"
            row = dict(type=ty, body=body)
            results.append(row)
            try:
                info = gen9.build(
                    [("00_integer.mncs", raw)], "mncs:0.2:function:" + fn,
                    compiler, vm, out, gen10=True,
                )
            except gen9.EmitterRejection as error:
                if value is not None or out.exists() or " phase=1 source_bytes=" not in str(error):
                    raise
                row["rejected"] = str(error)
                continue
            if value is None:
                raise ValueError(f"accepted out-of-range {ty} body {body}")
            artifact = json.loads(out.read_bytes())
            ssa = "mncs:0.4:ssa:function:" + fn
            semantic = "mncs:0.2:function:" + fn
            if (artifact["schema_version"] != "mncs.vm.artifact/1"
                    or artifact["artifact_id"] != info["artifact_id"]
                    or artifact["callables"] != [dict(module="audit.integer", name="value",
                                                       function=ssa, semantic=semantic)]
                    or set(artifact["code"]) != {"mncs-selected-ssa"}
                    or set(artifact["code"]["mncs-selected-ssa"]["module"]) != {"nodes", "root"}):
                raise ValueError(f"incorrect frozen artifact for {ty} {body}")
            expected = dict(value=value, bits=int(ty[1:]), signed=ty.startswith("i"))
            for flag, target in (("--callable", fn), ("--function", ssa), ("--function", semantic)):
                result = json.loads(subprocess.check_output(
                    [vm, "run", "--artifact", out, flag, target, "--args", args], timeout=60
                ))
                record = result["record"]
                if record["artifact_id"] != info["artifact_id"]:
                    raise ValueError("VM executed a different artifact")
                if target == semantic:
                    if result["outcome"]["kind"] != "invalid_request" or record["returned"]:
                        raise ValueError("semantic identity accepted as SSA identity")
                    continue
                if (result["outcome"]["kind"] != "completed"
                        or record["callable_function"] != ssa or record["callable_name"] != fn
                        or record["returned"] != [{"Integer": expected}]
                        or type(record["returned"][0]["Integer"]["value"]) is not int):
                    raise ValueError(f"incorrect readback for {ty} {body} via {flag}")
            row.update(artifact=info["artifact_id"], returned=expected)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--vm", type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
