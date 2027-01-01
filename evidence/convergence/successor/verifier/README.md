# Byte comparison verifier controls

Run in a disposable Compiler checkout after applying `bootstrap/successor/compare.patch` and verifying its closure per `bootstrap/successor/README.md`. Use the Stdlib library at revision `ad3b700` and substitute its absolute path when needed.

```sh
mncs-gen10 run-app tools/view_verifier/app.json --no-cache --library src \
  --library ../mncs-stdlib/library --step-budget 128000000
mncs-gen10 obligations src/compiler/vm_emit.mncs --library src \
  --library ../mncs-stdlib/library
```

The application calls the changed MNCS producer and verifier functions through the installed reference runner. This checks producer logic independently of the reconstructed compiler. The separate end-to-end cases exercise actual successor products.

The fixture supplies a profile header, two parameter definitions and a real instruction returned by `ssa.emit_binary`. It runs `ssa.verify_instruction` with the resulting value table. The span is synthetic and is used for range checks only. Failure emits a group letter and exits with status 1.

| Group | Check |
| --- | --- |
| A | Exact RHS produces a verified kind 21 instruction |
| B | Narrow RHS widens, identical views retain strict kind 2 |
| C | Profile 0.14 rejects widening, reversed and excess bounds fail during emission |
| D | Wrong instruction kinds, arithmetic operator, count, binding and invalid spans fail verification |
| E | Missing, trailing, self-referencing and reversed inputs fail verification |
| F | Forged element, excess exact or view bounds, and coherent non-boolean output definitions fail verification |
| G | VM expansion rejects invalid inputs, equal types, invalid bounds, result type and operator |
| H | All six predicates preserve both conversion forms, original IDs, fresh IDs, logical RHS length and exact zero, length, view and compare data flow |

## Reference obligation inventory

The installed runner SHA-256 was `e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9`.

| Source | Current PASS | UNKNOWN | FAIL | Inventory SHA-256 |
| --- | ---: | ---: | ---: | --- |
| Parent emitter | 18,207 | 3,607 | 0 | `13727a12d1ba13120ba6f87301a5e1f83f98b153f5d9b3141cd67a4fea8aacdd` |
| Corrected emitter | 18,234 | 3,615 | 0 | `382f640012016b877ff5a2313e2141f9d29aba55415bc419d3aa43c4cd14076a` |

Seven new symbolic arithmetic checks cover allocation of fresh IDs and instruction counts in `emit_view_comparison`. They retain checked arithmetic. The new kind selection in `emit_binary` uses conservative machine realization. These eight UNKNOWN obligations remain open. No proof discharge is claimed for them.

## Trace

`decl_prove.apply_bin_l` uses `decl.bin_right_expected` to supply the RHS expectation. `finish_name_req` accepts exact borrowing or a profile-permitted widening. `apply_bin_r` then records the binary operation with a boolean result. `ssa.lower_name` correctly preserves the original binding and value ID. The old `emit_binary` was the first point which required exact RHS type equality after this acceptance. Both `verify_binary_pair` and `lower_vm_binary_pair` independently require strict matching for ordinary comparisons.

For an accepted mismatch the new SSA instruction retains both original operands, the original span and the boolean result. Verification recomputes directional compatibility from those definitions. Specialization creates a fresh zero, the actual RHS length, then a whole RHS view of the LHS type. The existing strict VM binary path consumes that view. The original operands stay in their original order and neither receives a different type. Equal types continue through the existing kind 2 path.

## Observed run

The [uncached application run](run.txt) returned `OK` and status 0 after 501.96 seconds with peak RSS of 5,341,932 KiB. It exercised groups A through H using the installed reference runner. This measurement includes compilation and application startup. The full control source SHA-256 was `fa1a8f9b8d76bed0b0203c1f2cb1e0105c5abb161a2b5149c18d9518dbe53e7e`. Its own reference obligation inventory, including the application library closure, had 22,075 PASS, 4,709 UNKNOWN and zero FAIL (SHA-256 `a60c03dce795e352fce43ea687901d4221090b7248e8558e9b834984f14f557b`).
