# CP-0032: artifact decoder expansion envelope

## Observation

The Gen8 compiler batch completed, but canonical VM admission refused its
sealed artifact with `DAG expansion exceeds decoder limits`. The compiler
owned `vm-artifact-codec` expands the same graph for typed decoding and
bounds expansion before allocation. Gen7 expands to 8,492,265 nodes; Gen8
expands to 8,504,840, both at depth 15. The previous limit was 8,500,000.
The Gen8 graph has 1,031,624 interned nodes.

## Correction

Raise the finite expansion bound to 9,000,000. Backward references, sorted
unique keys, reachability, depth 128 and exponential expansion checks remain
enforced. A compact graph test accepts 8,519,679 nodes and rejects 9,437,183.
All eight codec tests passed.

## Recovery

The completed batch and original VM binary are retained with SHA-256
identities. The succession driver can reuse a matching checkpoint with an
explicit producer VM and batch digest, and records the execution and admission
VM identities separately. It fails closed if the checkpoint does not match.
The repaired admission binary must admit the sealed artifact before fixed point
verification can proceed.
