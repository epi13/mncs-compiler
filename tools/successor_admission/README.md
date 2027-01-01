# Candidate and rollback admission

Run `check.json` with either `candidate` or `rollback`. The two identities are independent. A rejected candidate never selects its parent automatically. No installed producer, active generation or repository pin is read or changed by this check.

In the command below, `ROOT` names the immutable source snapshot, `BUILD` the three checkout reconstructions, and `PROOF` a directory containing only their unmodified `proof.json`. Set `PARENT` to the paged index bootstrap ELF used by the builder, `VM` to the canonical VM executable, `LIB` to the standard library root and `MODE` to the requested identity. Use absolute paths. Run from the checkout containing this verifier. The rollback snapshot uses the unchanged checkout sources. The candidate uses the staged, patched checkout. The tool requires the same GCC bytes at `/usr/bin/gcc` as the qualifying builder.

```text
mncs-gen10 run-app tools/successor_admission/check.json --no-cache --library "$LIB" --grant-fs fs_root="$PROOF" --grant-process process_capability="$VM" --step-budget 128000000 \
  --grant-sha256 inputs="$ROOT/bootstrap/stdlib/utf8_primitives.mncs" --grant-sha256 inputs="$ROOT/bootstrap/stdlib/utf8_scalar.mncs" --grant-sha256 inputs="$ROOT/bootstrap/stdlib/text_utf8.mncs" \
  --grant-sha256 inputs="$ROOT/src/compiler/source.mncs" --grant-sha256 inputs="$ROOT/src/compiler/decl_lex.mncs" --grant-sha256 inputs="$ROOT/src/compiler/lexer.mncs" --grant-sha256 inputs="$ROOT/src/compiler/parser.mncs" \
  --grant-sha256 inputs="$ROOT/src/compiler/decl.mncs" --grant-sha256 inputs="$ROOT/src/compiler/decl_prove.mncs" --grant-sha256 inputs="$ROOT/src/compiler/segment.mncs" --grant-sha256 inputs="$ROOT/src/compiler/flow.mncs" \
  --grant-sha256 inputs="$ROOT/src/compiler/ssa.mncs" --grant-sha256 inputs="$ROOT/src/compiler/project.mncs" --grant-sha256 inputs="$ROOT/src/compiler/vm_emit.mncs" --grant-sha256 inputs="$ROOT/bootstrap/10_vm_emit_4096_compiler_caller.mncs" \
  --grant-sha256 inputs="$PROOF/proof.json" --grant-sha256 inputs="$BUILD/third/stage3.elf" --grant-sha256 inputs="$PARENT" --grant-sha256 inputs="$VM" --grant-sha256 inputs=/usr/bin/gcc \
  --grant-sha256 inputs="$BUILD/first/compiler.json" --grant-sha256 inputs="$BUILD/first/stage3.c" --grant-sha256 inputs="$BUILD/first/stage3.elf" \
  --grant-sha256 inputs="$BUILD/second/compiler.json" --grant-sha256 inputs="$BUILD/second/stage3.c" --grant-sha256 inputs="$BUILD/second/stage3.elf" \
  --grant-sha256 inputs="$BUILD/third/compiler.json" --grant-sha256 inputs="$BUILD/third/stage3.c" --grant-sha256 inputs="$BUILD/third/stage3.elf" \
  -- "$MODE" "$VM" "$BUILD/first/compiler.json" "$BUILD/second/compiler.json" "$BUILD/third/compiler.json" </dev/null
```

## Trust boundary

The shared `mncs.compiler.successor.v1` module consumes exactly 544 bytes from the first 17 grants in the order above. They are raw SHA-256 digests of the 15 source files in producer ABI order, the canonical proof, and the executable. The immutable caller must bind the same executable and data for measurement and use. Path substitution or a concurrent filesystem writer is outside this assurance. Use a protected, read-only tree. This compact check is for the dispatch path after qualification.

The standalone check additionally measures the bootstrap producer, VM, GCC, and every stage's transport, C and ELF. It reads the proof independently. Only the 7,922-byte checkout-rebuild/1 layout with the reviewed labels, ABI, header, whitespace and terminator is accepted. The proof's complete digest participates in the identity. The verifier also masks only the 60 stage digest positions to check the fixed schema bytes separately and compares all values to measurements or VM responses. A new layout needs explicit review.

Stages two and three must match in full. Stage one uses the paged parent, so its provenance and transport can differ. C and ELF must agree across all stages. Each transport is admitted by an independent invocation of the measured VM. The verifier requires successful, untruncated output with the expected leading artifact identity and final admitted status. It does not use the VM's local build observation as attestation. The only successful output is the verified ELF digest as 64 lowercase hex bytes.

| Exit | Meaning |
| --- | --- |
| 2–3 | Invocation or proof shape |
| 4 | Candidate or rollback identity |
| 5 | Bootstrap producer, VM or GCC |
| 6–7 | Proof read, digest or layout |
| 8–9 | Fixed point or lineage |
| 10 | Canonical VM admission or identity mismatch |

## Negative test for the dispatch path

Run `probe.json` with the same library, budget and first 17 SHA-256 grants through the third ELF. Omit the filesystem, process and other grants. Pass the mode and either `low` or `high` after `--`. Run both halves separately to stay within the 128000000 step limit. It first requires that precisely the requested mode accepts the measurements. It then tests every shorter prefix from 0 to 543 bytes, a one-byte extension, and a low-bit change at each of the 544 byte positions. Both roles must refuse every altered input. Success prints `272` per half. The probe never modifies any file.
