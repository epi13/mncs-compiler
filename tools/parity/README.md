# Compare canonical Gen 8 native and VM payloads

Use only independently admitted, authenticated artifacts in the retained compact, sorted native emitter schema. This streaming comparator checks byte equality outside the artifact ID and the source lowering_refs string array. It requires the canonical source field order and backend version 0.1, unescaped printable lowering references and an unchanged payload. It is not a JSON validator. Equivalent JSON with different whitespace or ordering can be rejected. Never use a parity report to admit an artifact or accept a different schema.

Stage the immutable VM artifact as a and the native artifact as b in a fresh private directory WORK. Use no links or concurrent writers. Set STD to the Stdlib library. Supply the observation time as 32 UTC bytes with six fractional digits, without LF. The caller owns the time and must bind the two digest grants to the same files in this order. For historical reproduction only, supply the original receipt timestamp.

```
printf %s "$OBSERVED_AT" | mncs-gen10 run-app tools/parity/app.json --no-cache \
  --library "$STD" --step-budget 128000000 --grant-fs fs_root="$WORK" \
  --grant-sha256 inputs="$WORK/a" --grant-sha256 inputs="$WORK/b"
```

Success returns the complete parity report on stdout. The comparison covers the prefix from the artifact ID closing quote through the opening bracket of lowering_refs and the suffix from the matching closing bracket through EOF. A second comparison of the excluded elements when lengths match determines the source equality flag. Failures return nonzero without publishing a report. Discard partial outputs on interruption. Each compared span is bounded to 256 MiB and both array boundaries must fall within the last MiB. The measured step budget can be reached sooner.

Use controls.json with the same libraries and budget and no grants for the marker, reference grammar and timestamp checks. Re-run after any change to the schema, emitter, artifact pair, runtime or comparator. See [measurements](../../evidence/convergence/pure/parity/README.md).
