# CP-0033: Imported crypto verification call type mismatch

## Observation

The Gen8 ecosystem corpus selected `mncs.crypto.sig::verify_status` from
`mncs-crypto`. Stage-0 supplied executable oracle cases, but the hosted
compiler refused the target before execution: error 3, phase 8, SSA kind 3,
observed type kind 1 and expected type kind 0. The source span
[2153, 2225) is the imported `verify(types.public_key(fixed_key), message,
types.signature(fixed_sig))` call.

## Boundary

This is a compiler refusal, not a VM trap or a behavioral parity failure.
The prior Gen7 corpus selected `take32` in this module, so the two module
results are not a same-entrypoint regression. The exact source and oracle
identities are bound by the Gen8 corpus provenance and the result is retained
in `evidence/phase3-gen8-ecosystem-expansion-20261224.json`.

The imported nominal constructor/call typing path needs a focused differential
before assigning the correction to a particular compiler phase. Preserve
fail closed behavior until the mismatch is understood.
