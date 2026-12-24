# CP-0029: Value SSA instruction lists exceed the 1,024-item walk

## Current status

Resolved in the Gen8 Compiler working tree. This was a compiler-owned bounded
traversal defect, not an unsupported language feature.

## Original workload and failure

The Gen7 compiler refused the production Standard Library target
mncs.std.text_utf8.v1::validate_step. Its three imported source modules
included the generated unicode_case_properties helper. The helper expands
three 628-item Unicode tables into 1,889 SSA values and instructions in one
block.

Gen7 reported the function as supported but unverified: value_count was 1,889,
while the entry block contained only 1,024 instructions. The instruction-list
reversal returned after one 1,024-item pass and dropped the remaining prefix.
The function-level definition-count check then rejected the module. The
instruction summary, count, and verification walks also had smaller limits
than the already-supported 8,192-value function envelope.

## Fix

src/compiler/ssa.mncs now walks instruction lists in eight bounded chunks of
1,024 items. The change covers lowering, reversal, summaries, instruction
counts, verification, and the related loop-operation scans. Block-expression
lowering uses the same 8,192-item envelope and marks a block unsupported if
source expressions remain after the bound.

The existing 8,192-value contract remains the outer limit. Inputs above that
limit fail closed.

## Verification

The regression in
[tools/test_ssa_scoped_if_join_and_value_envelope.py](../tools/test_ssa_scoped_if_join_and_value_envelope.py)
now includes three 628-item table literals matching the production shape. It
verified all 1,889 instructions in one block with verify_function_with_flow.
The same run kept the scoped-join, 2,271-value, and four tamper-rejection checks
green.

Full measurements and reproducible Stage0 evidence are in
[evidence/gen8-ssa-instruction-envelope-20261224.json](../evidence/gen8-ssa-instruction-envelope-20261224.json).

## Remaining work

This resolves the specific Gen7 refusal and establishes the 1,889-instruction
boundary. Gen8 now verifies the Stage1-to-Stage2 fixed point and qualifies the
UTF-8 module while retaining all prior verified Gen7 modules; see the
[Gen8 report](../docs/GENERATION-8.md) and
[qualification receipt](../evidence/phase3-gen8-production-qualification-20261224.json).
