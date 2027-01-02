# Native handoffs and release runner checks

The Compiler main branch now includes the following independently measured changes. The default compiler selection, retained GCC checkout, VM admission policy and installed Environment provider remain unchanged.

| Main commit | Result |
|---|---|
| 3b1d961 | [Standalone Linux AMD64 input framing](frame/README.md) |
| 7dfec3a | [Native archive recovery and two Python retirements](retire/README.md) |
| bd7538a | [Separate GCC and LLVM checkout construction](llvm/README.md) |
| 787442c | [Native single-source SSA export](export/README.md) |
| 444e995 | [Nine direct C11 comparisons and scalar-only group correction](direct/README.md) |
| f74fb61 and e68ea3e | [Export regression checks and input guards](export/controls.md) |

## Operating boundaries

For the selected single-source profile, start with the [export guide](../../../tools/construction/export/README.md). Supply the authenticated raw response and the original labeled source. For full checkout construction start instead with the [independently serialized compiler module](../scale/graph/README.md). Both routes can use the [standalone framer](../../../tools/construction/standframe/README.md) and [standalone lowering](../../../tools/construction/portable/README.md). Only the measured checkout's p1 and p5 are authorized by the [assembly manifests](../../../tools/construction/chain/README.md).

The inventory now covers 425 tracked host files and 146,837 lines across C, headers, PowerShell, Python, Rust and shell. The two retired Python commands covered historical artifact and corpus recovery. Their one-time archive creation modes remain available in history. The replacement still uses narrowly granted filesystem utilities, gzip and the application runner.

## Separate language release executable

The release runner digest was e56fc3fffe388ed3cc25c758444d967fe1f0085dcfbca36b4b1ebb864f4fb1e2. Measurements used uncached invocations with the same libraries, budgets and grants as their Gen 10 counterparts. The runner is a Rust executable. The standalone framer requires no runner once built.

| Release runner job | Wall seconds | Peak KiB | Comparison |
|---|---:|---:|---|
| Expanded framing | 773.82 | 3,236,036 | All 182,799,826 bytes matched both other routes |
| Assertions export | 283.29 | 806,056 | 8,461 bytes matched |
| Revised p1raw writer projection | 96.96 | 335,084 | Complete C matched |
| LLVM resume from measured groups and C | 241.97 | 485,636 | ELF and receipt matched |
| LLVM from p1 and p5 | 785.18 | 865,516 | All eleven groups, C, ELF, receipt and nine replies matched |

For the full LLVM run, use the release executable for CLI throughout the [alternate build invocation](../../../tools/construction/chain/README.md#alternate-llvm-build), including reader grants and the child executable argument. Use the same inputs as the [LLVM comparison](llvm/README.md). The private directory started with just p1 and p5. The final directory matched the Gen 10 LLVM directory recursively, the receipt matched separately, and the executable replayed all nine selected requests. The initial attempt under a read-only process gate failed before preparation. Successful runs used the local runner's supported process gate. The 300-second child deadlines still apply. Slower hosts can time out even when documents and tools match.

## Regression and remaining work

Inventory revision 76 registers standalone framing, archive custody and exporter controls and extends registration invalidation to include the raw definitions wrapper. The three new controls plus registration, bodies, transport, expanded and portable passed uncached on main. The final exporter at e68ea3e reproduced all nine files again, totaling 775,671 bytes.

* Expand the single-source importer beyond authenticated replies of at most 512 KiB. The full compiler still relies on external SSA serialization and metadata packaging.
* The release runner can now assemble this checkout with LLVM. Qualification of all nine exports on that runner remains open. The assembly controller still needs a Rust application host. The LLVM control is distinct from the retained GCC executable.
* The helper bootstrap still depends on Python, a C toolchain and independent VM admission. Preserve admission and proof checks while replacing the bootstrap. This work adds no three-stage fixed point.
