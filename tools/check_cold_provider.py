"""Replay pinned provider cases without the former parent compiler or VM checkout."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from check_provider_stack import example
import gen9


def check(compiler):
    proof = json.loads(gen9.PROVIDER_STACK.with_name("provider-stack-memory.json").read_bytes())
    if gen9.digest(compiler.read_bytes()) != gen9.PROVIDER_STACK_SHA256 or proof["child"] != gen9.PROVIDER_STACK_SHA256:
        raise ValueError("expected provider stack compiler")
    with tempfile.TemporaryDirectory() as folder:
        request = Path(folder) / "request"
        for size in (3, 64):
            for case in ("ok", "missing", "cycle"):
                label = f"{size}-{case}"
                expected = proof["cases"][label]
                payload, _ = gen9.project_snapshot(example(size, case), "mncs:0.2:function:proof.top::run")
                if gen9.digest(payload) != expected["input_sha256"]:
                    raise ValueError(f"{label} input drift")
                request.write_bytes(payload)
                reply = Path(folder) / label
                subprocess.run([compiler, request, reply], check=True, timeout=60)
                wire = reply.read_bytes()
                if gen9.digest(wire) != expected["output_sha256"]:
                    raise ValueError(f"{label} wire drift")
                result = json.loads(wire, object_hook=gen9.decode)["value"]
                if result["ok"] != (case == "ok") or result["error_code"] != expected["error"] or result["instruction_count"] != expected["instructions"]:
                    raise ValueError(f"{label} result drift")
                print(label, "passed")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
