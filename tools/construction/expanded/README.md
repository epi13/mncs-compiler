# Frame expanded SSA for the compiled DAG producer

The [MNCS application](expanded.mncs) serializes one authenticated, compact, expanded SSA module into the [full DAG producer's binary argument](../../dag_producer/scale.md#trust-and-framing). This stage needs the application runner, Stdlib, directory access and one SHA-256 measurement. It has no process grants. No previous output or bootstrap serializer enters the transformation. The input must already be an authorized expanded module. The driver checks file identity and size, leaving JSON syntax, SSA semantics and admission to their respective owners.

## Invocation

Use a fresh private directory containing only the immutable regular file a. Supply its approved SHA-256 from an independent source as exactly 64 lowercase hexadecimal bytes on standard input without a newline. The filesystem and digest grants must bind the same file, and the measurement must not be inside the working directory. With absolute paths to the runner, Compiler, Stdlib library and approved digest, run inside this directory

```
"$CLI" run-app "$ROOT/tools/construction/expanded/app.json" --no-cache \
  --library "$STD" --grant-fs fs_root=. --grant-sha256 inputs=a \
  --step-budget 128000000 <"$DIGEST"
```

Accept only exit zero and OK followed by LF. The complete argument is z. Require its independent measurement before granting it to the binary reader, which allocates by declared length. On failure or interruption discard the entire working directory, including any partial z. Do not reuse a populated directory for a retry.

## Parallel groups

A group contains 4,096 consecutive pages of up to 4,096 bytes each. The final group and page can be short. All lengths are little-endian u64. The group count is the ceiling of input length divided by 16,777,216. The framing profile accepts from 1 through 268,435,456 bytes, subject to the runner's step and resource limits.

An optional argument after -- selects just one group. Letters a through p denote groups 0 through 15. Only group a includes the initial total group count. Use a separate private directory and the same approved input for each group. Require success from every requested invocation, then concatenate the z files in ordinal order, with no separator or padding. The [qualified checkout](../../../evidence/convergence/onward/expanded/README.md) uses eleven groups a through k. Never run only the first group as a complete file when more are required.

The ordered bytes are deterministic. Cache reuse requires the same authorized input digest, source and imported framing routines, Stdlib, runner, output ABI and group selection. No mutable state is shared across runs. The no-grant controls.json entry checks the size and group selectors. The data path shares word and copy_page with [registration](../registration/frame.mncs).
