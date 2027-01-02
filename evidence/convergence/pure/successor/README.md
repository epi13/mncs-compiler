# Registered generation rollback

The [MNCS rollback controller](../../../../tools/rollback/README.md) drove the real application provider with the same single-module compute request and three signed-integer call pairs as the former Python command. Each run made five live build requests. One earlier repeat and the three measured paths used independent private caches. No recorded comparison was supplied as input.

| Selection | Wall seconds | Peak KiB | Cold matches | Re-entry VM calls |
|---|---:|---:|---:|---:|
| [Gen 8 through Gen 7](gen8-gen7.json) | 28.22 | 252,636 | 3 + 3 | 0 |
| [Gen 7 through Gen 6](gen7-gen6.json) | 29.03 | 247,388 | 3 + 3 | 0 |
| [Latest through Gen 6](latest-gen6.json) | 28.20 | 248,004 | 3 + 3 | 0 |

Latest resolved to Gen 8 in this checkout. Each comparison checked the resolved generation and artifact against the cache inputs, fresh provider invocation accounting, then cache reuse. All runs preserved the authoritative Stage-0 ID sha256:ef21fed2d92a8047fed3763b8da7631d07bfd99ec4311c814e2e8c8f3bda4971. The [measurements](outputs.sha256) bind receipts, fixtures and local tools. Timings include application admission and children. The Gen 7 comparison preceded the addition of latest support. The final explicit Gen 8 run repeated the original pair after the negative control suite was extended.

The no-grant controls passed on valid and truncated JSON, duplicate selected keys, nested identity selection, wrong generation, cache state confusion and an altered value in each of the 19 projected scalar fields. An unknown requested generation failed at exit 4. A previously populated work directory and reversed fixture grants each failed at exit 2. All three returned empty stdout. The reversed grants left the empty work directory untouched.

The [Gen 8](candidate8.json) and [Gen 9](candidate9.json) historical qualification slices still inject pre-registration candidates into the Python resolver. Their provider CLI cannot select such an artifact by generation. Both passed all six checks. The earlier Gen 8 path failed because it passed the generic development_candidate result label into a resolver expecting the original selector. Passing through the original selectors restored Gen 8. Gen 9 preserved the prior result apart from observation time.

The standalone Python CLI and argument parser were removed. Its candidate-only implementation remains importable by the two historical callers. Net change is 32 fewer Python lines and no change in host file count. Registered rollback still uses Python for provider services and Rust for application hosting. No selector, matrix, receipt from an earlier run or installed provider was changed. The historical 13-source fixed-point reconstruction remains available separately.
