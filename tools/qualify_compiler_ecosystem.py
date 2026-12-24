#!/usr/bin/env python3
"""Qualify a compiler using a source-bound, independently collected Stage0 corpus."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import compiler_diagnosis
import ecosystem_gen7_expansion as engine
import test_vm_hosted_vm_emit as hosted

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--compiler-artifact", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--corpus-sources", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.workers <= 4:
        parser.error("workers must be between 1 and 4")

    digest = compiler_diagnosis.file_sha256
    proof = json.loads(args.corpus_sources.read_text())
    corpus = json.loads(args.corpus.read_text())
    lock = json.loads((hosted.BATCH.single_emit.MAIN_ROOT / "mncs-language.lock.json").read_text())
    inventory = json.loads((ROOT / "evidence/ecosystem-production-inventory-20261220.json").read_text())
    assert digest(args.compiler_artifact) == args.expected_sha256, "compiler digest mismatch"
    assert digest(args.corpus) == proof["corpus_sha256"], "corpus digest mismatch"
    assert corpus["stage0_oracle_revision"] == proof["stage0_oracle_revision"] == lock["revision"]
    assert corpus["ecosystem_inventory_sha256"] == proof["ecosystem_inventory_sha256"] == inventory["inventory_sha256"]
    paths = {p for target in corpus["targets"] for _, p in target["source_paths"]}
    assert paths == set(proof["source_sha256"]), "corpus source set mismatch"
    for path, expected in proof["source_sha256"].items():
        assert digest(Path(path)) == expected, f"source changed: {path}"
    admission = hosted.BATCH._admit_artifact(args.compiler_artifact)
    assert admission["ok"], admission

    report = engine.run_gen7_ecosystem_qualification(
        compiler_artifact=args.compiler_artifact, generation=args.generation,
        workers=args.workers, load_stage0_corpus=args.corpus,
    )
    report["stage0_corpus_provenance"] = {
        "corpus_sha256": proof["corpus_sha256"],
        "source_manifest_sha256": hashlib.sha256(
            json.dumps(proof["source_sha256"], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "source_files": len(paths),
        "stage0_oracle_revision": lock["revision"],
        "compiler_admitted": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], sort_keys=True), flush=True)
    return 0 if report["summary"]["compiler_refusals_or_failures"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
