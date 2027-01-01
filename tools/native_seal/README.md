# Bounded selected-SSA sealer

Use the [selected package controller](../selected_package/README.md) to regenerate the typed fingerprint, seal and check canonical VM admission from a single disposable input directory.

`seal.json` is an MNCS application with one read-only filesystem root. It takes a sorted expanded module and typed metadata. It builds a fresh, compacted DAG, writes the envelope in schema order for its SHA-256 identity, and writes a complete artifact in sorted file order. The native path has no old DAG, artifact identifier, process capability, or Python codec. Run the independent VM on the result before use.

## Input and invocation

Use a private directory containing exactly three regular files. The checked-in Harness example has the first two under `evidence/convergence/successor/seal/lane`. Copy them and `tools/native_seal/templates` to that directory. The two lines of `templates` are fixed schema and sorted-file layouts. The application checks the exact template digest before reading any substitution.

* `module` is expanded JSON with object keys in strictly increasing UTF-8 order, one to eight SSA 0.5 functions, unescaped strings, integer literals, booleans, null, arrays and objects. There is no DAG wrapper.
* `header` is eight LF-terminated JSON values in order. Supply the first SSA function identity, module name, function name, semantic function identity, lowering reference array, typed selected SSA fingerprint, SSA module identity, and target object. Use the upstream 0.1 target and lowering metadata. The native mode updates both transport attributions after checking the legacy codec reference at index two and matching the complete target layout.
* Supply exactly 128 lowercase ASCII bytes on stdin, the SHA-256 of the header followed by the SHA-256 of the module, with no LF. These are integrity inputs. Their authority comes from the caller. A digest computed from an untrusted file does not establish provenance.

With `APP` the absolute Gen 10 runner, `STD` the standard library and `INPUT` the three-file directory, the example invocation from the compiler checkout is

```text
printf %s aff32ebc8b91cca6ab0005fde6d14021ba8e758f76220bd65e0562b08149f2c1be68ba9b779ecde57a8854e7668685d6efa868caa12f11627a62afdfd5127e35 | \
  env PATH=/nonexistent "$APP" run-app tools/native_seal/seal.json --library src --library "$STD" \
    --no-cache --step-budget 128000000 --grant-fs fs_root="$INPUT" -- native >lane.json
"$VM" admit --artifact lane.json
"$VM" run --artifact lane.json --callable mncs.harness.routing.v1::select_lane \
  --args evidence/convergence/successor/seal/lane-args.json
```

Use `replay` only for exact comparison to legacy artifacts. This mode preserves the old Python attribution in the reference bytes. Use `native` for a newly attributed product. The new provenance changes its seal. The verifier must check the returned status and identity before execution.

The separate `project.json` application prepares differential inputs from a previously admitted product. Its directory contains only `product`. Supply the product SHA-256 as 64 lowercase ASCII bytes on stdin. Use the same library and budget options with `-- module` or `-- header` to write the corresponding input. The projector shares the existing bounded graph reader with the transport checks. It does not supply ordinals, node rows or the old seal to the encoder. It is not needed when the expanded inputs already exist.

## Boundary

This implementation admits up to 524,288 input bytes for the module, 4,096 for the header and 1,024 for each header line. It supports up to eight exported callables on the direct path, no capabilities or generic entrypoints, a stack of 64 containers, up to 4,096 distinct rows, a limit of 512 references per container, and a 4,096-byte encoded row limit. Actual workloads must fit the runner step ceiling. The encoder compares whole tagged rows on hash collisions. It fails closed on overflow, malformed structure, duplicate or unordered keys, mismatched module/function identities, unsupported target layouts, and incorrect grants. No output is released on rejection.

The typed fingerprint covers the producer's original field order. For the qualified shapes, [the native typed stage](../typed_fingerprint/README.md) restores that order from a fixed dictionary, computes the fingerprint and writes the completed header. The caller still supplies source references and upstream expanded SSA. The independent VM remains responsible for semantic admission. Existing compiler construction still uses the historical packager. Compiler-scale paging, general escaped strings and a direct producer handoff remain open for this path.

## Large single-callable inputs

The direct encoder may exhaust a 128 million step invocation before it finishes rendering the larger products. In this case use two fresh directories, INPUT and STAGE, and keep the caller's independently reviewed 128 ASCII hex bytes in PINS. The module in INPUT is expanded SSA. The input supervisor must bind the same immutable module to the digest grant and to the directory seen by the application. Use only trusted, exclusive, read-only inputs. The grant has no independent file identity inside the application.

The first operation checks the header, template, source digest grant, strict expanded JSON, original identities and callable count. It constructs the DAG and returns a private intermediate containing the two input digests followed by the compact module. It does not accept any old DAG or old seal. Require success before retaining any bytes. Supply the exact authenticated output as STAGE/module with the same header and templates. Independently measure this artifact as INDEX (64 lowercase hex bytes). The second operation reads and hashes the entire intermediate, checks both original pins, renders the envelope, computes its SHA-256 and emits sorted VM JSON. The intermediate is a trusted continuation of the first operation. Do not ingest arbitrary index files or infer authority from hashing an uncontrolled input.

```
printf %s "$PINS" | env PATH=/nonexistent "$APP" run-app tools/native_seal/index.json \
  --library src --library "$STD" --no-cache --step-budget 128000000 \
  --grant-fs fs_root="$INPUT" --grant-sha256 measured="$INPUT/module" -- native >"$STAGE/module"
printf %s "$PINS$INDEX" | env PATH=/nonexistent "$APP" run-app tools/native_seal/finish.json \
  --library src --library "$STD" --no-cache --step-budget 128000000 \
  --grant-fs fs_root="$STAGE" -- native >output.json
"$VM" admit --artifact output.json
```

The digest grant is a capability of the existing application runner. The direct route computes both original digests inside MNCS. The staged route retains the same expected digests and the additional index receipt. Neither has process or filesystem write authority. The caller owns redirection and publication after success. Cache only complete outputs by all inputs, encoder revision, template digest and mode. Discard incomplete work and restart from the last trusted input on interruption.

The multi-callable path builds the complete callable and export arrays in module order. Every pair of function and semantic identities must share its suffix after the versioned prefix. The first row must also match the header, including module and simple name. Duplicate callable identities fail. Explicit array lengths and delimiters preserve a full 512-edge container, including rows larger than one output chunk.
