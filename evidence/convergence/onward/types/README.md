# C11 registration across four compact dictionaries

The [two compiled entries](../../../../tools/construction/registration/README.md) now derive the root, field keys, declaration identities, dependencies, integer widths and signs from each graph. They share no precomputed type directory. The checkout's ordinal zero means finite_types. In each of the three [component graphs](../../advance/dag/README.md), it means functions and there is no finite declaration table.

| Input | Root | Functions | Table rows | Table bytes | Definitions | p1 bytes |
|---|---:|---:|---:|---:|---:|---:|
| Checkout | 1,052,083 | 3,169 | 917 | 15,855 | 893 | 164,626 |
| dag_check (component) | 5,790 | 16 | 26 | 377 | 13 | 1,358 |
| artifact_dag (intern) | 3,933 | 13 | 24 | 347 | 13 | 1,358 |
| dag_collision (collision) | 4,345 | 15 | 25 | 362 | 13 | 1,358 |

Use the [ordered source labels and bootstrap](../../../../tools/construction/registration/README.md#build). Both helpers used the verified successor, retained SSA, independent VM admission, the existing bootstrap C11Emitter and GCC -std=c11 -O2 -lm. The measured executable basenames were type-def2 and type-table2. Give each the same pair of binary paged sequences b and i with the trailing index sentinel. The [full input](../../scale/types/outputs.sha256) was the previously verified 83,940,437-byte frame with SHA-256 dfe60e96d9f1d2a112018b4e58bebf8c383c2c4c81f2b3602952ee78e774f7c6. The [run hashes](outputs.sha256) include the component frames, emitted artifacts, helper executables, JSON replies and compact results.

Both full JSON replies matched their original bytes, including the final LF. The existing [measured unpack applications](../../scale/unpack/README.md) accepted them unchanged. Their p1 and t outputs matched by cmp. Definitions took 4.55 seconds and 521,812 KiB peak. The table took 4.99 seconds and 362,792 KiB. Repeating the two invocations took 4.67 and 4.66 seconds respectively, producing identical replies. The three component pairs took 0.01 to 0.02 seconds per invocation.

Each component p1 matched by cmp against the independent backend run from the corresponding original expanded SSA. Instantiate C11Emitter with bootstrap_compat enabled, call _module_functions, then join _render_functions of type_defs with an empty separator within each group and byte 30 between groups. The component transport used jq to export each successful definition line by implode without further separators. The compact table concatenates the emitted byte rows verbatim, preserving values above 127. These external transport and bootstrap steps remain dependencies of this comparison.

## Refusals

Mutate one copy at a time of the component binary argument. At zero-based offset 330812 replace the final root digit by 1, at 330578 replace the version digit by 4, at 9158 replace the width by 65, or at 40 replace the four bytes by funk. Each of the eight calls returned an empty list. The outer ABI still reports ok. A caller must reject an empty result. These negative controls test checks behind admission. The verified input grants must reject the changed bytes in a real run.

The no-grant registration controls passed on the uncached runner. They exercise node zero, missing versus partial field spelling, mismatched root, invalid and rounded integer widths, unsupported scalar codes and the earlier interning and recursion checks. This evidence concerns the bounded type and definition traversal. Whole-program validation and side effects remain outside these helpers.
