# Generation 9 experimental compiler

## Default native bootstrap

The default bootstrap uses the [compressed VM seed](../artifacts/gen9/compiler.artifact.json.gz)
and [two independent native outputs](../evidence/gen9-native-20261225/isolated-rebuild.json).
Its SHA-256 is `6cbe1fa03ce043a3d39aac834f2d44bd3fb68a8e1d8559f49de8c8ad8fab229f`.
This seed records the native entry and source closure. The older experimental
candidate below includes historical Stage-0 lowering references. Both emit
the same C11 and the same ELF on the qualified host. The seed's different
provenance changes its sealed VM identity.

From a clean checkout with Python, GCC and an installed canonical VM, run

```bash
set -eu
tools/bootstrap.sh
vm=../mncs-vm/target/release/mncs-vm
python3 tools/gen9.py --vm "$vm" --output .build/add3.json \
    --target mncs:0.2:function:mncs.vmcorpus.arith.v1::add3 \
    ../mncs-vm/tests/corpus/arith.mncs
# For this historical source rebuild use the Gen 9 checkout at a543560.
python3 tools/rebuild_gen9.py --seed .build/gen9/stage3.elf \
    --std ../mncs-stdlib/library/std --vm "$vm" --work .build/reproduction
```

Use fresh output paths. The driver accepts up to 64 sources in dependency
order with the root last, up to 1024 pages per source and 4096 pages total.
It prefixes names with an ordinal so snapshot identities sort in dependency
order. It refuses unknown seed bytes and missing callable identities. It
publishes only a matching, independently admitted artifact. The compiler
requires a host that reproduces the qualified ELF. An unsupported compiler
or platform fails closed. The host adapters still perform wire encoding,
C11 emission and sealing. Native code owns compilation and SSA lowering.

Use `tools/bootstrap.sh --stage0-reference` for legacy provider and oracle
tests. The Stage-0 source is archived in
[mncs-reference-studies](https://github.com/epi13/mncs-reference-studies/tree/9aedbdf/experimental/stage0).
## Selected VM products and native discovery

The experimental `selected-vm-artifact/1` capability accepts a JSON request
with `schema_version` set to `mncs.compiler-vm-request/2`, a root `source`
path, an optional ordered `dependencies` array of paths, and a `target`
such as `mncs:0.2:function:mncs.vmcorpus.arith.v1::add3`. Use
`python3 tools/vm_provider.py emit --request request.json --cache .build/products`.
The older whole-module provider and application builder retain their own
contracts. Gen 9 does not substitute an oracle when a build fails.

The [discovery module](../src/compiler/discovery.mncs) consumes the compiler's
paged lexer and header parser. It identifies top-level declarations and
imports, records original byte spans and emits equal-width edits for
parameterless test declarations. This index does not verify a body. The
selected compiler and VM must accept the resulting program. The adapter
includes each original file digest in its snapshot label and the lowered
digest in the closure. An edit between equivalent function and test
spellings still invalidates the artifact. The first invocation rebuilds
the discovery executable from [pinned inputs](../evidence/gen9-native-20261225/discovery.json)
and checks its artifact and ELF against retained hashes.

The VM checks sealed test references. The Gen 9 case fingerprint uses
original declaration bytes. Its signature hashes the selected SSA type
contract under `mncs.gen9.test-signature/1`. Do not equate these with
historical Language fingerprints. Debug maps contain root declarations,
body-entry byte anchors and SSA operation identities. Operations without
a known location have no line mapping. General effects, manifest-driven
selection and full expression spans are outside this surface.

Verify with `python3 -m pytest tools/test_gen9_discovery.py`,
`../mncs-test/bin/mncs-test gen9` and `../mncs-debug/bin/mncs-debug live
start --gen9-source FILE --callable MODULE::NAME`.

## Earlier qualification and comparison

The frozen 15-module closure at `555b52690a45f8a213ac2c786f72ab6342acde05`
reuses indexes during SSA checking while retaining page validation.
[Preflight](../evidence/gen9-native-20261225/preflight.json) verified the
Gen 8 parent and the 2,640-page manifest. The standalone native route
reached a [fixed point](../evidence/gen9-native-20261225/receipt.json).
The verified VM generation catalog remains unchanged.

| Identity | SHA-256 |
|---|---|
| Gen 8 parent | 3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f |
| Sources | b54e6748bacb0a7476a37e412fadf96b11cfc3eeccf717ee55a13d03c64e2993 |
| Native candidate | cdcfe4ca20add9075f3c7f35e8da7e2b6f4deadb6de91ca1d99d4bac36925b1e |

Gen 8 and each successive compiler were lowered to C11 and built with GCC.
All three executions produced the same 3,149-function VM artifact.
The pinned VM admitted all three. The rebuilt VM exercised the core, baseline
and diagnostic suites. The ecosystem replay began with the earlier VM
digest during a release rebuild. Treat its VM identity as the initial
observation only. The replay does not prove a single runtime throughout. VM admission and execution of compiled programs
do not demonstrate a VM-hosted compiler fixed point.

## Reproduction

Use a checkout with the parent in local custody, the locked Stage-0 probe,
the sibling VM and the compiler sources at the recorded revision. Run from
the compiler root. Each qualification command uses the development candidate
explicitly. The stored evidence check reads only the committed JSON.

```sh
set -e
python3 tools/check_gen9_native_evidence.py
python3 tools/qualify_gen9_native.py
w=.build/gen9-native-b54e6748bacb
python3 tools/replay_gen8_cohort.py "$w"
export RUST_MIN_STACK=16777216
qualify() {
  python3 tools/run_stage2_family_conformance.py \
    --compiler-artifact "$w/stage1.artifact.json" \
    --expected-artifact-sha256 cdcfe4ca20add9075f3c7f35e8da7e2b6f4deadb6de91ca1d99d4bac36925b1e \
    --compiler-role experimental_gen9 --development-candidate "$@"
}
qualify --output "$w/core.json"
qualify --output "$w/rest.json" \
  --target vm-batch-summary --target vm-request-policy --target cli-token \
  --target cli-schema --target cli-parse --target cli-render --target cli-dispatch \
  --target env-doctor-unavailable --target test-compile-verdict \
  --target ls-status-query --target debug-diagnostic-coherence
for suite in baseline diagnostics rollback
do
  python3 tools/run_gen9_qualification_slices.py "$suite" --output "$w/$suite.json"
done
```

The replay requires the historical source bytes or their Git history. It
restores changed files by digest into temporary storage. The frozen cohort
includes effectful cases even when fresh pure discovery excludes them.

## Results and remaining work

The 15 core outcomes matched the oracle. The 92-target baseline retains the
unsupported stdlib-core-numeric case. The 387-target ecosystem replay matched
every Gen 8 outcome across 44 repositories. All 1,522 executed cases agreed
and 13 targets refused compilation. All 17 diagnostic and recovery controls
passed. Opt-in rollback to Gen 8 and reentry preserved cache isolation.
These suites overlap. Their totals cannot be added to infer module coverage.

The VM-hosted build and independent rebuild remain outstanding. Use the
compiler succession driver with parent gen8_839a18e71119 and explicit sealing
revision 555b52690a45f8a213ac2c786f72ab6342acde05 in a retained execution
context sized for the prior 5,018-second run per pass. Verify both identities
and compare executable payloads before any change to the verified catalog.
The native receipt is separate. Keep the existing Gen 8 artifacts intact.

The crypto provider still requires end-to-end effect lowering and admission
for [CP-0033](../pressure/0033-imported-crypto-call-type-mismatch.md).
This experiment makes no claim of complete incremental compilation, general
imported nominal support, native test migration or canonical promotion.

Run `python3 tools/run_gen9_vm_succession.py` for a preflight. With a
retained job sized for both VM passes, append `--execute`. The driver
uses the verified VM parent and the frozen closure above. The VM-only
checkpoint directory separates these builds from legacy probe-bound seals.
No Stage-0 revision or executable is selected for the new build. It does not publish or promote the result.
