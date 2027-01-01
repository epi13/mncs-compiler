# Expand a pinned selected-SSA artifact

Use a private read-only input directory containing one regular file named
`product`. Supply the expected **file** SHA-256 from a trusted receipt as
64 lowercase ASCII bytes without a newline. Verify the receipt's artifact
identity with canonical VM admission separately. The application neither
admits executable code nor signs the result. Its stdout is a selected-SSA
module for C11 lowering. Do not execute it as a sealed artifact.

For the pinned decoder helper, from the compiler checkout with an empty
private directory at `$stage` and the Stdlib library at `$stdlib`:

```
gzip -dc artifacts/gen9/artifact_decode.artifact.json.gz > "$stage/product"
mncs-vm admit --artifact "$stage/product"
jq -j .sha256 evidence/gen9-native-20261225/artifact_decode.json | mncs-gen10 run-app tools/native_transport/app.json --no-cache --library src --library "$stdlib" --step-budget 128000000 --grant-fs fs_root="$stage" > decoder.ssa.json
mncs-gen10 run-app tools/native_transport/control.json --no-cache --library src --library "$stdlib" --step-budget 128000000 < tools/native_transport/envelope.txt
```

The parser accepts the sorted, compact compiler envelope. It checks the
module path, JSON syntax, DAG shape, postorder, reachability, decoded key
order and uniqueness, expansion bounds and the pin over all bytes read.
Envelope metadata remains opaque. The bootstrap C11 binding preserves
bare `"N"` and tagged `{"I":n}` and unwraps S and B. Only those four
scalar forms, A and O are supported. Input is bounded at 256 KiB and
4,096 nodes. A nodes can span pages with up to 4,096 ordinal references.
Other individual rows must fit in 1,024 bytes. Expansion buffers up to
1 MiB privately, subject to the execution budget. A nonzero exit never
publishes a partial module. Exit 1 covers invocation, file or digest
failure, 2 covers malformed streams and 3 covers final validation or
expansion failure. Check status before consuming redirected output.

The existing bootstrap renderer accepts this module through its optional
`module` argument. The default cold bootstrap still selects historical
projections. Full compiler artifacts require external summary storage,
larger string and object rows and a streaming output sink.

## Decode the executable producer result before packaging

The alternate descriptor `result.json` consumes a private `product` file
and expected SHA-256 in the same way as `app.json`. Put the raw output of
the native compiler executable there. Supply its independently recorded
digest on stdin. The output is the VM emitter result object, ready for
the packager. A successful decode can carry an emitter rejection. Always
honor the inner `ok` field and original diagnostic information.

```
mncs-gen10 run-app tools/native_transport/result.json --no-cache --library src --library "$stdlib" --step-budget 128000000 --grant-fs fs_root="$stage" < expected-sha256 > decoded.json
mncs-gen10 run-app tools/native_transport/result_control.json --no-cache --library src --library "$stdlib" --step-budget 128000000
```

This recognizes compact producer JSON with the exact status/value
envelope, ASCII field names of up to 64 bytes, 32 fields per record,
4,096 nested frames, integer words, booleans and arrays. It converts
discriminants and payloads to ordinary nested $v/$p values. The reserved
disc field must be first and may be followed only by an object payload.
Ordinary arrays remain arrays. The downstream packager already knows how
to read the nested list form. No private host list class is required.
The bounded output is 1 MiB, with at most 512 KiB of input subject to
the step budget. The remaining packager must still validate schema,
identity, type, capability and instruction semantics and arrange sealing
and independent admission.
