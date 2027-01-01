# Gen 10 convergence, 2027-01-01

**BLOCKED.** Keep Gen 9 recovery, the patched operational CLI and the independent comparison routes intact. This candidate is local. No pin, promotion, publication or upstream edits.

## Scope and identities

The Atlas projection at c1c27939e1f5d62c classified Compiler as experimental. The actual local source was main a83f64954d64067bbd32dae43288a60d27ed528e, ahead of origin by one. The campaign left its untracked evidence and configuration in place. Only a local clone and disjoint agent snapshots were edited. See ledger.json for exact dependencies, commits and the runnable CLI digest. Its build provenance has not been independently reconstructed. The Gen 10 archive and 57 patches, locked Stage-0 comparison, Gen 9 recovery ELF, paged-index producer and current source are different identities.

The baseline includes 451 tracked suffix matches. Three are native .mncs.inc fragments (76 lines). The remaining 448 files and 149,705 lines are unchanged. The compiler grew from 82 to 87 modules. No historical evidence was deleted. host.wc provides Git-ordered baseline rows. The native test convergence_inventory_tests.mncs defines the authoritative one-based assignment. inventory.json gives a human-readable projection, migration dependencies and priorities. entrypoints.txt lists workflow, obligation and documentation references. direct-imports.txt covers selected Python imports. The 451-row assignment test checks gaps, duplicates and wrong classes in the native data. It does not ingest or verify the text projections. These are preliminary responsibility groups. Dynamic callers, exact active versus historical counts, and per-file retirement estimates remain incomplete.

## Integration and acceptance

L, G and P started on isolated a83f649 snapshots. T followed P in the policy workspace and imports only the existing liveness implementation. The lead owned integration and verification revision 64. Cold producer inputs exclude these additions. Reuse requires the same source and tool identities, declared imports, selection, configuration, grants and budgets. Invalidate on changes to any of them. Rebuild the producer if reachable producer inputs change. The historical cold checks must continue to pass. Roll back additive suites with their obligation entries and module pairs. No shared mutable cache is required.

* P exposes a grant-free selector through src/compiler/backend_selection.json. Only MNCS_PROBE_BACKEND is projected. Tests cover all defaults, case, long identifiers, explicit overrides and malformed contexts. The app returns exit 3 for an unknown suite and exit 4 for output over 1 KiB. Python exceptions, catalogue callers and general environment values remain a separate contract.
* L migrates 90 keyword and near-miss cases plus scanner modes, comments, page seams and cursors. L.initial.json records a mistaken expectation for a version literal. The corrected fixture agrees with the independent oracle. scan.log and keywords.log compare 11 and 180 tokens. The existing reference harness is still required.
* T validates bounded function observations, preserves ABI, implicit failure, loop and operand roots, and filters both logical and packed transfers. Limits are 128 blocks, loops or row entries, 4096 inputs, results, edges and distinct roots, 8192 IDs. The VM must first verify types and dominance. Wire extraction, full spine reconstruction and actual producer parity remain open.
* G uses the existing binding table and decoder. Typed admission accepts up to 4096 nodes and 4096 references per node. No rejected result carries actions. VM and compiler limits remain distinct. Compiler expansion is 9,000,000, one test uses 8,500,000 and the VM source uses 8,000,000. No permission to interchange these gates is inferred.
* W was held on convergence/wide-source at 560a662. The existing emitter failed MNE183 because replace([blank;8],0,root) did not supply a contextual sequence type. A typed local resolved elaboration. Both cold range and constructor input checks then detected source drift. See W-pin-failure.log and pins.log. The pinned files were restored in the accepted candidate. Only a freshly qualified successor could replace them. Do not update expected digests to bypass this check.

## Running the checks

Use the exact installed mncs-gen10 identified in ledger.json. Each .time record contains the invocation, wall time, user and system CPU and peak process RSS. Run from the compiler checkout with fresh output paths. The linked libraries must match the ledger. For example

```
mncs-gen10 test tests/artifact_graph_tests.mncs --no-elaboration-cache --library src --library /home/epi13/Documents/Projects/mncs-test/native --library /home/epi13/Documents/Projects/mncs-stdlib/library --format receipt --result /tmp/graph-replay.json
env -i PATH=/nonexistent /home/epi13/.local/bin/mncs-gen10 run-app src/compiler/backend_selection.json --no-cache --library src --library /home/epi13/Documents/Projects/mncs-stdlib/library --step-budget 1000000 -- decl
```

Require a nonempty complete selection, passed classification, no fallback and matching closure. The selector returned cranelift without a host search path, returned reference_interpreter with an explicit override on an unknown suite, and refused the unknown suite without one. The independent reference invocations are recorded in scan.time and keywords.time. The Stage-0 probe reported one initial miss and one subsequent hit. No aggregate cache or savings estimate is inferred.

The initial G suite required a larger budget. default-G.json records exhaustion. Exact expansion took 1,657,002 steps. MNE121.json records the compiler rejecting equality on u64 sequences. The optimized native path scans for uniform array references, checks one edge through the decoder and charges every repeat under the same limits. It keeps the general path for mixed arrays and all objects. The same exact-limit case takes 145,769 steps. The 4095-edge case fell from 567,957 to 52,157. A new test covers 63, 64, 4096, mixed and forward edges. The full nine-test receipt is byte-identical with and without elaboration cache enabled at the 200,000 default. No test or limit was dropped.

## Environment and qualification boundaries

Environment rejected the broad definition. The narrower project-environment.json entered session ses_ad65df2ff76add42 for the compiler alone. The old proof campaign cmp_compiler_source_proof_20261117 remained separate. Initial unscoped continuation was ambiguous across 16 campaigns. The only foreign claim reported at entry was unrelated to Compiler. Store-backed checkpoint and resume succeeded. A fresh agent recovered checkpoint 2 and the earlier candidate but no claims or evidence attachment. Local assignment and Git integration still required manual coordination. The campaign-state base differed from the newest narrative checkpoint. Using the reported state base registered the first immutable reference at chk_c9798975edefdd37. Environment holds the reference. The Git objects live in the isolated clone.

The installed Test launcher refused a stale interface (expected 250cc7a0bb83ae9180e7aea8584d11c65a13069b5884abf6d3da541389add54d, loaded 1175b29fd7bf443e7b7cce1d13a0cd76fae249800c046d0baf49409794c1ea82). Regeneration and consumer validation belong in a dedicated Test session. No binding was relaxed. The direct Gen 10 test command has separate evidence. Fabric 0.2.0a31 reported Collamore02 Windows available with Gen 10, but the exposed dispatch contract offers pytest, Python and Cargo jobs and no suitable native candidate-test route. No private transfer was made.

Full language conformance, proof discharge, crash recovery, sustained concurrency, cross-platform execution, general direct executable construction and substitution of the normal CLI remain UNKNOWN. The operational Rust route, Python packaging and C11 construction, GCC, canonical VM, checked transport helpers and independent Stage-0 comparison must remain until their corresponding routes have independent equivalence and absence tests. No requirement to carry them into a pinned Gen 11 has been established.

## JSON input and upstream qualification

J and U add the native input application and a strict decoder for escaped JSON strings. The application consumes one bare nodes/root object of at most 1024 bytes. It returns one ASCII binding digit per node only after the graph passes. It accepts a subset of node forms, rejects unsupported shapes and malformed references, and performs no filesystem or process operations. It neither constructs the final SSA value nor authorizes a VM artifact. Numbers, multi-field objects, large inputs and spill remain reasons to retain the existing production path. UTF-8, escaped key equivalence, surrogate pairing, object order, aliases, invalid syntax, root order, full capacity and truncation are covered. A printable ASCII prefix can be copied directly. The full-buffer test fell from 334,824 to 70,936 steps.

The source candidate 16318fecb59d86e2ed3087dba1f29cd3bc08a723 passed 48 tests at the default 200,000 steps. The seven timed receipts under 16318fe/ sum to 41.74 wall seconds. All repeat the same receipt hashes as their individual final runs. Revision 65 adds six native obligations. The inventory test is a campaign check. The pre-existing admission, decode and order suites passed 12 tests, and the independent host comparison routes passed seven policy and six C11 admission checks.

The standard-library array scanner accepted a closing bracket immediately after a comma. The direct reproduction is [1, ]. The first empty-array position and the position after a comma formerly shared state 5. Session ses_0626970e11bcef26 and intent int_d6f32f003a883dab scoped S to a separate stdlib clone. Commit ad3b70085ac387d6e3eb2ab045fd172603ef7706 introduces a required-value state, updates native vectors and regenerates the manifest and bundle. The pinned verification, bundle and corpus checks passed. The live consumer did not compile (MNE173, missing mncs.platform.identity.v1), so live qualification remains UNKNOWN. See stdlib/ for the original runs.

The main candidate keeps the array-separator check while the installed library is unchanged. Branch convergence/stdlib-consumer at be71113ab6dd1dd5a17779613a68e5f16ebb28d5 removes that check for the fixed stdlib. Against the old library this exact consumer failed two tests. Against S all eleven passed. See final/paired-before.json and final/paired-after.json. Integrate the paired change only with the corrected library. The application also returned 248 for a typed string, integer and object graph, refused duplicate decoded keys with exit 2 and refused the trailing comma with exit 7. Both refusal streams had zero stdout bytes. The actual application ran without a host search path.

```
printf '%s' '{"nodes":[{"S":"a"},{"N":{"I":"7"}},{"O":[[0,1]]}],"root":2}' | env -i PATH=/nonexistent /home/epi13/.local/bin/mncs-gen10 run-app src/compiler/artifact_graph_input.json --library src --library ../stdlib-candidate/library --step-budget 2000000 --no-cache --
```

The dedicated Test session was denied by Environment scope checks. The stdlib session checkpoint is chk_89489eead7a95475. No foreign checkout was modified.

## Final source and producer replay

The accepted source is 8d478d228e004926fa2986e91e9fa1cd3b6e22db. T2 adds a whole-function rewrite with staging, refusal without mutation and a second closure and fixed-point check. The seven suites under 8d478d2/ passed 53 of 53 cases at the default budget with zero fallback or host subprocesses. These supersede the earlier 48-case run. Their wall times sum to 37.78 seconds. Peak individual RSS was 793,604 KiB. The unchanged six receipts match the corresponding earlier run, and T2 matches final/T2.json byte for byte. The standalone T2.json includes an additional terminal newline from JSON stdout formatting.

One serialized three-stage reconstruction ran on Fedora 44 x86-64. The checkout route consumed the authenticated paged-index parent deadbf9a4fcff244866feed5c5508586675cc7e900cf5eddfe713dd5f8aa204e and the verified 40-helper transport directory. The work directory name records the checkout when the run started. Its 15 producer inputs never changed during the campaign. Later independent edits were outside this closure. The output proof is byte-identical to evidence/gen10-native/checkout-rebuild.json. This verifies exactly the producer closure, not the patched Rust CLI, a clean bootstrap from archives, the new modules or a default operational switch. Full helper renewals were zero. The run consumed 931.88 wall seconds, 748.63 user and 180.90 system CPU seconds, 6,555,632 KiB peak process RSS. The fixture application ran concurrently, without another full producer. Aggregate memory and worker scheduling overhead were not measured.

Use the command in rebuild.time with a fresh absent work directory. Preserve the original seed and transport directory. The Python orchestrator, canonical VM, artifact packaging, C11 emitter and GCC remain required. Compare the complete proof and compare stage C and ELF bytes. Compare second and third compiler.json and receipt.json as well. The first artifact correctly differs because its producer is the parent.

The new additions were exercised separately using the second rebuilt ELF. Follow native-T.time and native-G.time with new output names. The existing gen9.py driver selects lineage by actual compiler digest. Both native artifacts were independently VM-admitted. The canonical VM completed a leaf DAG with status 0, depth and expansion 1 and binding 1. A function without an entry block returned error 1 with no removal. These are narrow consumer executions. The full direct test suites used the patched CLI.

```
/home/epi13/Documents/Projects/mncs-vm/target/release/mncs-vm run --artifact ../G-admit.json --callable mncs.compiler.artifact_graph.v1::admit --args evidence/convergence/leaf.json
/home/epi13/Documents/Projects/mncs-vm/target/release/mncs-vm run --artifact ../T-rewrite.json --callable mncs.compiler.parameter_projection.v1::rewrite --args evidence/convergence/no-entry.json
```

The fresh recovery check at chk_34d4d2888b5c8e98 recovered two immutable evidence references and verified the ledger at 1403288 against its digest. Remote availability was neither requested nor established. The isolated Git bundles require the corresponding baseline commits. No shared branch was changed.

### Isolated W fixture results

On branch convergence/wide-source, stage a copy of tools/native_image/emit.mncs as ../lib/mncs/compiler/native_image.mncs and compare the files before use. Execute the exact mix.time or literal.time command with the matching tests/fixtures/native_chain.mncs or tests/fixtures/native_literal_gap.mncs on stdin. Capture stdout privately and compare the recorded digest before execution. The small filter matched its 366-byte pin and returned 110 for little-endian u64 arguments 1 and 2. With the host search path disabled the wider filter matched its independent 1931-byte pin and returned 97 for the same arguments. No evidence of general compiler construction, wrong-pin behavior through this new entry, or admission as a cold successor is claimed. This branch still fails the historical closure guards.

### Owner gates

| Gate | Status | Evidence or outstanding requirement |
| --- | --- | --- |
| Native implementation and host convergence | BLOCKED | New callable paths pass focused checks. Operational adapters remain. |
| Bootstrap and operational route | BLOCKED | Explicit verified parent and helper reuse. Python, GCC and patched Rust still required. |
| Pressure | BLOCKED | Fixed array grammar locally. Test launcher, live Platform dependency, and W succession remain open. |
| Correctness and consumers | UNKNOWN | Focused and differential results above. Full conformance, hardware matrix and proof obligations remain open. |
| Checkout self-host and determinism | PASS for the 15-input closure | Three stages with byte-identical C and ELF, stable successor receipts. |
| Environment | Partial | Store reference recovery passed. Delegation, worktree ownership and integration were manual. |
| Cost | UNKNOWN | Recorded timings and RSS, no approved aggregate threshold or unbatched comparison. |
| Provenance and recovery | Partial | Verified producer receipt and existing parent hashes. No full disaster-recovery drill or alternate platform replay. |
