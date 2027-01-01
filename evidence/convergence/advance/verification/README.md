# Permanent production regressions

Revision 72 of the [verification inventory](../../../../.mncs/verification-obligations.json) adds three native applications. Use the listed argument vectors with the Compiler checkout as the working directory and the sibling Stdlib library. All three require exit zero and OK with LF. They use neither a Python decoder nor a shell test driver.

* [Raw images](../../../../tools/raw_source/controls.mncs) checks both profiles, wrong-profile refusals, minimum and maximum sizes and corruption in the seal or payload.
* [DAG interning](../../../../tools/dag_producer/controls.mncs) checks 257 distinct rows crossing two 128-row block boundaries and references to the original first and last ordinals. It rejects duplicate keys, trailing commas and DEL in strings. The original parser accepted 127 despite the printable ASCII contract. The production bound now rejects it. The positive case checks reuse of a repeated integer and container completion.
* [Typed metadata](../../../../tools/verification/typed/check.mncs) passes only incomplete header and module measurements into the real typed function. The Test fixture contains no supplied fingerprint. The application then compares SHA-256 of the entire regenerated header against an independent value. The fixture's schema is an immutable copy of the qualified dictionary. The test requires the same filesystem and digest binding as production.

The typed fixture is the first selection in [the input manifest](../typed/inputs.sha256). The expected output is the first entry in [the completed header manifest](../typed/headers.sha256). To reproduce the larger parser check, run [the DAG production command](../../../../tools/dag_producer/README.md) uncached on verify/module with the digest from [oracles.sha256](../dag/oracles.sha256) and compare b with verify.expected.

After the printable-ASCII correction, the uncached PATH-disabled run reported 16 functions and 5,791 unique nodes in 132.73 seconds. All 330,150 output bytes matched verify.expected.
