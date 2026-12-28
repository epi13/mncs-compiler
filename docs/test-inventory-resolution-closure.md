# Suite resolution closure (MNCS-TEST-P-014)

The Stage-0 application-build provider emits
`source_test_inventory.resolution_closure` for inventory-bearing requests
(starting at request /3, response /6). The Gen-10 bootstrap CLI emits the same
source contract under `inventory.resolution_closure` for a successful
`mncs test-inventory SUITE.mncs` with `valid: true`. Its file resolver hashes
the UTF-8 bytes it hands to the frontend, including bundled dependencies.
Conflicting authorities and missing imports remain compilation errors.
Use the platform path separator for `MNCS_LIBRARY_PATH` (colon on Unix,
semicolon on Windows).

Use the block only on a verified build for the current suite and only
with schema_version `mncs.compiler.resolution-closure/1` and boolean
`complete: true`. Require both digests. Missing, incomplete, malformed or
unsupported data requires the host superset fallback. Re-resolve on every
snapshot before reusing evidence. Keep runtime, verifier, manifest and
other non-source inputs bound separately.

* `modules` contains the suite and successfully loaded imports sorted by
  declared module name. Each entry has `module`, `source_path` and
  `artifact_identity`. Paths are logical snapshot keys. The suite uses
  `root` and imports use the resolver's exact requested names, including
  aliases for versioned declarations. They are never filesystem authority.
* `artifact_identity` is SHA-256 of the exact UTF-8 source bytes, including
  comments. Each digest uses the prefix `sha256:` and lowercase hex.
* `closure_digest` hashes compact UTF-8 JSON of the module array with
  sorted object keys and no ASCII escaping. The compiler checks the
  frontend rows against successful resolver reads, source identities,
  declared identities and program dependencies. Missing or duplicate
  records cannot yield a complete result.
* For application-build, `compile_configuration` uses the application cache index v6 hash with
  the fixed root label `mncs.compiler.test-configuration/1`. It binds
  contract, generic seeds, callable roots, test selection, pinned compiler
  semantics, probe executable, backend, target, capabilities, effects,
  optimization and verification policies and entry. Source profiles are
  bound through source bytes. Rebuilding the compiler can invalidate reuse.

Run `python3 tools/check_inventory_closure.py` with the pinned probe and
family checkouts. Set `MNCS_NATIVE_APP_PROBE_BIN` to use an explicit build.
This verifies exact source hashes, ordering, transitive edits, unrelated
sources, root relocation, capability changes and a missing dependency.
The host fallback remains necessary until the Test consumer verifies
equivalent reuse decisions across both measurement paths.

The standalone configuration digest hashes a compact JSON array of
`mncs.cli.test-inventory/1`, compiler semantic identity, reference language
profile and the prefixed SHA-256 of the embedded build receipt. This command
admits no selection or execution flags. Keep executor settings separately
bound. Compare source digests across producers, but never substitute one
producer's configuration digest for another's.

Run `python3 bootstrap/gen10/check_inventory_closure.py /path/to/mncs`
against a patched bootstrap. It checks exact bytes, path independence,
unused files, transitive edits, conflicting authorities and missing imports.

## Execution receipts

Use the patched Gen-10 CLI to capture the inputs of an actual test run.
A separate invocation of test-inventory can observe different files.

```sh
mncs-gen10 test tests/self_suite.mncs --library native \
  --library ../mncs-stdlib/library --format receipt --result result.json
```

The full result carries `execution.resolution_closure` from the frontend
that supplied the executed program. Its configuration additionally binds
the native test domain, filters, requested and selected test identities,
verification plan, step budget, unsupported-case policy and backend.
Transport paths and elaboration cache settings are excluded. Compare native
execution configurations only against the same producer contract.

With `--format receipt`, stdout is one JSON line bounded to 1024 bytes
including the line ending. The `mncs.native-test-receipt/1` object contains
the verdict, classification, selected count, inventory identity and
`resolution_closure` without its module array. The `evidence_id` is
`sha256:` plus the lowercase SHA-256 of the exact full result bytes
written by `--result`. It identifies the result even when the caller
does not request a file. The caller owns storage and authentication.

Require normal completion, the expected verdict and classification,
nonempty selection and a complete closure before considering reuse.
A failing test can have a complete closure. An invocation or compilation
error has no reusable closure. The receipt cannot establish provider trust
or coverage of manifests and other non-source inputs.

Replay with `python3 bootstrap/gen10/check_test_receipt.py /path/to/mncs
/path/to/mncs-test/native /path/to/mncs-stdlib/library`.
