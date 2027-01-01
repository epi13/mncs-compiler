# Typed selected-SSA fingerprint

Use [typed.json](../native_seal/typed.json) before [seal.json](../native_seal/seal.json). This entry computes the selected module fingerprint from the expanded SSA before any artifact envelope exists. It takes no existing DAG, seal, or selected fingerprint. It needs an upstream expanded SSA module, function metadata, references, target and module identity.

Stage a private immutable directory with three files.

* `module` is the sorted expanded SSA 0.5 input described in the [sealer contract](../native_seal/README.md).
* `header` uses the same eight LF-terminated JSON values with a literal `null` on line six. An existing fingerprint is rejected.
* `schema` is [the fixed field order dictionary](schema). The application checks its size and SHA-256. An optional fourth regular file named `templates` is ignored in this stage.

The supervisor must bind both filesystem and SHA-256 grants to the same immutable module. Supply the SHA-256 of the incomplete header followed by that of the module as 128 lowercase ASCII bytes with no newline on stdin. Source authorization remains the caller's responsibility. For the [Harness fixture](../../evidence/convergence/successor/seal/lane), replace line six in a private copy of the header as described above. Run from the compiler checkout with absolute paths.

```text
printf %s c81c313b035ea103a488b840967bb31b1504d22453fae6e3e1ba9e052884c01dbe68ba9b779ecde57a8854e7668685d6efa868caa12f11627a62afdfd5127e35 | \
  env PATH=/nonexistent "$APP" run-app tools/native_seal/typed.json --library src --library "$STD" \
    --no-cache --step-budget 128000000 --grant-fs fs_root="$INPUT" \
    --grant-sha256 measured="$INPUT/module" -- header >"$STAGE/header"
```

Check exit status before using the private output. Supply the completed header, original module and sealer templates to the next stage. Its first integrity digest covers the completed header. The `order` mode emits just the canonical preimage for byte comparisons.

The strict native parser interns complete source values and captures the child ordinals at container close. Each dictionary line gives the insertion order for one complete set of object keys. The application computes a lexical rank for each field, checks exact names and cardinality, then reorders key/value edges together. Empty and single-key objects have only one possible order. Arrays preserve sequence order. Unknown multi-key shapes fail closed. The bounded traversal expands repeated references, then hashes the resulting compact bytes in MNCS. The original sorted graph is untouched.

These 25 shapes cover the qualified selections. Adding a shape requires review for ordering ambiguity, updating the dictionary length and digest and a fresh independent comparison. This stage does not validate complete SSA semantics. Its output still requires independent VM admission. It inherits the sorted parser's unescaped-string, function-count, container, node, input-size and runner-step limits.

## Split handoff

For a large input, run `typed.json` with `-- order`. On success, measure that private output as a file named `order`. Keep the original incomplete header immutable. Stage either exactly these two files or the four regular files `header`, `module`, `order`, `templates`. The latter two downstream inputs, module and templates, are checked by name and kind only in this pass. The manager must retain the binding between the original authorized module and the successful ordered output. A digest alone does not establish this binding.

Run [typed_hash.json](../native_seal/typed_hash.json) with the same library and budget settings, the new filesystem grant only and no application arguments. Stdin is the incomplete header SHA-256 followed by the measured ordered output SHA-256, again 128 lowercase ASCII bytes. The application independently hashes all preimage bytes in MNCS and compares that result with the supplied integrity measurement. It emits the same completed header as direct mode. Discard partial or stale outputs if either process fails. The sealer always consumes the original sorted module.
