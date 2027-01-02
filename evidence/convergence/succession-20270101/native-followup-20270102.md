# Native follow-up, January 2, 2027

The baseline is 3d3186f. These three changes reduce tracked Python by 670
lines net. No compiler pin, installed provider or deployment changed.

## Promotion gates (905174f)

The host collects receipts and renders the report. The MNCS policy computes
coverage, each of eight gate verdicts, their count and overall eligibility.
The extended CLI accepts 21 values. The original 15-value interface keeps
its output format. The report now requires an available Gen 10 runner.

On the same checkout, the old and new reports matched except for the
observation timestamp, both for default inputs and with zero non-VM
backends, rollback disabled and governance approved. The default report
remained blocked on coverage and governance. All four compiler succession
tests, five qualification tests and native promotion controls passed.

## Math frontend (924bbf0)

The native application ran ten individual compiler canonicalizations with
the CI-pinned standard library (f04c01f) and the local library. Both yielded
the same 899 bytes as the retired Python checker and the committed math
report. Replacing sin(x) by cos(x), sin(cos(x)) or an unknown function
caused refusal without a report. The checker expects the compact canonical
operation encoding and bounds each captured reply at 8192 bytes.

## Parity driver cleanup

The active Stage 2 runner owns emission for VM batch summaries, request
policy and CLI dispatch. Removed three superseded orchestration functions,
their private emitters, unused field tables, imports and two unused test
helpers. No callers were found in the local project sources examined.

Compared sorted compact JSON for all 70 generated inputs across ten
corpora before and after cleanup. Every corpus digest matched. The Stage 2
CLI loaded, seven comparison regression checks passed, and Ruff reported
no undefined names in the four edited parity and harness files. Checked
the hosted-project preflight refusal and provenance selection for fresh,
matching and mismatched artifacts. Only matching artifacts receive prior
cache and performance measurements.

These are focused Linux checks. The hosted CI workflow, full Stage 2
execution, cold bootstrap and Windows deployment were not run.
