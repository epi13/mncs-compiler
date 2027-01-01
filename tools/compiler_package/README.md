# Compiler-scale envelope assembly

The driver builds an artifact from seven independently supplied sections. It takes no previous seal, no full compiler artifact, no serializer script and no prebuilt schema-order table. The `native` mode labels both the upstream DAG encoder and the new outer packager. Use `replay` only to compare with the historical byte representation.

## Input contract

Use a private, writable directory containing exactly seven immutable regular files in bytewise order. The directory must remain exclusive until the process exits. Replay is defined for the Gen 10 bounded compiler surface with generic specializations, no capability requirements and no tests. Each input must be canonical, compact JSON with the same UTF-8 spelling as the compiler's typed packager.

| File | Input |
|---|---|
| a | Single sorted array of callable records with function, module, name and semantic fields |
| b | Compacted DAG object with nodes and root in VM order |
| c | Array of exported SSA function IDs |
| d | Sorted generic records including args_spellings, canonical_args, function, generic_function and generic_module |
| e | Ordered lowering_refs array. Its third entry is the historical transport-codec attribution |
| f | Quoted SHA-256 fingerprint immediately followed by quoted selected SSA identity, 66 then 86 bytes, no whitespace |
| g | Verbatim templates file beside the driver. Its SHA-256 is checked separately |

For qualification, the authority supplies the lowercase hex SHA-256 of the concatenated binary digests of a through i, including the expected digests of the two schema-order tables. The result is independent of the artifact ID. The frozen test uses the value in the evidence directory. To qualify another input, independently validate the typed tables before accepting new hashes. Recomputing an expected digest from untrusted inputs does not authorize them.

From the private directory, with absolute CLI, VM, STD, ROOT and PIN paths to the runner, canonical VM, Stdlib library, Compiler checkout and 64-byte pin file, run

```
"$CLI" run-app "$ROOT/tools/compiler_package/driver.json" --library "$STD" --no-cache \
  --grant-process assembler="$CLI" --grant-process process_capability="$VM" \
  --grant-fs fs_root=. --step-budget 128000000 -- \
  "$CLI" "$ROOT/tools/compiler_package/assemble.json" "$STD" "$ROOT/src" "$VM" native <"$PIN"
```

Use only trusted executable paths and descriptors. The Fedora process provider must be available for this top-level driver. The two children only receive an empty environment, the filesystem root and explicit file digest grants. Inputs are bound in bytewise name order by the driver. Do not use the lower-level applications as publication gates.

## Staging and validation

The order pass projects the sorted callable and generic arrays into VM field order as h and i. It preserves number and string spellings, scanning one record in a window of at most 512 bytes. The qualified subset contains no escaped metadata or embedded closing braces. Records must fit together with their trailing delimiter. Each table is limited to 2 MiB and 8,192 rows.

The first assembly pass writes the complete schema-order preimage x. The second obtains its full measured SHA-256 through the existing runtime's digest capability and writes the canonical sorted file y with the measured ID. The MNCS program owns ordering, replacements, target metadata, output writes and failure transitions. No large file is sent through argv, stdin or stdout. A section can occupy at most 128 MiB, subject to the actual runner step bound. Individual file reads and writes are at most 64 bytes. Each assembly invocation has an independent 128 million step budget and a 300-second deadline. The driver checks canonical VM admission of y and requires its reported identity to match the new seal.

Only a zero driver exit and its 64-byte digest authorize consumption of y. Never publish intermediate files. On interruption or any failure discard the private output directory and restart from clean inputs. A retry into a nonempty staging set is refused. The binding is invalidated by changes to any section, table order, schema, templates, tool or runtime provider. Native and replay must each use a fresh directory.

This boundary consumes the upstream DAG, exports, lowered declarations, references, typed fingerprint and selected identity. It does not reconstruct those semantics from a raw producer response. No default compiler route is changed.
