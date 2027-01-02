# Verify opt-in rollback between registered compiler generations

The [MNCS application](rollback.mncs) owns the five-call sequence, cache isolation checks, response validation and receipt. It invokes the existing [application provider](../application_build_provider.py) for actual builds, generation resolution and VM comparisons. No compiler selection is installed or changed.

Use a trusted Compiler checkout with the locked Stage-0 probe at .bootstrap/target/release/mncs-compiler-stage0-probe, verified compiler custody files, Gen 9 helper cache, sibling Stdlib and canonical VM, and the local process provider. The Python process grant is powerful. Review the application, provider, repository, policy executable, libraries and fixture files first and keep them immutable. Use a fresh private directory below .build with no links or competing writers. Bind the exact same work directory as filesystem root and second argument. Run in the checkout root with no ambient input.

```
ROOT="$PWD"
CLI="$(command -v mncs-gen10)"
WORK="$(mktemp -d "$ROOT/.build/registered-rollback.XXXXXXXX")"
"$CLI" run-app tools/rollback/app.json --no-cache \
  --library ../mncs-stdlib/library --step-budget 128000000 \
  --grant-fs fs_root="$WORK" --grant-process process_capability=/usr/bin/python3 \
  --grant-sha256 inputs=tools/rollback/request.json \
  --grant-sha256 inputs=tools/rollback/calls.json -- \
  "$ROOT" "$WORK" "$CLI" gen8_839a18e71119 gen7_e16b2a4 </dev/null
```

For the former default selection use latest and gen6_35b9065 as the final arguments. Use explicit verified catalog names for reproducible selection. The supervisor must bind the digest grants to the actual request and calls in ROOT. The controller checks the two approved digests before dispatch. It uses the locked probe in the checkout and a fixed Python provider command with an explicit PATH and policy executable. The work directory holds Stage-0 cache files and the private comparison cache c. Capture stdout outside it. Accept only exit zero with a complete mncs-compiler.registered-rollback/v1 receipt. Discard a failed work directory. There is no resume. Do not overwrite historical reports.

The order is Stage-0 alone, first generation, rollback generation, first generation again, Stage-0 alone. Each call has a 300-second child deadline and a 65,536-byte stdout limit. The strict cursor rejects malformed JSON and duplicate selected fields. It checks exact authoritative identities, verified fixed-point provenance, three matched cases in each comparison, distinct compiler digests and cache keys, two cold four-invocation records, and a zero-invocation cache hit under the first key. Replacing the call set or changing invocation accounting requires review. A successful comparison grants no promotion authority.

The two historical pre-registration qualification slices inject a candidate resolver not exposed by the provider CLI. They use [candidate_rollback.py](../candidate_rollback.py) internally and retain their original report format. The former standalone Python rollback command is retired. See [live results](../../evidence/convergence/pure/successor/README.md).

Run the no-grant controls in the checkout root.

```
mncs-gen10 run-app tools/rollback/controls.json --no-cache \
  --library ../mncs-stdlib/library --step-budget 128000000
```
