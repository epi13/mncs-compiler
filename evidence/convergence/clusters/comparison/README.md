# Byte sequence comparison pressure

The installed selector compiled Control continuation.mncs to SSA. The reconstructed checkout producer rejected even its diagnostic_window target with phase 1, error 1. A source prefix through line 62 passes. Including the loop through line 74 with a trivial continuation passes. Adding line 75 comparing the slice with a 12-byte exact local fails. Keeping select and using equal bounds passes. Reducing the view bound to 1024, changing the wrapping operators or extracting the nested select did not help. These were disposable experiments. No change to Control.

For the minimal matrix, copy the eight inputs into a fresh directory. Run the construction entry as described in ../construction/README.md with this directory's targets file. Use the **first** command only. Compare the raw replies with the z rows of compare.sha256. For the independent reference run mncs-gen10 compile a.mncs --emit ssa from that directory and likewise for each remaining letter. The .ref hashes record stdout. control.ref records the original Control comparison. The left parameter a is a byte view bounded by 16. Inputs differ only in the second type, order or predicate.

| File | Operation | Installed export | Checkout producer |
|---|---|---|---|
| a | view == exact 2 | accepts | rejects |
| b | exact 2 == view | rejects | rejects |
| c | view == view 16 | accepts | accepts |
| d | view == exact 17 | rejects | rejects |
| e | view == view 2 | accepts | rejects |
| f | view == exact 16 | accepts | rejects |
| g | byte view == u64 array | rejects | rejects |
| h | view != exact 2 | accepts | rejects |

Reference refusals emitted MNE117 and MNE119. Native refusals carried phase 1 and code 1. These are **four disagreements**, with no diagnostic parity claim even for common refusals. The selected compiler accepts the same-bound case. This isolates an operand adaptation problem independent of project size and nested control flow.

For a and f the reference emits ViewConstruct followed by ByteSequenceCompare. For e it emits ByteSequenceCompare without that construction. In decl_prove.finish_name_req the expected type can be reached by borrowing or widening. In ssa.lower_name the compatibility check passes but the value put on the stack carries the original binding type. Both ssa.verify_binary_pair and vm_emit.lower_vm_binary_pair require equal non-shift operand types. An updated producer needs a typed representation of the legal right-hand adaptation and validation through each stage. Relaxing global equality would lose b, d and g as negative controls. Do not modify the 15-input historical closure in place or qualify another producer from these historical receipts.
