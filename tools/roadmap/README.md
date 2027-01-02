# Project verified Gen 8 milestones

The [MNCS application](project.mncs) generates a proposed evidence and intent pair in a private directory. It requires the two reviewed Gen 8 receipts, in order. The first establishes the passing fixed point and the second records passing production qualification for gen8_839a18e71119. A different receipt requires review of its status, generation, schema and digest before changing the grants accepted by the application.

From the Compiler root, set STD to the Stdlib library and WORK to an empty private directory. Keep inputs immutable. Stage the project evidence as a and intent as b. Do not use the live .mncs directory as the filesystem grant.

```
cp .mncs/project-evidence.json "$WORK/a"
cp .mncs/project-state.json "$WORK/b"
mncs-gen10 run-app tools/roadmap/app.json --no-cache --library "$STD" \
  --step-budget 128000000 --grant-fs fs_root="$WORK" \
  --grant-sha256 inputs=evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json \
  --grant-sha256 inputs=evidence/phase3-gen8-production-qualification-20261224.json
```

Require exit zero and the 64-byte subject digest. Review y as project-evidence.json and z as project-state.json together. Discard the directory after interruption or error. A failed second write can leave an incomplete pair. Publication remains a separate repository edit.

The input profile is the repository's project intent v1 and evidence map with unescaped printable ASCII strings, arrays and objects. It accepts up to 4,096 bytes per file including formatted output, 64 members per container and 64 levels. The application rejects duplicate keys, replaces the two generation milestones and their evidence, and preserves unrelated entries in order. It computes each identity over compact JSON with lexically sorted keys, keeping array order. The proof identity excludes its own receipt_identity field. Recompute on any input, receipt, library, application or runner change. No cache or concurrent writer is assumed.

Run controls.json with the same libraries and budget without grants. See [replay and refusal checks](../../evidence/convergence/pure/roadmap/README.md).
