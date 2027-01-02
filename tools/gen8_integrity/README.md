# Verify the frozen Gen 8 qualification

This MNCS application verifies the historical generation set ending at gen8_839a18e71119. It checks the reviewed qualification, historical integrity record and matrix, thirteen components, eight fixed-point receipts, eight compiler and provenance pairs, the compressed compiler and its manifest and sidecar, fifteen source files and the canonical VM. It recomputes the source manifest and requires fresh admission of the Gen 8 compiler under its expected artifact identity. It never writes the checkout or changes a selector.

Use an immutable checkout and authenticated local custody directory containing all eight generations. See the [archive guide](../custody/README.md) if Gen 8 needs restoration. The exact retained names, including two legacy double-suffix sidecars, appear in the [ordered inventory](../../evidence/convergence/pure/integrity/inputs.sha256). A machine with only the Git archives cannot verify the earlier seven custody pairs. Keep the VM executable and compiler passed after -- identical to the files bound by their grants. Use the supported local process provider. Do not run with concurrent writers.

The sealing revision predates the final SSA correction. Recover the compiler sources from the qualification commit in a new private directory. The current bootstrap library and caller still match the archived inputs, and the application checks them. To check a proposed working tree against the sealed generation, instead set HISTORY to its absolute root. Changes since Gen 8 should fail this check.

From the Compiler root with sibling Stdlib and VM checkouts, run the following. Override CUSTODY for linked worktrees. Require successful staging before running the application.

```
HISTORY=$(mktemp -d)
git archive dad1f40e2be6e952dc9bf206205a44a7b09d48cc src/compiler | tar -xC "$HISTORY"
CUSTODY="$PWD/.build/artifact-custody"
VM=$(realpath ../mncs-vm/target/release/mncs-vm)
LIB=$(realpath ../mncs-stdlib/library)
mncs-gen10 run-app tools/gen8_integrity/app.json --no-cache --library "$LIB" --step-budget 128000000 \
  --grant-process process_capability="$VM" \
  --grant-sha256 inputs="evidence/phase3-gen8-production-qualification-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-integrity-20261224.json" \
  --grant-sha256 inputs="evidence/SELF-HOST-MATRIX.json" \
  --grant-sha256 inputs="evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-core-conformance-15-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-baseline-expansion-precheck-20261224.json" \
  --grant-sha256 inputs="evidence/phase3-gen8-ecosystem-expansion-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-crypto-helper-regression-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-diagnostic-recovery-precheck-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-non-vm-c11-qualification-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-native-compiler-fixed-point-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-native-payload-parity-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-ssa-regression-suite-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-sequence-replace-focused-20261224.json" \
  --grant-sha256 inputs="evidence/gen8-opt-in-rollback-verification-20261224.json" \
  --grant-sha256 inputs="evidence/ecosystem-production-inventory-20261220.json" \
  --grant-sha256 inputs="evidence/self-host-stage1-stage2-vm-emit-4096-fixed-point-20261210.json" \
  --grant-sha256 inputs="evidence/stage2-successor-fixed-point-20261212.json" \
  --grant-sha256 inputs="evidence/stage2-gen3-17e820c-fixed-point-and-parity-20261214.json" \
  --grant-sha256 inputs="evidence/stage2-gen4-b5b93b4-fixed-point-20261216.json" \
  --grant-sha256 inputs="evidence/stage2-gen5-c0a09e7-fixed-point-20261218.json" \
  --grant-sha256 inputs="evidence/stage2-gen6-35b9065-fixed-point-20261220.json" \
  --grant-sha256 inputs="evidence/stage2-gen7-e16b2a4-fixed-point-20261221.json" \
  --grant-sha256 inputs="evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json" \
  --grant-sha256 inputs="$CUSTODY/hosted-project-emission-20261129/vm_emit_4096_1024_stage2_vm_self_consumed.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/hosted-project-emission-20261129/vm_emit_4096_1024_stage2_vm_self_consumed.artifact.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/hosted-project-emission-20261129/successor-fixed-point-707a6f582027/vm_emit_4096_1024_successor_rebuilt_fixed_point.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/hosted-project-emission-20261129/successor-fixed-point-707a6f582027/vm_emit_4096_1024_successor_rebuilt_fixed_point.artifact.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-1f63ce432553-from-707a6f582027/vm_emit_4096_1024_gen_1f63ce432553.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-1f63ce432553-from-707a6f582027/vm_emit_4096_1024_gen_1f63ce432553.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-f9bcac7876f2-from-7d7492686966/vm_emit_4096_1024_gen_f9bcac7876f2.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-f9bcac7876f2-from-7d7492686966/vm_emit_4096_1024_gen_f9bcac7876f2.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-2c8b6671ef3d-from-356c92130211/vm_emit_4096_1024_gen_2c8b6671ef3d.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-2c8b6671ef3d-from-356c92130211/vm_emit_4096_1024_gen_2c8b6671ef3d.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-d28e10316bda-from-634906126fa9/vm_emit_4096_1024_gen_d28e10316bda.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-d28e10316bda-from-634906126fa9/vm_emit_4096_1024_gen_d28e10316bda.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-34c4c06c4487-from-f21568284291/vm_emit_4096_1024_gen_34c4c06c4487.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-34c4c06c4487-from-f21568284291/vm_emit_4096_1024_gen_34c4c06c4487.artifact.provenance.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-839a18e71119-from-93a3e0c68825/vm_emit_4096_1024_gen_839a18e71119.artifact.json" \
  --grant-sha256 inputs="$CUSTODY/compiler-succession/gen-839a18e71119-from-93a3e0c68825/vm_emit_4096_1024_gen_839a18e71119.artifact.provenance.json" \
  --grant-sha256 inputs="artifacts/gen8/manifest.json" \
  --grant-sha256 inputs="artifacts/gen8/compiler.artifact.json.gz" \
  --grant-sha256 inputs="artifacts/gen8/compiler.artifact.provenance.json" \
  --grant-sha256 inputs="bootstrap/stdlib/utf8_primitives.mncs" \
  --grant-sha256 inputs="bootstrap/stdlib/utf8_scalar.mncs" \
  --grant-sha256 inputs="bootstrap/stdlib/text_utf8.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/source.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/decl_lex.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/lexer.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/parser.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/decl.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/decl_prove.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/segment.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/flow.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/ssa.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/project.mncs" \
  --grant-sha256 inputs="$HISTORY/src/compiler/vm_emit.mncs" \
  --grant-sha256 inputs="bootstrap/10_vm_emit_4096_compiler_caller.mncs" \
  --grant-sha256 inputs="$VM" \
  -- "$VM" "$CUSTODY/compiler-succession/gen-839a18e71119-from-93a3e0c68825/vm_emit_4096_1024_gen_839a18e71119.artifact.json" <tools/gen8_integrity/closure
```

Require exit zero and the exact 64-byte lowercase digest 839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e on stdout. Discard output after interruption or failure. A successful check revalidates the [existing observation](../../evidence/gen8-integrity-20261224.json) without changing its original timestamp. No invocation selects a generation dynamically or produces a new fixed point. New receipts, VM builds, generation sets, paths or labels require review against the archive before changing this verifier.

Run the uncached fixture control independently of custody and the VM.

```
mncs-gen10 run-app tools/gen8_integrity/controls.json --no-cache --library ../mncs-stdlib/library --step-budget 128000000 --grant-fs fs_root=tools/gen8_integrity
```
