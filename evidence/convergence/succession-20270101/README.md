# Gen 10 Host Capability Succession & Retirement Ledger · 2027-01-01

Baseline commit: `b748659` (`mncs-compiler` `main`).
Campaign Environment session: `ses_3b7e87ef0fab388f` (claim `clm_22888e8d2a2e8d42`).
Canonical Gen 10 pin status: **UNCHANGED (unpinned; owner approval required)**.

## 1. Host Dependency Convergence Metrics

| Metric | Baseline (`b748659`) | After Succession Batches | Delta |
|---|---:|---:|---:|
| Tracked host files (`.py .rs .sh .ps1 .c .h`) | 422 | 375 | **-47 files (-11.1%)** |
| Tracked host lines (`.py .rs .sh .ps1 .c .h`) | 146,673 | 138,191 | **-8,482 lines (-5.8%)** |
| Verification obligations inventory revision | rev 77 (104 obs) | rev 80 (171 obs) | **+67 obligations** |
| Registered `native_first_class_test` suites | 42 | 107 | **+65 native suites** |
| Retired Python verification obligations | — | 2 (`backend-policy-native`, `pressure-reproductions`) | **-2 Python obs** |
| Full compiler reconstructions performed | 0 | 0 (no compiler closure mutation) | Verified incremental reuse |

## 2. Integrated & Pushed Batches on `origin/main`

1. **Batch 1 (`bee4eeb` / `6a5555b` / `15e5f57`) — Policy, Verification & Superseded Host Retirements:**
   - **Retired `tools/backend_policy.py` (236L) and `tools/test_backend_policy.py` (125L):** Migrated all 17 direct + 6 indirect `tools/test_*.py` callers via `tools/probe_paths.py::select_backend` directly onto native `src/compiler/backend_selection.json` (`mncs-gen10 run-app`). Verified all 8 classified suites, forced defaults, explicit overrides, and fail-closed `LookupError` on unknown suites (`lexer`/`source`). Preserved `src/compiler/backend_policy.mncs` byte-unchanged (corpus SHA-256 pin).
   - **Retired `tools/test_pressure.py` (40L):** Replaced with pure-MNCS `tools/verification/pressure/verify.mncs` + `app.json` verifying all 9 negative reproducers, positive control, and 3 negative self-controls.
   - **Retired `tools/differential_evidence.py` (139L) and `tools/test_differential_evidence.py` (113L):** Replaced with pure-MNCS `tools/verification/differential/` (`differential_evidence.mncs`, `summarize.mncs`, `app.json`) + `tests/differential_evidence_tests.mncs` (7/7 PASS) and migrated `tools/test_native_decl_vm_emit.py`.
   - **Retired 40 verified dead/superseded host Python scripts (-7,899L):** Exhaustively checked across all 51 sibling MNCS repos, `.github/`, `.mncs/`, `tools/`, `bootstrap/`, `src/`, `tests/` (0 broken imports across all 317 remaining `.py` files). Includes `account_vm_artifact.py`, `candidate_rollback.py`, `parallel_compiler.py`, `incremental_compiler.py`, `test_gen6_campaign_tools.py`, Gen 2–9 one-off recorders/qualifiers, Oct-2026 probes, and zero-caller Gen-10 checks. Preserved `ecosystem_gen7_expansion.py` & `ecosystem_gen6_expansion.py` due to active cross-repo import in `mncs-rights-provenance/scripts/qualify_gen8.py:14`.
   - **Decoupled `tools/emit_go.py` from `C11Emitter`:** Direct `mod["functions"]` lookup (`test_emit_go.py`: 4/4 PASS).
   - **Registered 64 verified passing native `.mncs` suites** (183 test cases) into `.mncs/verification-obligations.json` (rev 78).

2. **Batch 2 (`234291f` / `cfdcd57`) — Bootstrap Utilities, Proof Gate & Promotion Policy:**
   - **Retired `tools/compile_sources.sh` (69L):** Migrated last caller `tools/native_image/check_binary64.py` onto native `tools/raw_source/app.json` and cleaned `.github/workflows/gen10-lineage.yml`.
   - **Retired `bootstrap/gen10/check_static_proofs.py` (54L):** Cut over `bootstrap/gen10/install-windows.ps1`, `install-rollout.sh`, `rollout.py`, and `.github/workflows/windows-publication.yml` onto native `bootstrap/gen10/proof_gate.mncs` / `proof_gate.json` (`proof_controls/controls.json`: OK).
   - **Added pure-MNCS `tools/bootstrap_sources/` (`patch.mncs`, `app.json`, `controls.mncs`, `controls.json`):** Exact unified-diff patcher + SHA-256 closure verifier matching `tools/bootstrap_sources.py` byte-for-byte on `provider-stack` and matching negative `bootstrap hunk content drift` refusals on `binary32`/`original`.
   - **Added pure-MNCS `tools/promotion_readiness/` (`evaluate.mncs`, `app.json`):** Direct CLI & self-controls over `src/compiler/qualification_policy.mncs::evaluate_promotion_readiness`. Registered both in `.mncs/verification-obligations.json` (rev 79).

3. **Batch 3 (`725e741` / `3867240`) — Generalized Unpinned Native C11 Lowering (Cluster B Breakthrough):**
   - Generalized `tools/construction/{registration,bodies,groups,unit,portable}/` beyond checkout hashes/dictionaries:
     - Wired `c11_backend_policy` admission, added `f32`/`f64` float types, inline schemas, structured metadata emission (`raw_types.mncs`), non-frozen inline arithmetic, full scalar/conversion/constant/void support, and direct `p3` prototype emission.
     - Added unpinned `tools/construction/groups/general.mncs` and `tools/construction/unit/general.{mncs,json}` supporting arbitrary entry signatures/arities (`0..N`), empty `p0..p4`, `--frozen`, `--strict-input`, `--embedded --require-arena-free`, `--raw-bytes`, and `--byte-page`.
     - Verified end-to-end on the real 8,461-byte production `mncs.test.assertions` SSA 0.5 module (`dag_producer` → `portable/index` → `unit/general` → `gcc -std=c11 -O1 -Wall -Wextra -Werror` → live ELF execution): `(true, true, 42)` → `passed:true, code:42`; `(true, false, 99)` → `passed:false, code:99`; `--embedded --require-arena-free` compiled cleanly to `.o`; unknown entry rejected cleanly (code `11`). All existing pinned `registration`, `bodies`, `portable`, `transport`, and `expanded` controls remained green.

4. **Batch 4 — Shared Native Verification Kit & Multi-Source Export Closure Metadata:**
   - Added `tools/verification/lib/compiler/verify_kit.mncs` + `tests/verify_kit_tests.mncs` (2/2 PASS): typed `mncs-vm` outcome/failure classification (`RETURNED`, `RUNTIME_TRAP`, `SESSION_REJECTION`, `CAPABILITY_DENIED`, `BUDGET_EXHAUSTED`, `PROCESS_FAILURE`, `MALFORMED_REPLY`), paged JSONL line framing, and fail-closed batch folding.
   - Added `tools/construction/export/closure.{mncs,json}` (`--controls`: OK): 1–64 multi-source closure label validation + `artifact_identity.v1` + `specialization.v1` generic metadata derivation.
   - Registered both in `.mncs/verification-obligations.json` (rev 80).

## 3. Compiler, Language & Ecosystem Pressure Observed

1. **`src/compiler/c11_aggregate.mncs:315` keyword collision (`MNP162`):** `fn select()` collides with the 3-argument `select(c, a, b)` intrinsic in `mncs-gen10`, blocking `c11_aggregate_tests`, `c11_bind_tests`, and `c11_rule_tests`. Because `src/compiler/c11_aggregate.mncs` is SHA-256 pinned in `bootstrap/c11_aggregate.json`, `tools/construction/unit/lib/compiler/c11_{aggregate,rule,bind}_gen10.mncs` provides a pin-preserving Gen-10 compatible copy (`select_rule()`) until bootstrap pins advance.
2. **Eager boolean/selection evaluation (`&&`, `||`, `select`):** Confirmed in `registration.mncs`, `unit/general.mncs`, and `verify_kit.mncs` that `&&`, `||`, and `select` eagerly evaluate operands, requiring explicit `if` guards before index/subtraction expressions.
3. **Interpreter step-budget & I/O chunking (`128,000,000` steps, 64B `fs_read_bytes_at`, 1,024 `up_to` bound):** Full-closure 15-file (1.3 MiB) hashing in `bootstrap_sources` exceeds 128M steps in `run-app`, whereas `patch` mode (patching only touched files) succeeds well within budget. Compiler-scale (182 MiB) raw-reply export therefore requires a compiled MNCS binary (`full_export.mncs`, analogous to `full_dag.mncs`).
4. **Environment & Fabric status:**
   - `mncs-environment` (`fd069c1`): `src/environment/event_log.mncs` is a bounded 39-slot disposable-root journal over Store (`58d5530`); the installed provider (`f20c5337dcfd`) still uses the 16-step cached-sequence walk and requires per-session serialized mutations.
   - `mncs-fabric` (`5aa2882`): `mncs-fabric-controller.service` is active locally, but `deploy/native/worker/execute.go` still only executes `@python` offline scripts (no native `@mncs-gen10` remote dispatch plan yet).

## 4. Remaining Host Dependencies & Next Priorities

1. **Cluster A (Packaging/Transport):** Build compiled `tools/construction/export/full_export.mncs` (breaking 512 KiB / 4,096-depth / 1 MiB limits to feed `standframe` → `wire.elf` + `compiler_package`), then retire `native_vm_artifact.py` (1,352L) and `gen9.py` (436L).
2. **Cluster B (C11 Callers):** Switch `build_actor.py`, `build_socket.py`, `build_stdio.py`, `build_full_image.py`, `gen9_discovery.py`, and `rebuild_decimal.py` onto generalized `tools/construction/unit/general.json` / compiled `whole.elf`, then retire `mncs_c11_backend.py` (2,250L).
3. **Cluster C (Bootstrap):** Switch `bootstrap_sources.py` callers to `tools/bootstrap_sources/`, collapse the 40-helper renewal graph once native packaging + C11 lowering are self-hosted, and retire `bootstrap_gen9.py` / `bootstrap_gen10.py` / `rebuild_decimal.py`.
4. **Cluster D (Operational CLI):** Add `HostCall`/Effect lowering in `src/compiler/vm_emit.mncs` and a thin audited capability-host runtime (`mncs-vm` or C11 host bridge) to replace patched Rust `mncs-gen10` (`run-launcher`, `run-app`, `test`).
5. **Cluster E (Verification):** Use `tools/verification/lib/compiler/verify_kit.mncs` + `differential_evidence.mncs` to migrate the 12 registered VM phase frontier obligations (`tools/test_vm_*_frontier.py`), then `test_project.py` and `test_vm_hosted_vm_emit.py`.

## 5. Gen 10 Pin-Readiness Recommendation

**DO NOT PIN OR CANONICALLY PROMOTE GEN 10 YET.**
- `tools/promotion_readiness/app.json` evaluates `promotion_eligible: false` (`blocking_gates: 4`, `coverage_bps: 91` on current 9/984 selected modules vs 7,500 bps threshold).
- Required blockers before owner pin review: compiler-scale native SSA export (`full_export.mncs`), general operational CLI capability-host spine (`HostCall`/effects), whole-family ecosystem qualification beyond the 9 selected modules, non-VM backend parity receipt, and explicit owner approval.
