# Successor controls, 2027-01-01

The reconstructed compiler executable measured `29c7e025a3d1c86a627bff289762a2400931ba3b8c3c787df235687697a6519a`. The independent installed CLI measured `e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9`. The canonical VM measured `94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233`. The CLI hosted the two MNCS controllers and served as reference. Only the reconstructed producer supplied the candidate programs. The existing transport packaged the programs for independent VM admission and execution.

## Comparison and Control

The native controller in [tools/view_cases](../../../../tools/view_cases/README.md) returned zero twice with identical candidate.out. Independent runs took 16.10 s and 22.23 s with peak RSS 190016 and 190112 KiB. A separate run changing the first hex digit of the expected a identity from c to f failed with Ia0 and exit 4 on the first live comparison. The input receipts are candidate.pins and comparison.sha256.

| Image | Source condition | Result |
| --- | --- | --- |
| a | bounded 16 == fixed 2 | 6/6 |
| b | fixed 2 == bounded 16 | rejected, RHS 107..108 |
| c | bounded 16 == bounded 16 | 6/6 |
| d | bounded 16 == fixed 17 | rejected, RHS 108..109 |
| e | bounded 16 == bounded 2 | 6/6 |
| f | bounded 16 == fixed 16 | 6/6 |
| g | bounded bytes == fixed u64 | rejected, RHS 106..107 |
| h | bounded 16 != fixed 2 | 6/6 |
| j | Control diagnostic_window | 4/4 |
| k | Control valid_help | 7/7 |

The four formerly divergent rows a, e, f and h now execute successfully. The unchanged continuation module passes through both entry points. All 41 positive calls matched the explicit expected result on both implementations. The three negative cases preserve the complete old native refusal and still produce MNE117 and MNE119 on the installed CLI. Their diagnostic formats differ.

## Eight additional ecosystem calls

The ecosystem controller returned zero in 24.77 s with peak RSS 201208 KiB. See expanded.pins, expanded.out and ecosystem.sha256. Historical products were checked against the identities in [the prior wire table](../../clusters/wire/producer.tsv) by source name. The independent installed CLI and historical VM supplied the separate frozen baselines in fixtures/M. The new VM products matched those return digests and the CLI reproduced its full outputs.

| Image | Function | Expected result |
| --- | --- | --- |
| 0 | equals_bool | failed assertion 811, expected 1, observed 0 |
| 2 | linked | false for two identical one-byte references |
| 3 | diagnose_projection | unbound, unhealthy, code 2, repairable, epoch and digest current |
| 4 | limits | 512 responses, 8 MiB response budget, 1 MiB metadata, zero idle index, 3500 ms burst, 8 outstanding |
| 5 | select_lane | lane 2 |
| 6 | transition | sent job becomes indeterminate, phase 7 |
| 7 | select_events | one match at index 1, 511 trailing zeros, truncated, incomplete |
| 8 | select_project | denied with source 3, refusal 3, Git available, writes disabled |

This records selected-call equivalence. Each additional ecosystem function has one tested input. These runs still use the existing host packaging path, the installed reference CLI and canonical VM.
