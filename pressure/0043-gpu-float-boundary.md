# CP-0043 — Portable float input and driver boundary

Open, Gen 10 compiler and runtime. Compiling a 0.19 two-argument f32 add
function with tools/gen9.py and the Gen 10 stage3 ELF rejects the f32
parameter at phase 1. The analogous f64 function emits successfully.
A standalone return of 128.0 / 16.0 also exited 42 on the tested seed.
The GPU fold module uses exact casts from unsigned integers for constants.
Its reference uses f64 and a restricted fractional domain so binary32
device outputs can be compared bitwise. This cannot specify full IEEE
binary32 input, rounding, NaN, infinity, subnormal or signed-zero semantics.

Reproduce with the Platform build-map.sh fold command and a copy of
example_fold.mncs with f64 replaced by f32. Keep arbitrary f64-to-f32
narrowing excluded. The compiler needs typed binary32 admission and
backend agreement. Platform still needs a capability-bound driver interface
before it can retire the host Vulkan and EGL transports.

Run `python3 tools/check_float_input.py /path/to/stage3.elf` to compare
parameter admission with the same compiler and target. The probe exits 1
until both functions emit instructions. The [row-index replay](../evidence/gen10-native/float-input.json)
rejected the first f32 annotation at bytes [47, 50) and emitted one
instruction for f64. This checks frontend admission only. Driver behavior
and rounding require separate tests.

The gpu_ieee bit-string interface exercises both widths without changing type admission. It does not close this frontend issue.

## Opt-in binary32 successor

The [typed candidate](../evidence/gen10-native/binary32-rebuild.json)
accepts scalar f32 parameters and preserves their width through arithmetic
and comparisons. The [Linux AMD64 replay](../evidence/gen10-native/binary32.json)
passed 5,512 executions, including 1,848 expected nonfinite traps. This
finite-only subset checks intermediate results and rounds each operation.

CP-0043 remains open. For 16,777,216 + 1 the pinned VM admitted the f32
artifact and returned 0x8b000000. Round-to-nearest-even requires 0x4b800000.
The binary64 control passed. The candidate remains outside default selection.
Follow the [replay steps](../tools/native_image/README.md#experimental-binary32-source-filters)
to check both paths. Literals, general control flow in the native filter,
VM agreement and hardware execution remain unqualified.

## Conditional scalar execution

The opt-in Linux AMD64 constructor now supports nested conditional paths
with positional f32 and Boolean block arguments. The [control-flow replay](../evidence/gen10-native/binary32-flow.json)
passed 3,816 branch executions and reproduced the earlier straight-line
programs byte for byte. It rejects loops and paths exceeding the slot or
image budget. This qualifies a bounded subset of control flow only.

The [width differential](../evidence/gen10-native/binary32-ranges.json)
found disagreements on all ten selected f32 operations, including signed
zero equality and negative ordering. The same ten f64 controls passed.
The generic VM and driver portions of CP-0043 remain open.

## Signed binary32 interval proofs

The opt-in Linux AMD64 constructor now preserves negative bounds through
negation and branches. It can prove bounded multiplication from either
order of the comparisons enclosing a factor in [-1, 1]. Addition of
opposite signs and subtraction of like signs cannot overflow. The emitted
arithmetic still runs and may produce either signed zero.

The [signed replay](../evidence/gen10-native/binary32-signed.json) compared
43 programs on 460 input pairs each with the prior constructor. All 19,780
results matched, including 7,362 expected traps. Static finiteness checks
fell from 165 to 140 across these programs. The earlier arithmetic matrix
retained its result digest and 220 traps while dropping seven checks.

The pinned VM differential still disagrees on all ten binary32 cases.
The ten binary64 controls agree. These results cover the executable
identified by the [width differential](../evidence/gen10-native/binary32-ranges.json),
not the new native VM launcher. CP-0043 remains open.

## Rounded binary32 products

The Linux AMD64 constructor propagates signs through a finite product.
A square is nonnegative, including when rounding produces zero. Two
factors with magnitude at least one establish the same lower bound for
their product. One such factor preserves a nonzero multiplicand but
does not by itself make the product a safe divisor for every numerator.

The [product replay](../evidence/gen10-native/binary32-products.json)
compared 25 programs on 680 inputs each. All 17,000 results, including
4,798 traps, matched the signed constructor. Static finiteness checks
fell from 109 to 96. The 800-run arithmetic matrix retained its prior
digest and 220 traps. The [pinned VM comparison](../evidence/gen10-native/binary32-ranges.json)
again disagreed on ten binary32 cases and agreed on ten binary64
controls. CP-0043 remains open for the generic VM and GPU paths.

## Branch-local quotient bounds

The [ordered division replay](../evidence/gen10-native/binary32-orders.json)
covers strict and weak comparisons in both operand orders and branch
polarities. The Linux AMD64 constructor now tracks ordering across block
arguments. It preserves checks for possible zero divisors and does not
assume that a rounded quotient remains nonzero. The 27 programs produced
18,360 matching results including 3,916 traps. Static finiteness checks
fell from 86 to 69. The product, signed and predicate replays matched
their previous case records. The earlier pinned VM differential remains
unchanged and CP-0043 remains open for generic VM and GPU support.

## Ordered binary32 subtraction

The [native replay](../evidence/gen10-native/binary32-differences.json)
covers 28 programs and 21,980 executions. Results and 4,355 traps matched
the previous constructor. Static finiteness checks fell from 111 to 95.

On the Linux AMD64 path with gradual underflow, distinct finite binary32
values differ by at least the minimum subnormal. A strict comparison
therefore establishes a nonzero difference after subtraction succeeds.
The subtraction still checks for overflow. A weak comparison provides
only a sign, since equality admits either signed zero. Squaring a tiny
difference can round to zero, and dividing by it can overflow.

The pinned VM still disagrees on the ten binary32 probes. All ten
binary64 controls agree. CP-0043 remains open for the VM and GPU paths.

## Reusing successful binary32 operations

The [operand replay](../evidence/gen10-native/binary32-pairs.json)
checks 42 programs on 785 inputs each. All 32,970 executions matched
the preceding constructor, including 10,650 traps. Static finiteness
checks fell from 169 to 157. The separate 800-execution arithmetic
matrix retained its result digest and 220 traps with 315 checks, down
from 391.

The native constructor records the operation and both immutable operand
origins on the successful path. Swapping operands preserves finiteness
for addition, subtraction and multiplication under round-to-nearest.
Division is directional. A successful division excludes both signed zeros
as divisors, but the quotient may still round to zero. Branch siblings
retain their own facts. CP-0043 remains open for the ten pinned VM
binary32 discrepancies and GPU qualification.

### Exact narrowing in the opt-in Linux AMD64 constructor

The [literal replay](../evidence/gen10-native/binary32-literals.json)
covers 156 executions across 13 leaves, including 50 expected traps, and
seven refusals. A typed f32 literal must preserve the existing binary64
parser result exactly. The checks cover signed zero, the smallest subnormal,
the smallest normal and the largest finite value. Multiplying by 0.5 and
dividing by 2.0 need only the input check. Division by 0.5 or negative
zero retains the result check. General decimal rounding, the VM discrepancy
and GPU execution remain open.

### Literal magnitude propagation

The [power-bound replay](../evidence/gen10-native/binary32-powers.json)
compares 12 native filters with the preceding literal constructor. Static
checks fell from 24 to 18 with identical results across 168 executions,
including 60 traps. The tests distinguish an increment below the overflow
midpoint from a tie, exercise rounded intermediate products and retain
checks on zero and subnormal divisors. The VM and GPU gaps remain open.

### Branch-local magnitude proofs

The [interval replay](../evidence/gen10-native/binary32-intervals.json)
covers 12 Linux AMD64 filters. All 3,888 executions matched the prior
constructor, including 1,674 traps. Static guards fell from 38 to 30.
One-sided square bounds, branch siblings, small divisors and possible
division by zero retained checks. VM and GPU qualification remain open.

### Transitive comparisons

The [chain replay](../evidence/gen10-native/binary32-chains.json) covers
17 Linux AMD64 filters. All 6,176 executions matched the preceding
constructor, including 3,174 traps. Static guards fell from 69 to 57.
The cases exercise late bounds, reversed and false branches, strict
differences, signed-zero ties and comparisons with no implied order
between the outer operands. VM and GPU qualification remain open.
