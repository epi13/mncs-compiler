# Native selected-SSA fingerprint qualification

This stage starts before artifact serialization, with the sorted expanded SSA, its upstream metadata and a literal null in place of the typed digest. [The invocation contract](../../../../tools/typed_fingerprint/README.md) describes the fixed 25-shape dictionary, strict input checks, native traversal, SHA-256 and the two-process path. The applications received no executable capability. PATH was /nonexistent and each invocation used the same 128,000,000-step ceiling as [the sealing qualification](../../wave/seal/README.md).

## Independent reference and inputs

Use the nine retained corrected compiler vm_emit results and source closures from the earlier proof in target order. The original package_native_vm_artifact API with retain_ssa=True returns the typed object before DAG transport. For the oracle only, use the incumbent artifact_bytes function on this object in insertion order with its native Gen 9 helpers. Its [preimage hashes](oracle.sha256) matched all nine independently archived fingerprints. These hashes are withheld from the direct app. The sorted module is byte-identical to the earlier expanded projection. The [input measurements](inputs.sha256) cover the incomplete headers and modules. The [completed header measurements](headers.sha256) compare with the originals in [the prior ledger](../../wave/seal/inputs.sha256).

| Index | Fixture | Preimage bytes |
|---|---|---:|
| 0 | Test assertions | 8,461 |
| 1 | Control window | 14,450 |
| 2 | Atlas | 61,182 |
| 3 | Doctor | 75,390 |
| 4 | Residency | 16,415 |
| 5 | Harness (successor) | 21,474 |
| 6 | Fabric | 399,110 |
| 7 | Debug | 116,575 |
| 8 | Workspace | 62,614 |

## Downstream execution

The Harness ordered preimage compared byte for byte with the oracle. Both direct and split processes reproduced its complete header. Sealing the generated header alongside the unchanged module and templates reproduced file fea0b2f7155a8efb078cdb3c9bba0915e0325df00ffa7b0f28d5f847fd09273a. The independent VM admitted it with artifact ID 2247934233ea1edd4b939a42e498867596c39116f9b168412a92453411a5eb8e. Calling select_lane on [the original arguments](../../successor/seal/lane-args.json) [returned 2](harness.json).

## Controls and limits

With the Test inputs, recompute integrity pins after replacing the null with the legacy fingerprint or changing the first assumptions key to assumptionz. The former returned H and the latter O. Changing bits to sits in the dictionary returned T. Supplying the incomplete header digest for the module returned P. Each exited 1 with zero stdout. A fourth regular file named templates containing unrelated bytes left the header unchanged.

The producer-to-expanded-SSA conversion and source metadata remain upstream dependencies. These tests cover selected shapes with one or two exported functions. They do not establish general-purpose fingerprinting or compiler-scale qualification.

## Large selection

All nine completed headers matched the independent reference files byte for byte. Eight used direct header mode. Fabric's combined invocation exhausted the step budget with no output. The separate order pass succeeded and its entire 399,110-byte output matched oracle 6. The four-file split hash pass independently computed f8016415c70572e30fc57d567ddb35d0d2591a939212e8a82a2301e8184ebfce over that private output. It reproduced the reference header. Under concurrent load the two successful standalone invocations took 456.66 and 28.35 seconds with peak RSS 227,516 and 1,107,484 KiB respectively. These figures include application cache effects. The order measurement exceeds a 300-second child timeout, so standalone success alone does not qualify a supervised pipeline.
