# CP-0035 C11 storage for loop-carried sequences

Mitigated in artifact hashing. General loop storage remains open. The [artifact digest](../src/compiler/artifact_digest.mncs)
processes 4096 full blocks per page through the standard library. In the
generated C11 for the original digest seed, each iteration of the
64-word schedule allocates a fresh 256-byte array from the arena, copies
the preceding array and replaces one word. This single instruction asks
for 64 MiB over a full page. The arena lives until process exit.

For a local reproduction, materialize the transport seeds with
`PYTHONPATH=tools python3 -m unittest test_gen9_transport`. Build a binary
request from little-endian u64 values for offset 0, word count 8, eight
zero words and block count 4096. Append 4096 repetitions of a u64 length
64 followed by 64 zero bytes, then a u64 tail length 0 and a zero byte for
the nonfinal flag. Run `.build/gen9/artifact_digest.elf` on that file.
A local run measured 71144 KiB peak RSS and 0.46 seconds. These observations
are machine dependent.

A backend optimization must preserve value semantics when an older array
or a view escapes. Test retained views, aliases across branches and calls,
and multiple loop iterations alongside the digest boundary tests. Recheck
the qualified seed and the complete compiler artifact after any change.

The current digest processes full blocks with a rolling 16-word MNCS
record. It uses the standard library for word decoding, round primitives,
constants, initialization and finalization. The standard compression
function remains the reference for the native equivalence test. Direct
unsigned wrapping expressions from the scalar catalogue remove per-round
operator string dispatch. No in-place mutation of shared arrays is needed.

The same full page used 13380 KiB peak RSS and 0.039 seconds on a local
run. See the [compiler replay](../evidence/gen10-native/wrapping-replay.json)
for the current executable inputs and the full packaging measurement.
