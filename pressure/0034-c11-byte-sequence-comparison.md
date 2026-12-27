# CP-0034 C11 byte sequence comparison

Resolved in the C11 backend. This blocked every build of the native
[project encoder](../src/compiler/project_wire.mncs) that checks duplicate
source labels. VM admission succeeded, then C11 emission returned
`REFUSED_UNSUPPORTED_OP` for `ByteSequenceCompare`. The old Python set
check left project validation outside MNCS.

The minimal operation is equality between two live byte views in
[duplicate](../src/compiler/project_wire.mncs). The same instruction carries
all six predicates from the [comparison suite](../tests/gen10_byte_comparison.mncs).
The C11 emitter now compares the common live prefix as unsigned bytes and
breaks ties by length. It skips the memory read when either view is empty.
No normalization or terminator semantics apply.

Run `PYTHONPATH=tools python3 -m unittest test_c11_backend test_gen9_transport`
with GCC, the Gen 10 compiler and canonical VM. The C11 execution tests
cover empty spans, high bytes, embedded zeros, unequal prefixes and equal
values. The transport tests check duplicate rejection, exact wire hashes
and reconstruction of the project encoder seed.
