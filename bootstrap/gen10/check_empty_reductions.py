"""A generic exact dimension can be instantiated with zero at the host boundary."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

cli, numerics = sys.argv[1:]
library = Path(numerics).resolve() / "src"
os.environ["MNCS_LIBRARY_PATH"] = str(library)
source = library / "numerics/vec_float_reduce.mncs"
report = json.loads(subprocess.check_output([cli, "obligations", source], timeout=120))
tests = []
for fn in ("mean", "min", "max", "linf"):
    kind = "float-finite" if fn == "mean" else "sequence-index-bounds"
    row, = (r for r in report["obligations"] if f"::{fn}::" in r["subject"]
            and f":{kind}:" in r["identity"])
    if row["status"] != "UNKNOWN" or not row.get("fallback"):
        raise SystemExit(("lost empty input check", row))
    item = case(fn, fn, [{"sequence": {"values": []}}], None,
                module="mncs.numerics.vec_float_reduce.v1")
    item["request"]["type_arguments"] = [{"kind": "nat", "value": 0}]
    tests.append(item)

with tempfile.TemporaryDirectory() as tmp:
    run(source, tests, Path(tmp))
