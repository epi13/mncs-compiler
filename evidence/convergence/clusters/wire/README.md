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

## Live producer result normalization

[Nine actual outputs](producer.tsv) from the integrated source probe runs
used producer SHA-256
c4c797ec0d32fdd62114f13703a100c4503f4b2d47be540ab8f8a0aa4a603d7d.
Indices 0–7 use run1 order with Harness routing at index 4.
Run3 index 4 adds Control residency limits. Each application received the
measured digest of the producer output, a fresh read-only file root and
128M steps. These pins check transport integrity within this experiment.
They do not independently authenticate the producer. Timings include
the installed run-app path with caching enabled and overlapping runs.

All nine outputs matched compact JSON serialization of the ordinary
gen9.decode object-hook value byte for byte. The Control diagnostic
preserved ok=false, error_code=1 and the complete error detail. All eight
successful values went directly to the existing package_native_vm_artifact
consumer with the original source and 00_ label, source digest, executable
digest, producer and SSA entry names, multi-module enabled, no revision
override. All eight sorted products passed canonical VM admission.
Harness select_lane matched the independent gen9.py product byte for byte,
14,396 bytes, file digest
451e5ac99adb5a0d118d52c917fe1382421bbb88c94bfbf446ad3265adea26f9.
The largest input, Fabric transition, covers 107 blocks and 235
instructions. Its sealed product file digest is
704809485bc36465b48040bf9bf8ff28f0495c04ce9777b51a44d5a332a5f9d3.

The native result controls passed a split constructor, diagnostic and
ordinary array and rejected missing ok, truncation, trailing data, duplicate
field, wrong payload shape, incomplete constructor, boolean discriminant,
leading zero and integer overflow. The new path bypasses read_wire and
its private interning and reversed list storage on this cohort. These are
still required in default compiler-scale host builds, where deeply nested
normalized JSON cannot safely be reloaded by a generic host parser.
