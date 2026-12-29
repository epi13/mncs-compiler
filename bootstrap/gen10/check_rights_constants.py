"""Exercise production LF-2 and LF-3 against independent Rights goldens."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

cli = sys.argv[1]
language = Path(sys.argv[2]) / "language"
baseline = Path(sys.argv[3]) / "language"
named = (language / "gen10" / "rights_policy.mncs").read_text()
inline = named
if named.count("_ => Severity.Review,") != 1 or named.count("_ => Severity.Finding,") != 1:
    raise SystemExit("Missing nested severity defaults")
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
    declaration = f"const {label}: i32 = {code};"
    use = prefix + label + " {"
    if named.count(declaration) != 1 or named.count(use) != 1:
        raise SystemExit(f"Unexpected Rights code table for {field} {code}")
    inline = inline.replace(declaration, "").replace(use, prefix + str(code) + " {")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / "policy.mncs"

    def canonical(text):
        path.write_text(text)
        return subprocess.check_output([cli, "canonicalize", path], timeout=90)

    if canonical(inline) != canonical(named):
        raise SystemExit("Rights constants changed the canonical policy")
    for backend in ("mncs-research-bytecode", "mncs-c11", "mncs-llvm-ir",
                    "mncs-cranelift", "mncs-portable-wasm-mvp"):
        for name, count in (("gate-severities", 20), ("policy-evaluation", 20), ("severity-combine", 32)):
            corpus = baseline / "corpora" / f"{name}-corpus.json"
            if corpus.read_bytes() != (language / "corpora" / corpus.name).read_bytes():
                raise SystemExit(f"Changed Rights oracle: {name}")
            out = root / name / backend
            subprocess.run([cli, "experiment", "run", path, "--corpus", corpus,
                            "--backend", backend, "--output-dir", out],
                           stdout=subprocess.DEVNULL, check=True, timeout=180)
            expected = {c["id"]: ("returned", c["expected"])
                        for c in json.loads(corpus.read_bytes())["cases"]}
            data = json.loads((out / "result.json").read_bytes())
            actual = {c["case_id"]: (c["status"], c["returned"]) for c in data["cases"]}
            if (data["status"] != "PASS" or data["backend"]["name"] != backend
                    or len(data["cases"]) != count or len(expected) != count or actual != expected):
                raise SystemExit(f"Rights policy disagreement on {name} {backend}")
        print(f"{backend} passed 72 Rights cases", flush=True)
