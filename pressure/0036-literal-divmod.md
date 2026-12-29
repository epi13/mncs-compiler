# CP-0036 Literal dividend type inference

**Compiler frontend, medium severity.** The Alpine SSH listener validates
packed IPv4 netmasks with the remainder of the address space divided by the
subnet size. Gen 10 rejects the [small reproducer](repro/alpine-divmod.mncs)
for every bare left integer in this pattern. The reference frontend emits
SSA. Naming the address space as a u64 or casting the dividend works, but
forces consumers to know which arithmetic operators infer different types.

This candidate includes division and remainder in the existing expected
type propagation for arithmetic. When the dividend is a literal, the
compiler can learn its type from the divisor. The existing continuation
preserves operand order. No changes to the parser, VM, diagnostics for
non-literal mixed types, or upstream language sources were needed.

The ordered compiler source closure changes at 04_decl_lex.mncs. Treat any
compiler built from it as a new producer. Historical Gen 9 and Gen 10
receipts, executables and admission policy remain unchanged. The change
adds a constant number of operator comparisons. It adds no state, service,
cache, cancellation point or capability.

## Local evidence

The [matrix](../evidence/alpine-divmod/matrix.json) applies each expression
to the guard and signature of the reproducer. The first five rows fail
with the pinned Gen 10 producer and run with the candidate. Both retain
the same three type rejections and divide-by-zero runtime failures. The
out-of-range literal with a u32 divisor remains an open boundary. Stage-0
emits SSA, but VM execution reports an unsupported constant. This is not
evidence of general narrow-integer parity.

The [MNCS regression](../tests/decl_literal_divmod.mncs) checks noncommutative
operands, a nested divisor, zero guards and the exact 32-bit address-space
boundary. Its [VM results](../evidence/alpine-divmod/fixtures.json) include
the [Alpine workload](../evidence/alpine-divmod/ssh_route.mncs) with the
bare dividend restored. The installed Alpine lab uses the named u64 value
for compatibility with the qualified seed.

## Reproduction

From a compiler checkout, create a detached worktree at the revision that
produced these receipts. The replay verifies generated C and ELF bytes as
well as VM artifact identities. Later C11 emitters can produce different
source for the same bytecode. Keep the qualified Gen 10 executable in
the original mncs-compiler checkout beside mncs-stdlib, mncs-vm and
mncs-language. Allow space for two full compiler artifacts.

    projects=/home/epi13/Documents/Projects
    work=$(mktemp -d /var/tmp/mncs-divmod.XXXXXXXX)
    git worktree add --detach "$work/candidate" 63aa0b4dcfcc0f5b9a69d25750754469971d8f5b
    cd "$work/candidate"
    "$projects/mncs-language/target/release/mncs" compile pressure/repro/alpine-divmod.mncs --emit ssa --output-dir "$(mktemp -d)" --quiet --omit-result
    TMPDIR="$work" python3 -B evidence/alpine-divmod/replay.py "$projects"
    cd -
    git worktree remove "$work/candidate"
    rmdir "$work"

The [replay](../evidence/alpine-divmod/replay.py) uses the qualified parent
to build the changed source closure. The resulting candidate rebuilds that
closure. Both artifacts require independent VM admission. Both C11 files
and both executables must reproduce the [recorded bytes](../evidence/alpine-divmod/convergence.json).
GCC records the input basename in the ELF symbol table. Using self.c for
the second stage produced a different binary. Both stages now use candidate.c
in separate directories. The two sealed artifacts have different producers.
This experiment does not install a compiler or establish release qualification.

For the Alpine musl lab, append `--keep /absolute/path/to/new-directory`
to the replay command. After both stages and the fixture executions pass,
the replay retains only the second stage's candidate.c and candidate.elf
in that private directory. The default remains a temporary build.

## Combined native replay

The [divmod successor](../docs/GENERATION-10.md#native-literal-division-and-remainder-cp-0036)
incorporates the CP-0041 range checks. The [recorded replay](../evidence/gen10-native/divmod-check.json)
covers the 13 historical expressions and eight signed and unsigned 32-bit
boundary cases. Of 87 VM executions, 75 returned the expected Boolean and
12 retained the expected arithmetic failure. Eight ill-typed or out-of-range
cases were rejected before artifact publication. In particular the cast
divisor case now diagnoses the exact span of 4294967296 during phase 1.
These results apply to the pinned native producer and VM on Linux.

## Direct narrow zero-divisor checks

The original Alpine guard returns false for zero before division or
remainder executes. The checkout replay additionally removes that guard
for four independent u32 and i32 probes. With the producer and VM pinned in
[checkout qualification](../evidence/gen10-native/checkout-qualification.json),
the [additional cases](../evidence/gen10-native/checkout-narrow-divmod.json)
returned 18 Booleans and four arithmetic failures. Signed divisors include
-1, -2 and the minimum i32. The remainder of 2147483647 by -2 is 1.

Run `python3 -B tools/check_divmod.py --compiler "$PARENT" --vm "$VM"` with
the qualified checkout successor and canonical VM. The last four rows
have `unguarded` set. The preceding 21 rows retain the Alpine guard.
