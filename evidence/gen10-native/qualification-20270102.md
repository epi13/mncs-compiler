# Gen-10 qualification migration, 2027-01-02

Linux, installed mncs-gen10, with a user systemd session. The native
applications run from the compiler root using the commands in
bootstrap/gen10/README.md. Both passed with the backend workflow's pinned
Stdlib and with the sibling checkout.

* 6f1be3b checked ten index decisions, five retained arithmetic traps and
  twenty executions. Changing the first product multiplier to 2, changing
  the first array's final value to 18 and supplying the success input for
  the trap each failed at the expected gate (3, 4 and 5 respectively).
* fabdacb checked the two library selection modes, canonical input, a
  duplicate module, malformed arguments and exact costs of 1, 7 and 14.
  Adding wrapping addition of zero to the fast function, removing the
  conflicting fast module and reducing the request budget to 13 failed
  at gates 6, 11 and 4 respectively.

The 107 native_first_class_test obligations all exited zero with a
passed classification. Each ran with its declared sources and libraries,
the sibling Test and Stdlib libraries, a shared elaboration cache and a
128000000 step budget. Fourteen additional application checks passed
(construction, install proofs, backend resolution, pressure reproductions,
bootstrap sources and promotion readiness). Constants, file sync and both
input capture modes passed again on Linux.

The first host run exposed a retired Environment import and stale
binary64 replay inputs. After repair, the following passed from tools:

    python -B -m unittest test_c11_backend test_ecosystem_inventory test_compiler_succession test_self_rebuild
    python -B test_compiler_succession.py

The unittest run covered 199 tests. The separate succession driver ran
four checks. The replay uses a reverse delta from fabdacb to e391d69
for the checker and retired source launcher, preserving the original
receipt hashes. No historical launcher is executed. These local results
do not certify Windows or the full hosted backend matrix.

## Pinned Unix patch replay

The hosted Linux job exposed an obsolete structured-grant test argument.
The subsequent library-priority replay also exposed the host identity
digest in the fast-cache patch. With the corrected tuple and the native
Stdlib identity session restored, applying the Unix patches to a clean
Language f06513c export and building the debug CLI yielded:

* All 19 mncs-cli binary unit tests passed.
* With the build-time library moved away, the original library-priority
  checker passed against Environment fa304fc and Stdlib f04c01f. Both
  sessions missed on reversal and source revision, hit on restoration,
  and admission failed when the SHA-256 module was withheld.
* Both new applications passed on that binary with only the selected
  library available. The pressure step replay passed and the Math
  receipt matched math-surface.json byte for byte.

These tests used temporary exports and did not replace the installed CLI.
