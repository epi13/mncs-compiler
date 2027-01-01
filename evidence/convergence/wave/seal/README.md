# Native sealing of all nine selected ecosystem products

All nine newly attributed artifacts passed canonical VM admission and the same independent behavioral tests used for the [previous seven](../../successor/seal/README.md). [Admission IDs](admissions.tsv) and [file digests](outputs.sha256) are separate measurements. All products report transport-codec:mncs.compiler.native_seal. No pin or installed compiler changed.

## Reproduction

Use the corrected checkout producer and successor evidence in [the previous proof](../../successor/proof.json). The [previous target list](../../../../tools/construction/entry/targets) and [unchanged comparison controllers](../../../../tools/view_cases/README.md) define the inputs. Run [the native projection and sealer](../../../../tools/native_seal/README.md) with the approved compiler, runtime and VM from the [admission ledger](../../successor/admission/README.md). Use the original admitted upstream products for projection only. The compiler producer is 29c7e025. The VM executable is 94dddf6d and the application runner is e2223083. Check the [expanded input hashes](inputs.sha256) in target order. The directory successor denotes Harness. A finite, ordered, expanded JSON module and typed metadata are the actual source of each DAG. No encoder receives an old DAG or seal.

Use direct native mode for eight products. For Fabric run index.json on the same immutable expanded module granted for measurement, then finish.json on the checked intermediate. The applications ran with PATH=/nonexistent and no process grants. The runner supplied the SHA-256 capability for the large source. The encoder checked that measurement against the independent module digest. The finalizer checked the original header, module binding and complete intermediate digest before generating the artifact ID in MNCS. The original one-process attempt exceeded 128 million steps. Both stages retained that same ceiling. The Test assertion product was identical through both routes.

| Selection | Expanded bytes | Rows | Exports | Native file bytes | Replay file bytes |
|---|---:|---:|---:|---:|---:|
| Fabric transition | 399,110 | 3,449 | 1 | 189,674 | 189,678 |
| Debug select_events | 116,575 | 817 | 2 | 43,568 | 43,572 |

Both reference replays matched the original files byte for byte. Debug includes append_match in the callable and export arrays and a 512-element array encoded as a 1,543-byte row. Fabric indexing took 109.39 s and finalization took 54.05 s with peak runner RSS of 1,029,512 and 1,167,032 KiB respectively. These [measurements](costs.txt) include concurrent workloads and runner setup using an application cache. They are correctness runs, not throughput estimates.

## Execution and rejection checks

Stage fresh directories without hidden caches. Use consumers.pins for ecosystem.json and trial.pins for app.json. The ecosystem runner exited zero in 12.42 s with 201,248 KiB peak RSS. [Its result](nine.out) verifies all eight non-continuation targets, including Fabric's transition to indeterminate and Debug's complete 512-entry result against independent CLI and prior VM measurements. [The comparison controller](trial.out) exited zero in 27.73 s with 189,896 KiB peak RSS. It exercised diagnostic_window and reproduced all 41 earlier comparisons. Only diagnostic_window counts as the ninth ecosystem selection. A copied hidden cache in the first ecosystem working directory was refused by the exact file count check. A fresh directory with only the specified 29 files qualified.

Each negative control below exited 1 with zero stdout. Recompute input hashes after intentional semantic edits. Retain the expected hashes for the two integrity checks.

| Mutation | Response |
|---|---|
| Change the Test header's simple name | X |
| Replace the Test function semantic identity with null | C |
| Change Debug's second function semantic suffix alone | X |
| Duplicate Debug's first function identity and semantic identity in the second row | X |
| Supply the Test header digest as the large-path module grant | P |
| Append one byte to the Test index before finalization | P |

The new paths handle the bounded postorder encoding, callable layout and sealing stages. The upstream producer-to-expanded-SSA conversion and typed fingerprint were supplied by the existing packager through the separately verified native projector. Projecting admitted inputs does not establish full host-free compilation. General compiler-size products, nonempty capability lists, escaped strings and generic callable forms are outside this qualification.
