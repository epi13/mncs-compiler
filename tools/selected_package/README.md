# From expanded SSA to an admitted selected artifact

Run the controller on the existing bounded [typed ordering](../typed_fingerprint/README.md) and [sealing](../native_seal/README.md) surface. It accepts no DAG, supplied fingerprint, prior seal or reference product. It requires a trusted upstream expansion and metadata. Full compiler transports and generic callables use a separate [package interface](../compiler_package/README.md).

## Trusted inputs

Start from an immutable source snapshot. Copy four regular files into an empty private working directory for one invocation. Give the controller exclusive write authority only over this disposable copy. Do not point it at the source snapshot. It changes and deletes intermediate files. The process working directory and fs_root must denote the same directory with no other writers.

| File | Contents |
|---|---|
| header | Eight metadata lines as in the sealer contract, with line six replaced by literal null and LF |
| module | Strict compact sorted expanded SSA JSON |
| schema | Exact tools/typed_fingerprint/schema |
| templates | Exact tools/native_seal/templates |

PINS is an external file of exactly 128 lowercase hex bytes, the authorized header SHA-256 followed by the authorized module SHA-256. Use trusted absolute paths for the installed CLI, canonical VM, Compiler checkout ROOT and Stdlib library LIB. Only use immutable tools and descriptors from the reviewed revision. The parent can run the CLI with these descriptors and requires the caller to bind both executable paths to their grants. It does not authenticate arbitrary tool paths.

```
"$CLI" run-app "$ROOT/tools/selected_package/app.json" --no-cache \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process runner="$CLI" --grant-process process_capability="$VM" -- \
  "$CLI" "$ROOT/src" "$LIB" "$ROOT/tools/native_seal/typed.json" \
  "$ROOT/tools/native_seal/seal.json" "$ROOT/tools/native_seal/index.json" \
  "$ROOT/tools/native_seal/finish.json" "$ROOT/tools/construction/controller/digest.json" \
  "$VM" direct <"$PINS"
```

For the staged path replace `direct` by `wide "$ROOT/tools/native_seal/typed_hash.json"`. Each child has a 300-second deadline and the same 128 million step limit. The direct path regenerates the typed header and seals the original module. Wide mode generates the ordered preimage privately, measures and rehashes it, and then regenerates the header. The controller retains the authenticated original module through the subsequent DAG indexing pass. Only a checked private index can replace it. A separate measurement binds the index to final assembly.

## Recovery and output

If the ordering pass cannot meet the supervised deadline, run the two standalone fingerprint stages exactly as described in the [split handoff](../typed_fingerprint/README.md#split-handoff). Require successful exits, keep every intermediate private and retain the original module binding. Never treat an arbitrary header as resumed work. Stage the completed header, original module and templates alone in a fresh directory. Supply the completed header digest and original module digest on stdin. Use the same invocation with resume.json instead of app.json and replace direct by wide with no further argument. This trust boundary depends on the independently verified first stage. The recovery command cannot prove header provenance by hashing bytes.

Accept y only after a zero exit and exactly 64 lowercase hex bytes on stdout. The controller compares the artifact ID with the canonical VM's admission result and checks the admission schema and status. It rejects truncated or unsuccessful processes and checks every written page. A VM refusal removes y. An interruption or a file-provider error may leave unadmitted scratch data. Discard it. Reuse requires the same ordered inputs, schema, templates, source revision, runtime and VM identities. No failed invocation supplies a cache entry.

Exit 2 covers invocation and inventory. Exit 3 covers typed construction, 4 header staging, 5 indexing, 6 envelope generation, 7 file writing, 8 VM refusal and 9 cleanup failure. This path does not replace the application runner or prove the semantics of the upstream source-to-SSA conversion.
