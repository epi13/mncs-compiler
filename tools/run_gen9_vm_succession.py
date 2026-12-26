"""Preflight the frozen Gen 9 closure or execute both VM passes in a retained job."""
import argparse
import json
from pathlib import Path

import compiler_succession as succession

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "evidence/gen9-native-20261225/preflight.json"


def identity(report):
    frozen = report["frozen_compiler_input"]
    return (report["parent_compiler"]["artifact_sha256"],
            frozen["manifest_sha256"], frozen["sealing_compiler_revision"],
            frozen["closure_sources"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="run both long VM passes")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("the succession driver requires Python assertions")
    reference = json.loads(REFERENCE.read_text())
    source = reference["frozen_compiler_input"]
    parent = reference["parent_compiler"]
    options = dict(reference_free=True, parent_generation=parent["generation"],
                   expected_parent_sha256=parent["artifact_sha256"],
                   sealing_compiler_revision=source["sealing_compiler_revision"])
    current = succession.run_preflight(**options)
    if identity(current) != identity(reference):
        raise RuntimeError("parent or frozen Gen 9 input changed")
    frozen = current["frozen_compiler_input"]
    if frozen["locked_stage0_revision"] or frozen["locked_stage0_sha256"]:
        raise RuntimeError("unexpected Stage-0 dependency")
    if frozen["wrapper_sha256"] != source["wrapper_sha256"]:
        raise RuntimeError("compiler wrapper changed")
    # Keep the archived preflight intact. This build uses only the verified VM parent.
    work = Path(current["custody_dir"])
    print(json.dumps({k: frozen[k] for k in ("manifest_sha256", "locked_stage0_sha256",
                                            "canonical_vm_sha256")}), flush=True)
    if not args.execute:
        return
    work.mkdir(parents=True, exist_ok=True)
    (work / "preflight.json").write_text(json.dumps(current, indent=2) + "\n")
    limits = dict(vm_step_budget=100_000_000_000, compiler_cells_limit=30_000_000)
    build = succession.run_build_generation(
        **options, **limits, keep_checkpoint=True, output_path=work / "build.json")
    if build["status"] != "completed" or identity(build) != identity(reference):
        raise RuntimeError("unqualified VM build")
    result = build["build_result"]
    print("VM child", result["artifact_path"], flush=True)
    proof = succession.run_fixed_point_verification(
        child_artifact=Path(result["artifact_path"]), **limits,
        output_path=work / "fixed-point.json")
    if proof["status"] != "passed":
        raise RuntimeError("VM self-build failed")
    print("VM fixed point verified", work / "fixed-point.json")


if __name__ == "__main__":
    main()
