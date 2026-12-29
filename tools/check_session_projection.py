"""Qualify Environment session persistence and probe Profile 0.18 HostCall lowering."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BYTECODE = "mncs-research-bytecode"
COMPILED = ("mncs-c11", "mncs-cranelift", "mncs-llvm-ir", "mncs-portable-wasm-mvp")


def matrix(cli, root):
    rows = {}
    for backend in (BYTECODE, *COMPILED):
        output = root / backend
        subprocess.run([cli, "compile", HERE / "structured_effects.mncs", "--target", backend,
                        "--emit", "backend", "--output-dir", output, "--quiet"],
                       cwd=root, check=True, stdout=subprocess.DEVNULL, timeout=120)
        artifact = output / "backend.json"
        if artifact.exists():
            built = json.loads(artifact.read_bytes())
            if built["backend"]["name"] != backend or not built["bytes_hex"]:
                raise ValueError(backend)
            rows[backend] = {"emitted": True, "bytes_sha256": built["bytes_sha256"]}
            continue
        result = json.loads((output / "result.json").read_bytes())
        messages = [r["message"] for r in result["diagnostics"]
                    if r["kind"] == "unavailable_backend_capability"]
        refused = [fn for fn in ("read", "write", "digest")
                   if any(f"::{fn}): host calls are unsupported" in m
                          for m in messages)]
        if len(refused) != 3 or result["status"] != "completed_with_unresolved_obligations":
            raise ValueError((backend, messages))
        rows[backend] = {"emitted": False, "unsupported": refused}
    if not rows[BYTECODE]["emitted"]:
        raise ValueError("bytecode unavailable")
    return rows


def replay(cli, environment, stdlib, root):
    library = root / "library"
    inputs = {}
    for src, rel in [(environment / "src", "environment/session.mncs"),
                     *((stdlib / "library", f"std/{name}.mncs") for name in ("encoding", "hex", "sha256"))]:
        path = library / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, path)
        inputs[rel] = sha256(path.read_bytes()).hexdigest()
    for name in ("structured_effects.mncs", "session_projection.mncs"):
        inputs[name] = sha256((HERE / name).read_bytes()).hexdigest()
    (root / "args.json").write_text("[]")

    def call(fn, granted=True):
        grants = ["--grant-structured", "snapshot"] if granted else []
        proc = subprocess.run([cli, "call", HERE / "session_projection.mncs", "--module",
                               "proof.session", "--function", fn, "--library", library,
                               "--args", "args.json", "--no-cache", "--step-budget", "20000000",
                               *grants], cwd=root, capture_output=True, timeout=120)
        result = json.loads(proc.stdout)["call"]
        if not granted:
            if (proc.returncode != 3 or result["status"] != "unsupported"
                    or "matching grant" not in result["failure_reason"]):
                raise ValueError("unexpected grant decision")
            return result["status"]
        proc.check_returncode()
        effects = (["structured_digest", "structured_write"] if fn == "publish" else
                   ["structured_read", "structured_digest"])
        if (result["backend"] != BYTECODE or result["status"] != "returned"
                or [e["kind"] for e in result["effects"]] != effects):
            raise ValueError((fn, result["status"]))
        return result["returned"][0]

    path = root / "s.json"
    written = call("publish")["integer"]["value"]
    raw = path.read_bytes()
    snapshot = json.loads(raw)
    state = snapshot["state"]
    digest = sha256(json.dumps(state, sort_keys=True, separators=(",", ":")).encode()).digest()
    if (written != len(raw) or snapshot["schema_version"] != "s/1"
            or bytes(snapshot["digest"]) != digest or state["generation"] != 2
            or state["lifecycle"] != 1 or state["writable_repo_count"] != 2
            or state["scratch"]["bytes_reserved"] != 4096 or not state["scratch"]["active"]):
        raise ValueError("unexpected checkpoint")
    denied = call("reopen", False)
    if path.read_bytes() != raw or call("reopen")["boolean"]["value"] is not True:
        raise ValueError("cold reopen failed")
    state["writable_repo_count"] = 3
    path.write_text(json.dumps(snapshot))
    if call("reopen")["boolean"]["value"] is not False:
        raise ValueError("changed record passed the digest check")
    return dict(cli_sha256=sha256(cli.read_bytes()).hexdigest(), inputs=inputs,
                snapshot_bytes=written, state_digest=digest.hex(), missing_grant=denied,
                resumed_generation=3, changed_record_accepted=False, targets=matrix(cli, root))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(replay(*(Path(p).resolve() for p in sys.argv[1:]), Path(directory)), indent=2))
