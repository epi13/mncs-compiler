"""Check literal bits on the native compiler wire, including signed underflow."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import gen9


def check(compiler):
    cases = {
        "0.0": 0, "1e-325": 0, "2e-324": 0,
        "2.4703282292062327e-324": 0, "2.4703282292062328e-324": 1,
        "3e-324": 1, "4e-324": 1, "5e-324": 1, "7e-324": 1,
        "8e-324": 2, "1e-323": 2, "2.225073858507201e-308": (1 << 52) - 1,
        "2.2250738585072014e-308": 1 << 52, "1.0": 0x3ff0000000000000,
    }
    target = "mncs:0.2:function:proof.float_input::value"
    with tempfile.TemporaryDirectory() as tmp:
        request, reply = Path(tmp) / "source", Path(tmp) / "wire"
        for text, bits in cases.items():
            for sign in ("", "-"):
                expr = sign + text
                source = ("mncs 0.19; module proof.float_input; "
                          f"fn value() -> (result: f64) {{ return {expr}; }}")
                request.write_bytes(gen9.project_snapshot([("value.mncs", source.encode())], target)[0])
                reply.unlink(missing_ok=True)
                subprocess.run([compiler, request, reply], check=True, timeout=60)
                result = json.loads(reply.read_bytes(), object_hook=gen9.decode)["value"]
                assert result["ok"] and result["instruction_count"] == 1, expr
                fn = result["functions"]["$p"]["head"]
                block = fn["blocks"]["$p"]["head"]
                op = block["instructions"]["$p"]["head"]
                assert op["opcode"] == 26 and op["ty"]["bits"] == 64, expr
                expected = bits | ((1 << 63) if sign else 0)
                assert op["imm_u64"] == expected, (expr, op["imm_u64"], expected)
    print(f"Verified {2 * len(cases)} native binary64 literal encodings")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
