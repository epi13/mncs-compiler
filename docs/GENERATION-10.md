# Generation 10 native compiler

Gen 10 starts with the compiler change required by three tooling consumers.
The acceptance criterion for retiring a host path is an equivalent MNCS
implementation, tests included, with observable failure behavior preserved.
A green compiler run alone cannot establish that a repository is host-free.

## Rebuild and use

From the Compiler checkout on the qualified host, use a fresh work directory.
The [receipt](../evidence/gen10-native/receipt.json) pins the parent ELF,
ordered sources, compiler revision, VM, GCC and both outputs.

```bash
set -eu
tools/bootstrap.sh
python3 tools/rebuild_gen9.py --gen10 --seed .build/gen9/stage3.elf \
    --std ../mncs-stdlib/library/std --vm ../mncs-vm/target/release/mncs-vm \
    --work .build/reproduce-gen10
mkdir -p .build/gen10
install -m 755 .build/reproduce-gen10/second/stage3.elf .build/gen10/stage3.elf
export MNCS_COMPILER_CHECKOUT="$PWD" MNCS_COMPILER_GENERATION=10
../mncs-test/bin/mncs-test gen9 tests/gen10_nested_rows.mncs tests/gen10_byte_comparison.mncs
../mncs-test/bin/mncs-test gen9 ../mncs-data/pressure/nested_rows.mncs \
    ../mncs-cli/pressure/context.mncs ../mncs-test/pressures/nested_identity_views.mncs
```

The runner keeps its existing command name. The environment variable selects
the compiler for the planner, declarations and folds. Discovery uses the
pinned Gen 9 scanner. Unset the variable to reproduce the baseline. For one
standalone build pass `--compiler .build/gen10/stage3.elf` to `tools/gen9.py`.
The separate Gen 9 provider stays pinned to its qualified executable.

Gen 9 builds the first compiler. That compiler builds the second from the
same ordered inputs. Both artifacts must pass canonical VM admission and
match their respective hashes. Producer revision changes the sealed artifact
identity. Both builds must emit identical C11 and ELF bytes. A change to the
source closure, producer or published binary requires requalification.

## Shared failure

The emitter recognized nested scalar types but restricted constructors,
repetition and specialized literals to flat sequences. Record and finite
rows also needed schema indexing, reachability and projection. Nested values
now preserve both bounds and the leaf identity through the VM wire. Only
the outer bound can widen on borrow. Invalid row types, missing schemas,
a third nesting level and out-of-range bounds remain rejected.

| Consumer | Gen 9 pressure | Gen 10 result |
| --- | --- | --- |
| Data P-DATA-009 | Exact rows in a record | Grid passes. All 50 tests pass with StoredRow and again with direct Cell rows. |
| CLI P-CLI-009 | ApplicationContext.argv | Context passes. All 54 parser and dispatcher tests and four entry tests pass. |
| Test P-018 | Nested identity views | Identity fixture, four provider and three selection cases pass. Across 11 suites 74 pass and one is intentionally skipped. |

The [prior validation record](../evidence/gen10-native/consumers-62105e5.json) lists checkout
revisions, commands, source and artifact identities and VM totals. The
[compiler regressions](../tests/gen10_nested_rows.mncs) cover finite repeats,
record indexing, ragged views, Nat specialization and exact-to-view returns.
[Negative checks](../tests/vm_emit_nested_seq_suite.mncs) cover row length,
bound kind, outer narrowing and invalid indices or element types.

## Process output pages

Test needs a 4096-byte page for compiler output. The Gen 10 emitter accepts
concrete repeat lengths through 4096. Above 256 it encodes one operand
and a repeat count. The artifact adapter validates that count against the
sequence width and expands it before canonical VM admission. The
[page tests](../tests/gen10_repeat.mncs) cover the first compact run,
a short view, a full view and an exact page. The emitter suite checks
oversize and invalid view lengths.

## Byte sequence comparisons

Selection tests compare long UTF-8 identities under a fixed instruction budget.
Profile 0.19 admits equality and ordering for matching byte sequences.
VM opcode 30 compares the live bytes in unsigned lexicographic order. A
shorter equal prefix sorts first. The operation does not normalize text.
Earlier profiles and sequences of other element types remain ineligible.
This support covers VM emission and execution. Scalar and WASM lowering
do not implement this operation.

The [regressions](../tests/gen10_byte_comparison.mncs) exercise all six
predicates, empty slices, embedded zeros and the high bit. See the
[consumer runs](../evidence/gen10-native/consumers.json) for the current build.

## Remaining conversion work

* Data and CLI have no tracked host implementations or test scripts. Data
  still uses StoredRow for Gen 9 compatibility. The [earlier direct-layout run](../evidence/gen10-native/consumers-66f91bf.json) used
  temporary copies of table, ops and image with StoredRow replaced by
  [Cell; 4], row wrappers removed and row projections used directly.
  Data P-DATA-010 remains a VM cost issue. The two generated CSV batches
  use 107452 and 107504 steps. Keep the 200000-step default and all eight
  indices. A single batch needs a new cost measurement before adoption.
* Test still has Python tools, compatibility tests and launchers. The native
  capture application handles one-shot output through 4 MiB per stream
  with explicit timeout and truncation flags. P-001 and P-006 still need
  process lifecycle control and retained VM session transport. Replace discovery, manifest and
  artifact I/O, isolation, Store checks and evidence transport with native
  interfaces before removing compatibility tests.
* Compiler still has Python transport, sealing, C11 generation, bootstrap
  and verification tools, plus Rust and shell sources. A native build
  interface must preserve source hashes, test spans, callable signatures,
  VM admission and artifact identity. No new host test runner is required.
* This result concerns VM emission. The separate Commons WASM report
  MNCS-COMPILER-F124E232DEB3, source-level language requests such as
  literal syntax, enum equality and generic inference, and the external
  application-build obligation have no closure evidence here.
