"""Exercise LF-3 on a temporary policy translation and the original Rights goldens."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
language = Path(sys.argv[2]) / "language"
source = (language / "rights_policy.mncs").read_text().replace("mncs 0.6;", "mncs 0.19;")
named = source
declarations = []
for field, code, label in [
    ("rights_basis", 5, "RIGHTS_UNKNOWN"),
    ("third_party", 2, "THIRD_POSSIBLE"),
    ("third_party", 3, "THIRD_UNKNOWN"),
    ("copyright", 6, "COPYRIGHT_UNRESOLVED"),
    ("prov_valid", 1, "PROVENANCE_FAILED"),
    ("prov_valid", 2, "PROVENANCE_INCOMPLETE"),
    ("prov_valid", 3, "PROVENANCE_NOT_RUN"),
    ("human_accept", 1, "HUMAN_REJECTED"),
    ("human_accept", 2, "HUMAN_NOT_REVIEWED"),
]:
    prefix = f"if input.{field}_code == "
    if named.count(prefix + str(code) + " {") != 1:
        raise SystemExit(f"Unexpected Rights code table for {field} {code}")
    declarations.append(f"const {label}: i32 = {code};")
    named = named.replace(prefix + str(code) + " {", prefix + label + " {")
named = named.replace("enum Severity", "\n".join(declarations) + "\n\nenum Severity", 1)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / "policy.mncs"

    def canonical(text):
        path.write_text(text)
        return subprocess.check_output([cli, "canonicalize", path], timeout=90)

    if canonical(source) != canonical(named):
        raise SystemExit("Rights constants changed the canonical policy")
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        for name in ("gate-severities", "policy-evaluation"):
            corpus = language / "corpora" / f"{name}-corpus.json"
            out = root / name / backend
            subprocess.run([cli, "experiment", "run", path, "--corpus", corpus,
                            "--backend", backend, "--output-dir", out],
                           stdout=subprocess.DEVNULL, check=True, timeout=180)
            expected = {c["id"]: ("returned", c["expected"])
                        for c in json.loads(corpus.read_bytes())["cases"]}
            data = json.loads((out / "result.json").read_bytes())
            actual = {c["case_id"]: (c["status"], c["returned"]) for c in data["cases"]}
            if (data["status"] != "PASS" or data["backend"]["name"] != backend
                    or len(data["cases"]) != 20 or len(expected) != 20 or actual != expected):
                raise SystemExit(f"Rights policy disagreement on {name} {backend}")
        print(f"{backend} passed 40 Rights cases", flush=True)
