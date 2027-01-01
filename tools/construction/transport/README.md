# Direct graph and body output

For a graph argument and the type and whole-body helpers use the [standalone route](../portable/README.md). The types mode authenticates the separate 1,033-byte printer emitted for a single graph argument. The graph mode accepts only its own distinct printer.

The [graph](graph.mncs) and [body](body.mncs) entries return a page of byte spans. Each entry calls the actual producer and fails the page on refusal. The body entry checks both the error code and the exclusive end ordinal. The graph entry requires at least one group and refuses overflow. No JSON formatter or JSON reader handles these outputs.

## Project the writer once

Use the [graph bootstrap](../../../evidence/convergence/scale/graph/README.md#build-the-executable) or [body bootstrap](../bodies/README.md#native-lowering) with the following source order and target. Keep the existing producer entry and VM admission. Require the ordinary strict-input binary driver from C11Emitter with bootstrap compatibility enabled. The driver is an intermediate projection. Do not run it to produce the final bytes.

* For graph use 00_full_dag.mncs and 01_graph.mncs. Target mncs:0.2:function:mncs.compiler.transport_graph.v1::main.
* For body use 00_reader.mncs, 01_stream.mncs, 02_layout.mncs, 03_flow.mncs, 04_instruction.mncs, 05_bodies.mncs, 06_body.mncs. Target mncs:0.2:function:mncs.compiler.transport_body.v1::main.

Place the ordinary driver alone in a fresh private directory WORK as a regular file named a. ROOT, STD, CLI and E denote absolute paths to the compiler, Stdlib library, patched application runner and [evidence](../../../evidence/convergence/onward/transport/README.md) directory. Set KIND to graph or body and BIN to a fresh output executable path. Use a trusted SHA-256 measurement without a trailing newline, verified against the exact reviewed projection. Use -O2 for graph or -O1 for body.

```
"$CLI" run-app "$ROOT/tools/construction/transport/app.json" --no-cache \
  --library "$ROOT/src" --library "$STD" --grant-fs fs_root="$WORK" \
  --grant-sha256 inputs="$WORK/a" --step-budget 128000000 -- "$KIND" <"$E/$KIND.pin"
gcc -std=c11 "$OPT" -Werror -Wall -Wextra -Wno-unused-function "$WORK/out.c" -o "$BIN" -lm
```

Require exit zero and OK from the application. The projector authenticates the supervisor's grant, verifies the complete terminal printer shape by digest and checks both runtime templates before using their fragment offsets. The original argument reader, strict EOF check, typed entry call and all compiler functions are unchanged. The [runtime](../../../src/compiler/c11_runtime.mncs) supplies the nested byte-page writer and checked flush. These are one-shot results. An incomplete page returns failure before emitting bytes. The executable writes no continuation marker.

## Execute

Run the executable with the same **trusted framed request** as its producer and a fresh private result path. The graph result is b. Body results are the exact contiguous ranges in [function order](../../../evidence/convergence/scale/bodies/README.md). For example, the following invocation replaces a binary-helper call followed by JSON parsing.

```
"$BIN" "$REQUEST" "$RESULT"
```

Require zero exit, nonempty output and independent verification before consumption. A malformed binary request may trap and leave a diagnostic at the result path. A failed write may leave a prefix. In either case discard the entire private directory. Never expose bootstrap readers to untrusted arguments. Use exclusive work directories without concurrent writers and bind every digest grant to the same immutable regular file read by the program.

For the checkout ranges set RESULT to a through n in a fresh directory in ascending start order. The join command requires exactly these files and their digest grants in order. Use the digest of the ordered concatenation of the raw 32-byte measurements as a single trusted 64-byte lowercase hex string on stdin. The following uses the reviewed checkout partition.

```
"$CLI" run-app "$ROOT/tools/construction/transport/join.json" --no-cache \
  --library "$STD" --step-budget 128000000 --grant-fs fs_root=. \
  --grant-sha256 inputs=a --grant-sha256 inputs=b --grant-sha256 inputs=c \
  --grant-sha256 inputs=d --grant-sha256 inputs=e --grant-sha256 inputs=f \
  --grant-sha256 inputs=g --grant-sha256 inputs=h --grant-sha256 inputs=i \
  --grant-sha256 inputs=j --grant-sha256 inputs=k --grant-sha256 inputs=l \
  --grant-sha256 inputs=m --grant-sha256 inputs=n <"$E/join.pin"
```

Require zero exit and OK. Use z as p5 in the [assembly chain](../chain/README.md). The joiner accepts one to 25 nonempty files totaling at most 64 MiB. It does not confer permission to lower a different graph or replace a stage. The existing independent package and group verification gates remain mandatory.

## Limits and reuse

A graph result holds at most 4,096 groups of 512 borrowed spans. A body result holds 1,024 groups of 512 spans. Runs share no mutable state. The driver projector handles inputs up to 4 MiB. Changing the generator, templates, wrapper, source order, entry, target, bootstrap or compiler flags invalidates the executable measurement. Review the exact driver and its terminal shapes before authorizing a new projection. An altered binary input, range, dictionary or partition invalidates the corresponding product and downstream group checks.

Run controls.json with the same two library grants as app.json, no filesystem or digest grants, and cache disabled. It checks the exact templates and rejects shortened variants. Live comparison and negative controls are documented in the evidence directory.
