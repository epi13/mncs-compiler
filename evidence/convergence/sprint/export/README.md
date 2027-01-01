# Raw compiler replies to expanded SSA

The [native exporter](../../../../tools/construction/export/README.md) reproduced all nine sorted module files by direct byte comparison, including 10 functions, 188 blocks and 496 instructions in total. It received only the raw reply, labeled source and their approved file measurements. The 775,671 output bytes were generated without Python packaging, JSON extraction, a reference artifact, earlier graph, header, dictionary or precomputed HIR digest as input. All nine compiler requests replayed through the [reconstructed checkout](../../onward/portable/README.md) with PATH=/nonexistent. Each fresh reply matched its measured raw input byte for byte.

## Reproduction

Use the [selected batch](../../../../tools/selected/README.md#batch-mode) and [ordered targets](../../../../tools/construction/entry/targets). For each index i use the corresponding binary request yi and compare the resulting compiler reply to zi. Stage that reply at i/raw, with the source under the matching 00_ label. Use the [measurements](outputs.sha256) to authorize the independent input pair. Execute app.json uncached with the Gen 10 runner and capture stdout as i.out. Require success and compare against the independently retained sorted module from the [typed qualification](../../advance/README.md). The module is the upstream selected-SSA input, before fingerprint reordering or graph construction. These trials measured the app alone with overlapping runs, including startup. Memory is peak resident size per invocation.

| i | Selection | Module bytes | Seconds | KiB |
|---|---|---:|---:|---:|
| 0 | assertions | 8,461 | 63.13 | 947,188 |
| 1 | continuation | 14,450 | 61.98 | 879,816 |
| 2 | edge | 61,182 | 26.87 | 880,036 |
| 3 | projection_health | 75,390 | 69.61 | 879,796 |
| 4 | residency | 16,415 | 65.99 | 949,548 |
| 5 | routing | 21,474 | 63.07 | 947,124 |
| 6 | service | 399,110 | 79.37 | 880,744 |
| 7 | trace_selection | 116,575 | 68.99 | 947,616 |
| 8 | workspace | 62,614 | 63.28 | 880,336 |

A prior version omitted the bounded iteration cycle policy in selections 2 and 7. Adding the policy when an iteration is emitted closed both 40-byte differences. Three negative controls returned status 1 and empty stdout. They used index 1 measurements for index 0, changed the inner success flag to false with fresh measurements, and paired the index 0 reply with the index 1 source and the correct measurements for the mismatched pair.

This is a bounded opt-in exporter for verified compiler output. The 512 KiB input cap excludes compiler-scale self compilation. The independent metadata builder, language application runner and VM admission gate remain in place. This comparison does not authorize arbitrary producer output, replace the operational packager or establish a new compiler fixed point.
