# Full compiler DAG generation

The MNCS producer regenerated the entire 79,568,401-byte DAG section from 182,443,394 bytes of new expanded compiler SSA. All 1,052,084 nodes matched the historical section byte for byte. The root is ordinal 1,052,083 and the functions array at 1,049,643 contains 3,169 references.

The [compiled producer](../../../../tools/dag_producer/scale.md) takes only the expanded module as binary-framed pages. It has no read grant for the oracle, prior artifact, earlier DAG, expected row count or expected hash. The retained reference was used for comparison after generation. No pin or production compiler selector changed.

## Reproduce the source inputs

Use the [directional successor](../../successor/README.md) and the isolated source overlay from its [bootstrap instructions](../../../../bootstrap/successor/README.md). The entry is mncs:0.2:function:mncs.test.vm_emit_4096_compiler_caller.v1::call_compile_and_emit_project_callable_4096_1024. The producer identity is sha256:29c7e025a3d1c86a627bff289762a2400931ba3b8c3c787df235687697a6519a. The canonical VM binary hash is 94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233. Use the qualified Gen 9 transport cache or materialize its verified helper seeds.

In the existing rebuild_decimal.self_inputs interface use the paged-index seed, VM, bootstrap/stdlib and checkout enabled. Pass the returned fifteen ordered source pairs to gen9._compile_snapshot with the entry above as both target and producer entry, the successor ELF bytes as compiler, the VM, a fresh path, no revision or test declaration, retain_ssa enabled and timeouts of 300 and 180 seconds. This independently admits the reference file and compares the retained typed module with the selected fingerprint. Require the file to match the recorded third stage. Serialize the returned second value directly with native_vm_artifact.artifact_bytes and sort_keys enabled. Flush and close the result before measuring. No expansion of a reference DAG is involved.

The framing adapter used the existing mncs_c11_backend._argument_blocks on consecutive gen9.sequence pages of 4,096 bytes. This is the [documented wire layout](../../../../tools/dag_producer/scale.md#trust-and-framing). Use a new directory for each run. Reject stale or partial inputs.

## Build the executable

Use the same admitted successor snapshot interface with only [full_dag.mncs](../../../../tools/dag_producer/full_dag.mncs) labeled 00_full_dag.mncs and target mncs:0.2:function:mncs.compiler.full_dag.v1::produce. Keep the compiler producer entry unchanged. Require VM admission of the 35-callable helper with ID sha256:650ebef7cd6794a61bb70157879bd03936458bc43862327c3199700a304c1277. Pass its retained typed module to C11Emitter with bootstrap_compat enabled. Use emit_runtime_binary for that target with strict_input enabled. Compile the resulting graph-full.c using GCC 16.2.1.

    gcc -std=c11 -O2 -Wall -Wextra -Wno-unused-function -Werror graph-full.c -o graph-full -lm
    ./graph-full graph-complete.bin graph-result.json &&
    jq -ejr 'select(.status=="ok") | .value[].groups[].parts[].chunks[] | implode' graph-result.json >graph.b

The C11 emitter, framing and JSON return extraction are existing host adapters. jq 1.8.1 only concatenated already encoded ASCII chunks. The MNCS entry performed parsing, exact key comparison, interning, ordinal assignment and complete section serialization. The existing typed conversion and reference packager are still needed to generate independent test inputs. This isolates the interner boundary. It does not retire the earlier typed conversion or host caller.

## Differential controls

The three [compiler components](../../advance/dag/README.md) matched the retained independent sections byte for byte. Executable costs below include binary input and the C11 return writer. They exclude bootstrap compilation, input framing and jq export. Maximum resident set sizes are per process.

| Case | Expanded bytes | Unique nodes | DAG bytes | Wall seconds | Peak KiB |
|---|---:|---:|---:|---:|---:|
| intern | 551,078 | 3,934 | 215,099 | 0.22 | 16,052 |
| collision | 628,857 | 4,346 | 240,850 | 0.25 | 17,600 |
| verify | 854,082 | 5,791 | 330,150 | 0.33 | 22,852 |

The [ten-node fixture](../../advance/dag/controls/valid.json) matched its expected file. Duplicate keys and trailing comma inputs both returned empty lists. A trailing byte after the framed argument trapped with exit 42. The native [scale controls](../../../../tools/dag_producer/scale_controls.mncs) also ran through the installed e2223083 runner without a cache in 3.43 seconds and 118,676 KiB, returning OK. An initial implicit view adaptation at a finite payload boundary was rejected by that front end. The explicit piece argument now satisfies both producers.

## Compiler replay

The first oracle run streamed the expanded input into a buffered sink without an explicit close. The incomplete 182,363,345-byte prefix stopped at depth seven. The frozen producer refused that file with an empty list in 66.00 seconds and 1,972,072 KiB. A complete rerun with artifact_bytes and a closed file reproduced the third compiler artifact again in 238.96 seconds and 6,573,232 KiB including upstream compilation and serialization. The two reference files matched each other and the independently retained third-stage artifact. The entire rejected prefix matched the start of the new 182,443,394-byte projection. The complete binary input was 182,799,826 bytes.

Two independent applet compilations reproduced the admitted helper and generated C byte for byte. Changing the C basename to graph-again.c changed GCC's binary, including its embedded source name. Compiling the second copy under the documented graph-full.c name in a different directory reproduced the first executable exactly. Retain this basename when checking the [reproduction hashes](outputs.sha256).

The full executable invocation took 71.39 seconds with 3,923,268 KiB peak RSS. The typed JSON return occupied 263,427,919 bytes. Export took another 16.68 seconds and 6,721,988 KiB peak RSS. The exported section matched the [prior packaging input](../../wave/package/README.md) by cmp and SHA-256. The direct query of the exported JSON confirmed the root, total node count and function count. The largest quoted token in the reference has 1,993 payload bytes, exceeding the earlier producer's 1,018-byte token limit.

The remaining resource bottleneck at this interface is the JSON return adapter. A raw paged return ABI for general MNCS writers would remove that expansion. The test does not authorize using this adapter on untrusted binary framing. The hash manifest labels graph-module as the rejected prefix, graph-complete as the complete expanded source, graph-repeat.json as the admitted full compiler reference, graph-full.json as the applet artifact and graph.b as the actual output section.
