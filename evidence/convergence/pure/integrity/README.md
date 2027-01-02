# Native Gen 8 integrity replay

The [verifier and reproduction command](../../../../tools/gen8_integrity/README.md) replace tools/verify_gen8_integrity.py at 8eac826. That historical command had no tracked live callers. It compared the ambient source tree with the Gen 8 seal and rewrote the historical observation on success. The native command checks an explicit source tree and authenticates the original observation in place. It returns the recomputed manifest digest for an external receipt. The general generation resolver and succession tooling still serve other consumers.

## Basis

The [59 ordered measurements](inputs.sha256) use checkout paths, CUSTODY for the shared artifact store, HISTORY for the isolated qualification snapshot and VM for the canonical executable. Prior to conversion the existing verified generation resolver checked each artifact and its provenance against its fixed-point evidence. The component measurements matched every path and digest in the [passing qualification](../../../phase3-gen8-production-qualification-20261224.json). The eight receipt hashes and eight artifact hashes agreed with the [historical record](../../../gen8-integrity-20261224.json). The Gen 8 custody provenance matched the archive sidecar byte for byte. The new verifier binds the exact bytes through ordered SHA-256 groups. Each group measurement hashes the concatenated binary digests, with no separators. This deliberately rejects even changes to unrelated parts of the frozen matrix.

The source check uses the ordered sizes, page counts and labels from the [archive provenance](../../../../artifacts/gen8/compiler.artifact.provenance.json) and inserts the fifteen measured source hashes into compact sorted JSON. The sealing revision b33b101 differs in ssa.mncs. The qualification revision dad1f40 matches all eleven compiler modules. The other four measurements cover the three bootstrap Stdlib modules and the caller. The application shares the existing canonical VM admission gate. It verifies the exact expected artifact ID, status trailer, complete capture and process result.

## Results

Two uncached checks returned exactly 839a18e71119522dc5ca2886ab6091e82999074d1ca902633390d03565d0842e. The final run took 8.13 seconds wall time with 132,800 KiB peak RSS from GNU time. The first read-only sandbox attempt failed at the process lifecycle gate. The supported local process provider ran both successful checks. The fixture control also returned OK, including an independent fifteen-zero-digest manifest, changed digest, damaged metadata, short source vector and evidence bounds.

| Isolated change | Exit |
|---|---:|
| Missing VM digest grant | 2 |
| Qualification replaced by historical observation | 3 |
| Component replaced by adjacent receipt | 4 |
| Fixed-point receipt replaced by adjacent receipt | 5 |
| First sidecar replaced by second compiler | 6 |
| Archive replaced by provenance | 7 |
| VM digest replaced by provenance | 9 |
| Compiler source replaced by adjacent module | 10 |
| Truncated closure metadata | 10 |
| Current Gen 10 compiler tree supplied as Gen 8 | 10 |
| Gen 7 admission path with unchanged Gen 8 grants | 11 |

All eleven failures had empty stdout. No helper Python, Stage-0 probe, installation, deployment or generation change was needed for the native replay. Runtime dependencies remain the application runner, trusted digest grants, local custody, the canonical VM and operating system.
