# Direct selected SSA export

This opt-in application converts a trusted single-source compiler reply into sorted expanded SSA 0.5. It uses no packaged artifact, earlier graph, type dictionary, projected header, external JSON processor or Python object. The resulting bytes are the module input for [typed fingerprinting](../../typed_fingerprint/README.md) or [expanded argument framing](../expanded/README.md). Package metadata, target membership, authorization, independent canonical VM admission and the semantic verifier remain separate responsibilities.

## Execute

Use the [verified selected-call batch](../../selected/README.md#batch-mode). Preserve each original successful z reply and the source with its exact request label including the 00_ prefix. For one selection, put only those two immutable regular files in a fresh private directory WORK. Name the reply raw and set LABEL to the request label such as 00_assertions.mncs. Bind grants in reply then source order to the exact same two files. Use their independently approved lowercase SHA-256 measurements in that order on stdin with no separators. ROOT and STD are absolute Compiler and Stdlib library paths. Keep output outside WORK.

```
printf '%s%s' "$REPLY_SHA" "$SOURCE_SHA" | mncs-gen10 run-app "$ROOT/tools/construction/export/app.json" \
  --no-cache --library "$ROOT/src" --library "$STD" --step-budget 128000000 \
  --grant-fs fs_root="$WORK" --grant-sha256 inputs="$WORK/raw" \
  --grant-sha256 inputs="$WORK/$LABEL" > "$PRIVATE/module"
```

Require exit zero, a complete result and independent comparison before use. On interruption or any failure discard all staged output. The supervisor must verify the compiler, request, source and reply as a unit. Hash grants measure files but do not establish their relationship. Never supply an arbitrary JSON document or accept a module as executable code.

## Profile

The application indexes balanced containers in the compact, LF-terminated compiler reply. It relies on the producer contract of ASCII field names and numeric byte arrays. This avoids recursively descending the tail of a linked list for every sibling access. An authenticated negative compiler response is rejected. The application derives the source closure hash from the file label and measured original bytes, checks the source module span, and derives module identities through artifact_provenance. It renders function-local names through artifact_symbol, scalar operations through the compiler catalogue and types through artifact_type. Declaration fields sort lexically. Constructor and projection indices use the original wire schema order.

This profile covers the [nine measured cases](../../../evidence/convergence/sprint/export/README.md). The reply cap is 524,288 bytes. Other bounds include 4,096 container levels, 32 object fields, 512-byte printable identities without escapes, 63 record declarations and fields per record, 1,023 items in a regular list and less than 1 MiB of module output. It handles one declaring module, nongeneric functions, at most one supported bounded iteration per function, records, scalar values and one-dimensional scalar sequences. No finite declarations, long identity references, host capabilities or compiler-scale modules are qualified. This is a projection of already verified producer data. It does not validate general JSON or every semantic constraint of an unknown program. Rebuild on changes to producer encoding, application, shared compiler modules, runner or Stdlib. No mutable state is reused across invocations.

Run controls.json with the same libraries and step budget, no grants, arguments or stdin. It checks sibling skipping, a key spanning two pages, linked-list values, owner parsing, lexically ordered integer comparison output and mismatched container refusal.
