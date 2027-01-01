# Native DAG section producer

For a full compiler module use the [compiled interner](scale.md). This interpreter-facing application remains available for bounded single-directory production and independent differential checks.

Use this stage before [compiler packaging](../compiler_package/README.md). The only input file is `module`, the **expanded** SSA 0.5 object from the compiler's typed projection. The process has no capability for another executable or prior transport. It assigns ordinals to the first occurrence of each node in postorder. Buckets narrow the lookup. Only complete row equality, including the node kind and every ordered child index, establishes equivalence. Rows are held in 128-node blocks and written in ordinal order.

## Invocation

Use a fresh exclusive directory with only a regular file named `module`. Supply its authorized SHA-256 as exactly 64 lowercase hex bytes without a newline. In the compiler checkout, with the absolute runner path in CLI and Stdlib library in STD, run

```
env PATH=/nonexistent "$CLI" run-app tools/dag_producer/produce.json \
    --library src --library "$STD" --no-cache --step-budget 128000000 \
    --grant-fs fs_root="$PRIVATE" --grant-sha256 inputs="$PRIVATE/module" <"$DIGEST"
```

The caller must grant the same immutable file through both capabilities. Digest equality checks integrity against the supplied authority. It cannot establish origin. Success writes `b` in that directory and returns the decimal function and unique-node counts separated by a space. Consume b only on zero exit. A failed or interrupted run can leave a partial b. Restart in a fresh directory. Carry b into the packaging input set and use mode `produced` only when its provenance is independently known.

## Boundaries

The expanded module must have compact JSON syntax, strictly increasing object keys, unescaped printable ASCII strings, integer literals with magnitude at most 18446744073709551615, booleans and null. Quoted tokens fit in 1,018 bytes. The parser checks the top-level schema, nonempty identity and nonempty functions array. The typed producer and VM remain responsible for semantic validation, including each function and the selected fingerprint.

The parser resumes at token boundaries in windows of 4,096 bytes, with 1,024 windows and depth 64. Each container admits at most 512 child references, counting keys, and a row fits in 4,096 bytes. The 512 blocks can represent 65,536 distinct nodes. A collision chain lookup has 4,096 probes. Actual workloads also have to fit the runner's step budget. The [qualification](../../evidence/convergence/advance/dag/README.md) covers a compiler component. The entire successor exceeds these interpreter limits. The [compiled producer](scale.md) accepts a complete paged projection in one invocation.
