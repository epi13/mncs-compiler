# Postorder transport and sealing

The [native encoder](../../../../tools/native_seal/README.md) ran with an absolute Gen 10 runner, no application cache, `PATH=/nonexistent`, the three-file input, 128 ASCII digest bytes and no process capability. Its only filesystem authority contained `header`, `module` and the fixed `templates`. The projection step used the existing MNCS graph reader to prepare differential fixtures from independently admitted upstream products. Neither old DAG rows nor a precomputed artifact ID reached the encoder.

## Byte comparison

All nine replays matched the complete sorted JSON reference bytes using `cmp`. The canonical VM independently admitted all nine outputs. These are eight successor products plus the parent Harness control. They cover seven of the original nine ecosystem selections, with a second Control callable. Debug exports two functions. Fabric exceeds the row bound.

| Selected callable | Expanded bytes | Distinct DAG rows | File bytes | Elapsed seconds | Peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Test equals_bool | 8461 | 166 | 7900 | 19.94 | 671500 |
| Control diagnostic_window | 14450 | 222 | 10741 | 15.74 | 671368 |
| Control valid_help | 88473 | 921 | 47259 | 22.04 | 672728 |
| Atlas linked | 61182 | 762 | 34765 | 23.77 | 671620 |
| Doctor diagnose_projection | 75390 | 650 | 36305 | 23.66 | 671408 |
| Control limits | 16415 | 248 | 11833 | 20.45 | 670864 |
| Harness select_lane | 21474 | 296 | 14396 | 18.86 | 671336 |
| Environment select_project | 62614 | 602 | 32016 | 22.22 | 671240 |
| Parent Harness select_lane | 21474 | 296 | 14396 | 18.47 | 670720 |

Measurements use GNU time per cold encoder invocation including runner preparation. They exclude projection and VM admission. The SHA-256 file ledger lists outputs in the same order as the table. Replay retains the legacy tool name solely for differential comparison.

## Newly attributed products

The checked-in `lane/header` and `lane/module` are sufficient with the fixed templates to build a new product. Its file SHA-256 is `fea0b2f7155a8efb078cdb3c9bba0915e0325df00ffa7b0f28d5f847fd09273a`. The VM admitted artifact `sha256:2247934233ea1edd4b939a42e498867596c39116f9b168412a92453411a5eb8e` and returned lane 2 in 14 steps for `false, true, 2`. See [the arguments](lane-args.json) and [execution record](lane-run.json). This invocation used 21.84 s and 672160 KiB peak RSS. It identifies the native sealer in both the lowering references and target notes.

## Rejection controls

All controls exited 1 with empty stdout. Input digests were recalculated for mutations except in the stale-grant test. The malformed JSON and limit controls started from the Test header.

| Mutation | Diagnostic |
| --- | --- |
| Replace module with the Harness module under the Test header | C |
| Descending object keys in `{"x":1,"a":1}` | G |
| Duplicate keys in `{"x":1,"x":1}` | G |
| Drop the final module closing brace | J |
| Change backend_name to backend_namE in templates | T |
| 131073-byte module | L |
| Supply the Harness grants for Test inputs | P |

The freshness and shape checks do not reconstruct typed lowering, producer provenance or the typed selected-SSA fingerprint. They rely on the authenticated input pair. No compiler-scale build or live host retirement is credited to this bounded path.

## Independent comparison and Control execution

For each accepted successor package a, c, e, f, h, j and k in the [comparison instructions](../../../../tools/view_cases/README.md), project its two named inputs and invoke the native sealer with `native`. Those seven outputs, not the original packages, were independently admitted by the canonical VM. Their full file hashes appear in [native.sha256](native.sha256). The resulting identities and producer digest appear in [review.pins](review.pins).

The unchanged MNCS comparison controller from 9350f9b ran on a fresh directory with those seven products, the original sources, words and negative replies b, d and g. It returned zero in 11.87 s with peak RSS 190652 KiB. [review.out](review.out) records 30 successful comparison checks, four diagnostic windows and seven valid_help checks against the independent CLI and explicit expectations. These 41 calls reuse the comparison suite under different transport seals. They are not additional distinct regression cases.

## Ecosystem execution with six native seals

The [ecosystem controller](../../../../tools/view_cases/README.md) ran unchanged from 9350f9b against eight independent VM admissions. Test, Atlas, Doctor, Control limits, Harness and Environment used new `native` products from the projector and sealer above. Fabric and Debug retained the upstream packages, as identified by unchanged pins 6 and 7. The controller checked all eight calls against the frozen independent CLI outputs and prior VM return digests. The run exited zero in 11.06 s at 201400 KiB peak RSS. See [consumers.pins](consumers.pins) and [consumers.out](consumers.out). Together with diagnostic_window in the preceding suite, seven of the nine ecosystem selections now have behavioral evidence under newly attributed transport seals. The separate Harness invocation above uses the same seal.
