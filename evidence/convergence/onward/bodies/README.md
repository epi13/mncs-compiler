# Dictionary-independent C11 body checks

The [body lowerer](../../../../tools/construction/bodies/README.md) resolved keys, operation names, branch kinds, comparisons and function ordinals directly from each indexed graph. A single compiled helper with admitted artifact ID sha256:3acd57fc34b30180e520fea2ca7631256126c24c605affb19a90e530dd21c9fe ran all 3,213 functions across four graphs. No graph-specific source edits or precomputed key map were used.

| Input | Functions | Body bytes | Compared to |
|---|---:|---:|---|
| Gen 10 compiler | 3,169 | 31,517,517 | Fourteen prior checked outputs and full p5 |
| verify | 16 | 180,701 | Independent C11Emitter rendering |
| collision | 15 | 134,931 | Independent C11Emitter rendering |
| intern | 13 | 118,286 | Independent C11Emitter rendering |

The [measurements](outputs.sha256) include the helper, four binary replies after extraction, individual compiler ranges and refusal receipts. The compiler run used the [same authenticated arguments and ranges](../../scale/bodies/README.md). Each raw response passed error zero and its requested end before byte extraction. All fourteen parts and the concatenated group matched by cmp. Concurrent wall time per part ranged from 1.96 to 21.13 seconds with a maximum RSS of 756,696 KiB. Each executable invocation owns a fresh arena.

Use the [component source labels and entries](../../advance/dag/README.md) to obtain the other three expanded inputs. The compiler graph has a different root and field order. For each component use its newly computed DAG, index and native registration table. Supply the authenticated forms and request the full function range starting at zero. The verify case used the native binary frame and suffix, which matched the independent binary argument codec exactly. The other two used the existing bootstrap wire adapter for the same page format. For comparison, use the unchanged C11Emitter with bootstrap compatibility on the same expanded module. Get the body list from _module_functions and join with two LFs between functions and no final LF. The first verify run differed for zero-length sequences. It allocated storage for zero elements, shifting the line-based temporary names that followed. Emitting NULL fixed both differences. The corrected verify run took 0.15 seconds, 23,880 KiB.

## Refusals and scope

With the verified 357,256-byte component argument as the base, each separate mutation produced zero batches and next_id zero.

| Mutation (zero-based offsets) | Error |
|---|---:|
| Replace functions at 40 with functionx | 3 |
| Change the last byte of Constant at 512 to X | 10000025 |
| Zero the first type-name length at 354074 | 4 |
| Increase the exclusive range end from 16 to 17 at 357248 | 3 |

The uncached no-grant application also returned OK on a six-node fixture with the root key at ordinal zero, same-length name mismatch, shorter prefix, callee lookup and a truncated type row. The independent donor backend, bootstrap projection, GCC and the JSON return adapter were used for these measurements. Other width and instruction profiles remain unqualified.
