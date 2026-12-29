"""Replay CP-0036 through the native producer and the canonical VM."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import gen9


def verify(compiler, vm):
    matrix = json.loads((gen9.ROOT / "evidence/alpine-divmod/matrix.json").read_bytes())
    source = (gen9.ROOT / "pressure/repro/alpine-divmod.mncs").read_text()
    original = "4294967296 % span == 0"
    if source.count(original) != 1:
        raise ValueError("Alpine reproducer changed")
    if len(matrix["rows"]) != 13 or len(matrix["inputs"]) != 7:
        raise ValueError("incomplete Alpine regression matrix")
    rows = []
    for case in matrix["rows"]:
        expr = case["expression"]
        answers = case["candidate"].get("results")
        if expr == "4294967296 % (span as u32) == 0":
            # The old producer published an unsupported u32 constant.
            answers = None
        rows.append(("u64", expr, [x for (x,) in matrix["inputs"]], answers))
    for op in ("/", "%"):
        for ty, maximum in (("u32", 2**32 - 1), ("i32", 2**31 - 1)):
            inputs = [0, 1, 2, 7, 256, maximum]
            answers = [bool(n and (maximum // n if op == "/" else maximum % n) == 1)
                       for n in inputs]
            rows.append((ty, f"{maximum} {op} span == 1", inputs, answers))
            rows.append((ty, f"{maximum + 1} {op} span == 1", inputs, None))

    # The Alpine guard returns false before evaluating a zero divisor.
    # Probe the same inferred narrow operations without that guard as well.
    guarded_count = len(rows)
    guard = "    if span == 0 { return false; }\n"
    if source.count(guard) != 1:
        raise ValueError("Alpine zero guard changed")
    for op, instruction in (("/", "div"), ("%", "mod")):
        trap = dict(kind="program_failure", mode="runtime-failure",
                    detail=f"integer {instruction} overflow or no value")
        for ty, maximum in (("u32", 2**32 - 1), ("i32", 2**31 - 1)):
            inputs = [0, 1, 2, maximum]
            if ty == "i32":
                inputs.extend([-1, -2, -(2**31)])
            # Signed integer division truncates toward zero.
            answers = [trap]
            for divisor in inputs[1:]:
                quotient = (maximum // abs(divisor)) * (-1 if divisor < 0 else 1)
                remainder = maximum - quotient * divisor
                answers.append((quotient if op == "/" else remainder) == 1)
            rows.append((ty, f"{maximum} {op} span == 1", inputs, answers))

    results = []
    fn = "mncs.alpine.literal::probe"
    with tempfile.TemporaryDirectory() as tmp:
        args = Path(tmp) / "args.json"
        for index, (ty, expr, inputs, answers) in enumerate(rows):
            data = source.replace("span: u64", f"span: {ty}").replace(original, expr)
            out = Path(tmp) / f"{index}.json"
            row = dict(type=ty, expression=expr)
            if index >= guarded_count:
                data = data.replace(guard, "")
                row["unguarded"] = True
            results.append(row)
            try:
                info = gen9.build([("00_probe.mncs", data.encode())], "mncs:0.2:function:" + fn,
                                  compiler, vm, out, gen10=True)
            except gen9.EmitterRejection as error:
                if answers is not None or out.exists() or " phase=1 source_bytes=" not in str(error):
                    raise
                if expr.startswith(("4294967296 ", "2147483648 ")):
                    start = data.index(expr)
                    end = start + len(expr.split()[0])
                    if f"source_bytes=[{start},{end})" not in str(error):
                        raise ValueError("range diagnostic missed the dividend") from error
                row["rejected"] = str(error)
                continue
            if answers is None:
                raise ValueError(f"invalid dividend accepted: {expr}")
            row.update(artifact=info["artifact_id"], checks=[])
            for n, answer in zip(inputs, answers, strict=True):
                args.write_text(json.dumps([{"integer": {"type": {"bits": int(ty[1:]), "signed": ty[0] == "i"},
                                                        "value": n}}]))
                run = subprocess.run([vm, "run", "--artifact", out, "--callable", fn, "--args", args],
                                     capture_output=True, timeout=60)
                result = json.loads(run.stdout)
                if isinstance(answer, bool):
                    if (run.returncode or result["outcome"] != {"kind": "completed"}
                            or result["record"]["returned"] != [{"Boolean": answer}]):
                        raise ValueError((expr, n, result))
                elif result["outcome"] != answer or answer["kind"] != "program_failure":
                    raise ValueError((expr, n, result))
                row["checks"].append([n, answer])
    if sum("rejected" in row for row in results) != 8:
        raise ValueError("unexpected rejection coverage")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--vm", type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
