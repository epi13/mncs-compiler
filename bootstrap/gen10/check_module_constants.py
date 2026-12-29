"""Verify module-local folding, scope and validation even for unused constants."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(__file__).with_name("module_constants.mncs")
cli = sys.argv[1]


def canonical(path, reject=None):
    proc = subprocess.run([cli, "canonicalize", path], capture_output=True, timeout=60)
    output = json.loads(proc.stdout)
    if reject:
        if proc.returncode != 2 or reject not in {item["code"] for item in output}:
            raise SystemExit(f"Expected {reject} for {path.read_text()}: {output}")
    elif proc.returncode:
        raise SystemExit(output)
    else:
        return output["json"]


with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "case.mncs"
    inline = "\n".join(line for line in source.read_text().splitlines()
                       if not line.startswith("const "))
    for name, value in [("ALLOW", "7"), ("ACTIVE", "true"), ("RATE", "1.5"),
                        ("LIMIT", "-2147483648")]:
        inline = inline.replace("return " + name + ";", "return " + value + ";", 1)
    path.write_text(inline.replace("xs[ALLOW]", "xs[7]", 1).replace("xs, ALLOW,", "xs, 7,"))
    if canonical(path) != canonical(source):
        raise SystemExit("Named constants changed the canonical inline program")
    header = "mncs 0.19; module pressure.constants; "
    tail = " fn probe() -> (result: u64) { return 7; }"
    bad = [
        "const X: u8 = 256;", "const X: i8 = -129;", "const X: bool = 1;",
        "const X: u8 = (255 + 1) - 1;", "const X: u64 = 1 / 0;",
        "const X: f64 = 1.0 / -0.0;", "const X: f64 = 1.0e308 * 2.0;",
        "const X: f64 = 9007199254740993;", "const X: u64 = probe();",
        "const X: u64 = X;", "const X: u64 = Y; const Y: u64 = 1;",
        "const X: u8 = 1; const Y: u64 = X;",
    ]
    for declaration in bad:
        path.write_text(header + declaration + tail)
        canonical(path, "MNE306")
    for declaration in ("const X: u64 = 1; const X: u64 = 2;", "const probe: u64 = 1;"):
        path.write_text(header + declaration + tail)
        canonical(path, "MNE305")
    path.write_text(header + "const X: u8 = 7;" + tail.replace("return 7", "return X"))
    canonical(path, "MNE117")
    path.write_text(header.replace("0.19", "0.18") + "const X: u64 = 7;" + tail)
    canonical(path, "MNP006")
    for expr, code in [("xs[K]", "MNE192"), ("replace(xs, K, 0)", "MNE192"),
                       ("copy_span(xs, 0, xs, K, 1)", "MNE271")]:
        result = "u64" if expr.startswith("xs") else "[u64; 8]"
        path.write_text(header + "const K: u64 = 4 * 2; fn bad(xs: [u64; 8]) -> "
                        f"(result: {result}) {{ return {expr}; }}")
        canonical(path, code)
print("Verified canonical folding, shadowing, exact bounds and 19 rejection cases")
