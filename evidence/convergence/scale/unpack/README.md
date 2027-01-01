# Native registration result transport

The [unpack application](../../../../tools/construction/unpack/README.md) reproduced both independent byte streams directly from the original compact JSON output of the registration entries. The table and definition paths used a fresh working directory, the uncached Gen 10 runner e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9, the filesystem and one SHA-256 grant. Neither invocation had a process grant. The [measurements](outputs.sha256) name a as the captured stdout in each directory.

| Entry | Input bytes | Output bytes | Rows | Wall seconds | Peak KiB |
|---|---:|---:|---:|---:|---:|
| table | 53,600 | 15,855 | 917 | 1.11 | 57,448 |
| definitions | 593,099 | 164,626 | 6,677 in 893 groups | 3.65 | 62,064 |

Both files matched by cmp, including the final LF in p1. The p1 digest also matches the independent [lowering handoff](../../wave/c11/inputs.sha256). The controller uses a four-read window and appends one decoded row at a time. It checks the exact status, array and object delimiters, row syntax, node bound, grouping, byte counts and end position. Identity is enforced by the trusted runner's input measurement. Downstream checks still own the interpretation of the resulting C data.

The no-grant native controls returned OK. Nine additional process tests each emitted zero stdout. An existing p1 containing keep was preserved with exit 2. A first byte value of 256 under the actual modified input digest returned 3. To exercise checks behind admission, the remaining seven negative tests deliberately supplied the original independent measurement with changed bytes in the filesystem slot. A truncated table returned 3. Decimal 256, leading zeros, a missing final LF, an oversized node ID, a non-success status and an inconsistent name length each returned 5 and left no output. In the missing-LF case cleanup removed the file after decoding all preceding rows.
