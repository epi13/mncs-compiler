# Profile 0.18 differential

The 21 lines of fixtures/cases are the original sources from ffcb983,
in the same order. They are ASCII and contain no escaped JSON characters.
The fixture digest binds this framing. Native calls use the original
163-byte space-padded input, one logical page, a 1024-byte stride and
the original 1024-page bound. Each case checks both parser and proof
admission, checks exact rejection spans and reports both error spans. The pressure identities
and prior native observations are in
evidence/campaign-20261004-profile-surface-results.json.

The independent Stage-0 oracle runs once with only the source module
selected at startup. Its elaborate requests use unpadded source. Independent
runs with and without the original padding were byte-identical. The ordered
reference.ndjson contains all raw diagnostics from this probe and lock,
including code, span, severity and message. Two captured pages must hash
to the approved digest. Empty responses, truncation, process failure
and diagnostic drift cannot pass. The corpus, native expectations and
oracle digest require independent review after changes.

Run the argv from the mncs-compiler.profile-018-syntax obligation from
Compiler root. Use a trusted existing stage0-probe release and Linux
process provider. No Python policy or execution adapter is needed.
The earlier path seeded a removed decl.v1::prove_unit target. The
live native proof now calls decl_prove.v1 directly. Stage-0 remains
an independent reference, never a fallback for a failed native call.

The application emits one row for each letter A through U. Each of the
two seven-digit fields contains acceptance (1 or 0), three digits for
the start and three for the end. Accepted cases emit zero bounds. The
final plus sign means both decisions matched and rejected spans were
in bounds and matched the reviewed offsets. A minus fails the entire batch. S indicates a reference
failure. P indicates input drift. The earlier Python report layout and
per-call probe counters remain in Git. The new gate keeps diagnostics,
case expectations and separate resource evidence.

Reviewed executable SHA-256
c6072aa943027aab089892f6505994a1e0f8f0dfed6c5c538c81b2f7ccd22757.
Language lock file SHA-256
5997842db16afef30a576f98783454189648f240188a9dc2e5a796c8e1a1d1cc.

Case I (CP-0015-repeat-012) previously reported an empty error span at
64 in the archived report. Both native stages now select [67,68), the
semicolon at the first MNP157 diagnostic from the independent reference.
The current exact-span gate requires [67,68). All other rejected native
bounds agree with the earlier report. The earlier report is unchanged.
