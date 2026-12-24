# Compiler pressure

These findings originate in `mncs-compiler` workloads. A finding is not
automatically language pressure: classify compiler architecture, runtime,
backend, tooling, and language separately, then reproduce it at the authority
that owns the behavior. Preserve each original reproducer and history; use the
current reconciliation below for live status.

Current locked Stage-0 CLI/bootstrap reference: `1513bdf62bbcf4d366238dba1d8f2396b2e94128`,
profile 0.18. Earlier pins named below (`4f9e122`, `b0f3e64`, `709ba008`,
`843c5bc`) are preserved as historical evidence with their original
measurements. Current pressure probes are in
[`../evidence/campaign-20261003-pressure-suite-results.json`](../evidence/campaign-20261003-pressure-suite-results.json),
and current native syntax results are in
[`../evidence/campaign-20261003-profile-surface-results.json`](../evidence/campaign-20261003-profile-surface-results.json).

## Current reconciliation (2026-10-09)

| Finding | Current status | Current result and owner |
| --- | --- | --- |
| [CP-0001 bounded source storage](0001-bounded-source-storage.md) | Resolved (representation + pipeline scale) | Native logical immutable source (fixed-stride page compositions to 1 MiB) proven to 558,004 bytes, and the decl/proof/CFG/SSA pipeline now consumes it (CP-0021 pages-outer refactor). Full ABCD matrix: 10 rows, zero ceiling rows; `synthetic-2049` fully green. Single-view spellings survive only as unit-test compositions. |
| [CP-0002 Unicode classification](0002-unicode-source-classification.md) | Open | Current Rust accepts the Unicode module probe; the native frontend remains ASCII-only. Compiler/frontend gap, not a missing generic language feature. |
| [CP-0003 bounded scan cost](0003-scan-traversal-cost.md) | Workload restructured (measured); language unchanged | Hot parser loops now use conditional chunk-chains (`if !done` skips; total fuel unchanged): 1-fn 901811→352537 steps, 10-fn exhausted→returned. The `while`/MNP106 behavior still reproduces (green pressure suite) but the compiler workload no longer needs it here. |
| [CP-0004 boolean comparisons](0004-boolean-comparison.md) | Resolved | Current Stage-0 accepts boolean equality and negation. Native parser support for current syntax is tracked by CP-0015. |
| [CP-0005 test transport](0005-test-transport.md) | Open, reduced | The cached retained-session probe avoids rebuilding sessions, but Python/Rust still transports test requests and oracle facts. Tooling boundary. |
| [CP-0006 envelope inference](0006-envelope-profile-inference.md) | Open | Leading-comment profile probe still produces MNE002. Stage-0 envelope/tooling behavior. |
| [CP-0007 bootstrap evidence cost](0007-bootstrap-evidence-cost.md) | Re-measured; unresolved obligations remain | Release-mode linked kernel compile repeats byte-identically in 1.090/1.088 seconds at the current pin, with 221 CMP301 obligations. Earlier same-shape timings are retained as historical. No measurement establishes native cost or peak memory. |
| [CP-0008 finite payload visibility](0008-finite-payload-visibility.md) | Resolved | Current producer and imported consumer fixtures both elaborate. The original backend/source-level authority is Stage-0; it does not imply a native compiler module resolver. |
| [CP-0009 iteration fuel chaining](0009-iteration-fuel-chaining.md) | Resolved for tested cases | Current profile accepts a counted bound of 256 and repeated iteration identities. The compiler still uses its explicit bounded scans. |
| [CP-0010 scalar match dispatch](0010-scalar-match-dispatch.md) | Resolved | Current Stage-0 accepts the total integer-match fixture. Native parse/proof/verified-SSA now cover integer scalar match (6 verified functions, 4 corruption rejections); see the project/value-SSA evidence. |
| [CP-0011 acyclic-call machines](0011-acyclic-calls-machines.md) | Partial; nested-match scope resolved | Nested-match parsing/verified-SSA resolved via explicit machines (`cre1-evidence-combine` green unmodified; residual: outer stack temps / payload bindings fail closed). The structural recursive AST/function fixture passes. Numeric self-recursion and mutual recursion still fail with MNE130; explicit current-profile probes are in `pressure-current-results.json`. |
| [CP-0012 payload sequence ban](0012-payload-sequence-ban.md) | Resolved | Current Stage-0 accepts the finite sequence payload fixture. |
| [CP-0013 keyword field `next`](0013-keyword-field-next.md) | Resolved | Current Stage-0 and native `decl.parse_unit`/`decl.prove_unit` accept the field and projection under Profile 0.18. |
| [CP-0014 bool payload regression](0014-bool-payload-regression.md) | Resolved upstream and natively covered | Current Stage-0 accepts the bool-payload fixture; native parse/proof/verified-SSA cover finite matches and enum construction (10 verified functions, 10 corruption rejections). Backend lowering remains open. |
| [CP-0015 version-aware frontend](0015-version-aware-frontend.md) | Resolved for tested forms | All 21 Profile 0.18 differential cases conform: native parsing and proof accept `!`, negative atoms, repeat literals, `next`, and integer `match` with matching Stage-0 diagnostics. Broader grammar remains bounded. |
| [CP-0016 linked record call validation](0016-linked-record-call-validation.md) | Resolved upstream | The exact compiler-origin call now returns after a generic language runtime fix for nested nominal payload validation. |
| [CP-0017 poisoned-result semantic recovery](0017-semantic-poison-recovery.md) | Resolved in compiler; full semantic twin passes | Both operand orders and the 131-case semantic suite plus eleven proof verdicts match current Rust diagnostics, including ordered codes/spans, with identical repeated native results on the retained backend. |
| [CP-0018 verified native-SSA arithmetic](0018-verified-native-ssa-arithmetic.md) | Resolved upstream (2026-10-04, `mncs-language` `890c78d`) | Verified native-SSA integer arithmetic landed; this compiler ledger's former Open summary was stale. Residual native-SSA aggregate, switch, and sequence envelopes remain separate. |
| [CP-0019 host-intrinsic callee model](0019-host-intrinsic-callee-model.md) | Resolved in compiler through verified SSA (current profile) | Five operations prove (kinds 53–67) and lower to verified kind-9 SSA with canonical identities; both pulling real sources reach verified SSA unmodified. Backend lowering, old-profile gating, and deferred view behaviors remain open; see the finding. |
| [CP-0020 heterogeneous match env order](0020-heterogeneous-match-env-order.md) | Resolved in compiler | Match lowering reversed block-parameter environments, misaligning arm-to-join edges for mixed-type envs. Fixed at the shared prepare step; scalar/finite/projection sections cover it. |
| [CP-0021 declaration logical-source fuel](0021-declaration-logical-source-fuel.md) | Resolved in compiler | `decl`/`flow`/`ssa`/`project` consume logical pages with global positions (flat pages + descriptors + cover check in `project`). Full ABCD + 1,362 s closure green; `test_decl.py` digest byte-identical. Remaining ceilings: 1024-byte span-compare fail-closed, M=1024 page arrays. |
| [CP-0022 native lexical `not` kind](0022-native-lexical-not-kind.md) | Decided: version-neutral contract kept | Bare `!` stays kind 7 + MNL002 with the `decl` 0.13-gated reinterpretation (no `not` kind). Parse/proof conformance proven via CP-0015; differentials keep comparing modulo the classified pair. |
| [CP-0023 backend value-arena ceiling](0023-backend-value-arena-ceiling.md) | Open; full project boundary unresolved | Current `decl.mncs` whole-source parse/signature ingestion passes at the 1513bdf pin, while the earlier `source.mncs` + `lexer.mncs` project request exhausted the 128 MiB arena at the recorded 3e874f pin. The current real `flow.mncs` project target ended before a compiler result, so it neither confirms nor clears the arena pressure; owner remains `mncs-language`. |
| [CP-0026 real-flow HIR prelude reconstruction](0026-real-flow-hir-prelude-reconstruction.md) | Open; measured boundary narrowed | Matched research-bytecode backend-preparation runs reach `Program::lower_to_ir` after validation, then stop at a 1,600 MiB sampled RSS threshold before its `ir-prelude` completion event. Reducing requested artifact emissions did not materially change cost. This is a compiler/model pipeline optimization in `mncs-language`, not a language-syntax request or semantic rejection. |

## Current Compiler campaign pressure (2026-10-17)

| Finding | Current status | Current result and owner |
| --- | --- | --- |
| [CP-0027 Language verified-fact reuse](0027-language-verified-fact-reuse.md) | Partially resolved; application reuse verified | Compiler and Language now prove real `mncs-test` digest-app fact reuse: 30 facts reused after a root comment edit and 29 reused when one imported assertion body changes, with one changed fact recomputed, fresh invalid-source rejection, tamper fallback, and canonical VM equivalence. One full frontend invocation remains per changed snapshot; nominal, generic-specialization, and effect/capability invalidation still need application coverage. |

## Incremental parse workload (2026-10-23)

| Finding | Current status | Current result and owner |
| --- | --- | --- |
| [CP-0028 large-source trivia parse reuse](0028-large-source-trivia-parse-reuse.md) | Resolved (Language `d74402a`; Compiler workload verified) | The real digest application reuses all three imported parses and the root syntax tree after a comment edit, parses and publishes zero sources, reuses 30 semantic facts, and preserves Stage-0 VM output. Fresh-process reuse and the changed-import invalidation path also pass. |

## Gen8 Value SSA scale (2026-12-24)

| Finding | Current status | Current result and owner |
| --- | --- | --- |
| [CP-0029 Value SSA instruction envelope](0029-value-ssa-instruction-envelope.md) | Resolved and qualified in Gen8 | Chunked walks cover the existing 8,192-value envelope. The production-shaped 1,889-instruction block passed; the Gen8 fixed point and production-family qualification are recorded. |

## Stage0 probe support (2026-12-24)

| Finding | Current status | Current result and owner |
| --- | --- | --- |
| [CP-0030 Stage0 probe closure and stack](0030-stage0-probe-closure-and-stack.md) | Closure fixed; test-specific bounded stack setting verified | The probe now includes decl_lex and decl_prove. A 16 MiB Rust worker stack prevents the observed Cranelift thread overflow on the 1,889-instruction SSA regression. |

| [CP-0031 Compiler succession runtime window](0031-compiler-succession-runtime-window.md) | Gen8 fixed point verified; projection transport remains unavailable | The long verifier completed and its ambiguous retry was resolved by session readback. Direct Environment continuation/resume now returns Transport closed; the shell cannot apply projections without the selected-session context. |
| [CP-0032 Artifact decoder expansion envelope](0032-artifact-decoder-expansion-envelope.md) | Resolved for Gen8; canonical admission passed | Gen8 expands to 8,504,840 nodes, above the old 8,500,000 limit. The finite limit is now 9,000,000, with adversarial and boundary tests. |
| [CP-0033 Imported crypto verification call](0033-imported-crypto-call-type-mismatch.md) | Open; focused differential needed | The new Gen8 corpus target reaches SSA and is refused at an imported nominal call with a type mismatch. No runtime trap or parity failure occurred. |

## Operating sequence

```text
current compiler workload
        ↓
smallest faithful reproduction + current Rust comparison
        ↓
classify owner and reconcile Commons evidence
        ↓
change only the owning layer
        ↓
return to the original compiler workload and prove resolution
```

The language change for CP-0016 is committed independently in
`mncs-language` revision `b0f3e6447dbdefb5cd9fceeb43da2ab1909a7e70`; its
focused generic model tests and the originating compiler call are covered in
the campaign evidence. The remaining current blockers are native compiler
architecture limits. No new MNCS language feature is being proposed by this
reconciliation.
