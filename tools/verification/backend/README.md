# Backend policy differential

The adapter has 18 direct Python importers at Compiler 61bf8cf, including
the contract test. Additional callers reach it through another module. All
remain active. This change supplies typed operations for migrating them.

Use `mncs.compiler.backend_resolution.v1.lookup` with an empty explicit
value for a forced default, or the value of MNCS_PROBE_BACKEND for ordinary
selection. The class and backend lookup failure flags are separate because
an explicit choice does not classify an unknown suite. The metadata retains
the catalogue default, rationale and optional VM driver. In particular,
lexer and source are used by the lexer test family but have no catalogue
entry. They require an override. The selector application accepts only the
projected backend environment key and rejects ambiguous entries.

The independent Python contract in tools/test_backend_policy.py passed all
seven checks with MNCS_POLICY_BIN set to the installed mncs-gen10 selector.
expected.tsv transcribes its eight EXPECTED_POLICY rows in catalogue order.
The native application validates every field, compares default and override
behavior, rejects a duplicate, checks nine unknown names with and without
an override, and exercises the environment and exit-code boundary. It
checks the reviewed TSV digest before returning the 737 bytes. The host
contract also checks the existence of the named Python VM driver. That
filesystem check remains in the original suite.

Run from the compiler checkout with LIBRARY pointing at Stdlib's library.

```
mncs-gen10 run-app tools/verification/backend/app.json --no-cache --library src --library "$LIBRARY" --step-budget 8000000
```

The run exited zero and stdout matched expected.tsv byte for byte.
