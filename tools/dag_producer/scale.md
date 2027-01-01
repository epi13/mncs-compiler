# Compiled full-module DAG producer

[full_dag.mncs](full_dag.mncs) accepts a compact, sorted, expanded SSA 0.5 module in pages. It requires no filesystem, host calls, prior DAG, symbol dictionary or expected ordinals. It groups the resulting compact JSON bytes into the return value. It runs under the existing checkout C11 ABI. For small inputs the [interpreter application](README.md) exposes the same JSON transform with explicit filesystem and digest grants.

## Trust and framing

Freeze one trusted upstream projection. Require its digest before calling the executable. Split it into consecutive 4,096-byte pages in groups of 4,096 pages. All pages and groups except the last must be full. The standard binary request is the little-endian unsigned 64-bit group count, followed by each group in order. A group has its page count encoded the same way, followed by each page's encoded length and original bytes. No padding or trailing data is allowed. The existing bootstrap argument codec supplies this framing. Use the ordinary C11 binary calling convention with a fresh private directory.

The bootstrap reader allocates from declared lengths before the MNCS entry runs. Only pass trusted, size-checked binary arguments created by a trusted caller. Never expose the executable directly to arbitrary network or disk inputs. Bound resources independently when admitting a larger workload. A failed read, out-of-memory termination or partial output is a failed attempt.

The return value is an ordered list of batches, each with groups, parts and chunks. A chunk is the next contiguous span of output bytes. Require both the executable's zero exit and a nonempty successful result. **An empty list means refusal**, even with an outer ok status. A normal calculation returning that value did not trap. Concatenate chunks without separators. A direct export using the existing CLI JSON reader is

    "$PRODUCER" request result.json &&
    jq -ejr 'select(.status=="ok") | .value[].groups[].parts[].chunks[] | implode' result.json >b

Require the export's zero status before consuming b. The restricted input and output alphabet is ASCII. This projection would be inappropriate for arbitrary binary octets. The command only unpacks the typed return. All punctuation, byte spelling, references, node order and root assignment come from MNCS. Require the existing [package authority and VM checks](../compiler_package/README.md) before publication. Discard the private directory on interruption or any refusal. The binary and JSON adapters are still host dependencies.

## Semantics and limits

The stack holds open containers. On close, the new row is the container tag and ordered child ordinals. Scalar keys use the tag and complete original token spelling. A persistent four-level radix table selects a collision chain. Equality compares every edge or scalar byte, including keys. Insertion reserves the next postorder ordinal only after reaching a vacant slot. A separate reverse list preserves first-encounter order. The output pass prepends references and rows to restore both original orders. Seven-digit ordinals and long strings crossing a page boundary use the same codec as short ones.

* Input has at most 128 groups and fewer than 1,073,741,824 parser steps. JSON must be compact, with sorted unique keys, unescaped printable ASCII strings of at most 4,096 bytes including quotes, canonical signed or unsigned decimal integers up to 64 bits in magnitude, booleans and null. Floating-point JSON numbers are outside this profile.
* Depth is at most 64. A container has at most 4,096 edges including object keys. There are at most 2,000,000 unique nodes, 65,536 buckets and 1,024 probes per lookup. Exceeding a limit fails closed. The output admits 128 batches of 128 groups of 32 parts of 16 chunks each. Chunk length is at most 4,096.
* The top-level object must contain a nonempty functions array, a nonempty identity string and the schema version 0.5 string. The producer checks syntax and these shape requirements. SSA semantics and the selected fingerprint remain the responsibility of the upstream authority and the VM.
* Inputs, framing, compiler, code generator, target, generated executable and export convention form the replay boundary. Any change invalidates reuse. Runs are independent and deterministic. No incremental sharing across module boundaries is assumed.

## Regression checks

From the Compiler checkout run

    "$CLI" run-app tools/dag_producer/scale_controls.json --library "$STD" --no-cache --step-budget 128000000

The [native tests](scale_controls.mncs) exercise 4,096 references across two page boundaries, refusal at 4,097, forced hash collisions, reuse after collision, seven-digit encoding and a short non-final page. See the [compiler measurements and reproduction details](../../evidence/convergence/scale/graph/README.md).
