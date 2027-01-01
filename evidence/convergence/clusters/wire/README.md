# Paged artifact transport and bootstrap consumption

Compiler base 61bf8cf7f1413211497541c597c529bac160179b, Stdlib
ad3b70085ac387d6e3eb2ab045fd172603ef7706. Installed mncs-gen10 SHA-256
e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9,
canonical mncs-vm SHA-256
94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233.
See [invocation and limits](../../../../tools/native_transport/README.md)
and [measurements](expansion.tsv). Timings are wall seconds and per-command
peak RSS from GNU time, with a 128M application step budget.

For each listed helper the immutable input, ordered closure, target,
artifact ID, generated C digest and executable digest are the corresponding
fields in [the original receipts](../../../gen9-native-20261225). The
uncompressed input file digest was checked against the receipt in MNCS.
All four VM admissions returned admitted with the original IDs. All four
expanded outputs matched the existing C11 decode_dag_ssa_module oracle
serialized as compact JSON byte for byte. This covers 20 functions, 181
blocks and 504 instructions. The largest A row spans 12,295 bytes.

For the independent reconstruction, a separate checkout held tools, src,
bootstrap JSON catalogues, frozen Stdlib, original receipts and a warm
cache of the 21 c11_* executable helpers plus artifact_order. All C seed
archives, the artifact tree and the artifact_decode executable were absent.
The existing bootstrap_gen9.render_seed consumer received each native SSA
module through its module parameter, projections false, original entry
and helper name, and no raw artifact. The existing renderer checked every
generated C digest, compiled with GCC 16.2.1 and checked every ELF digest.
All four matched, including the decoder's own C and ELF. A decoder render
repeat took 2.88 s and 140464 KiB. Executing that rebuilt decoder with
little-endian u64 words [0,1,0,1,0,1,2,0,6,2,0,0] returned status 0,
count 1 and summary 257. Its stdout SHA-256 was
709c11ebd2a9aff5df96ca07eb23611f0cdab96832aeb93b52c8706148c1298d.

The native controls passed a split escaped string with repeated edges and
rejected forward reference, unreachable node, incorrect root, escaped
key alias, lone surrogate, fractional integer, leading-zero index and
trailing JSON. A valid 4,479-byte f64 artifact with an unrelated trusted
digest exited 1 with diagnostic P and zero stdout. A second decoder run
with cache enabled reproduced identical bytes in 39.38 s, 677140 KiB.
The subsequent warm repeat matched in 27.44 s, 168236 KiB.

The alternative reconstruction bypasses Python DAG traversal and the
decoder projection for these invocations. No default host files retired.
The upstream compiler result still needs gen9.read_wire for constructor
lists and native_vm_artifact for schema, specialization, instruction
planning, provenance, DAG construction and sealing. Default bootstrap
materialization, Python C11 orchestration and GCC remain. No full compiler
rebuild or compiler-scale claim follows from helper regeneration.
