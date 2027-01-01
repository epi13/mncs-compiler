# Gen 10 standalone lowering qualification

The [standalone route](../../../tools/construction/portable/README.md) replaces the intermediate graph export, external indexing, type table exchange and body join used by the [range-based replay](../scale/README.md). Start with trusted, paged expanded SSA. Run wire once, verify its indexed graph, then run p1raw and whole against that graph. Each executable ran with an empty program search path and used ordinary file I/O. The upstream serialization boundary remains.

## Accepted changes

| Compiler commit | Evidence |
|---|---|
| 678a8e5 | [Registration from dictionary spellings and scalar metadata](types/README.md) |
| f1b4cc0 | [Body lowering for 3,213 functions across four graphs](bodies/README.md) |
| 5867fea | [Direct byte output and write failure checks](transport/README.md) |
| a689286 | [Single and partitioned input framing](expanded/README.md) |
| 4acfe43 | [Integrated graph, C11 groups, executable comparisons and refusals](portable/README.md) |

The checkout graph had 1,052,084 nodes. New definitions and bodies supplied p1 and p5 to the assembly chain. All eleven [group hashes](../wave/c11/inputs.sha256) matched. GCC reproduced the 3,832,544-byte stage-three ELF with SHA-256 `29c7e025a3d1c86a627bff289762a2400931ba3b8c3c787df235687697a6519a`. Clang and LLD produced a separate control executable with SHA-256 `fcb9ef5ab39d240691bc857cf93a0c4d62ecf39020d43f34b6f7da475e5c3e3a`. Both matched nine ecosystem replies and the additional 138-function compile. This replay does not establish a new three-stage fixed point.

The uncached registration, bodies, transport, expanded and portable controls passed on the integrated checkout. Inventory revision 75 adds the latter four. The separate release runner matched component framing. Full-size framing used the patched runner.

## Remaining dependencies

1. Export expanded SSA and package metadata directly from the compiler. The current run starts after external serialization and authorization. Test the direct handoff against the measured input before retiring that exporter.
2. Move full framing and checkout assembly off the patched application runner. The assembly manifest is specific to this checkout. Broaden profile and malformed-input coverage before accepting unfamiliar modules.
3. Helper bootstrap still uses Python, a C toolchain and independent canonical VM admission. GCC remains required for the reviewed executable identity. The LLVM comparison covers a separate build. Preserve admission and proof checks during succession.

The tracked host inventory remains 427 files and 146,979 lines across C, headers, PowerShell, Python, Rust and shell. No additional host source was deleted in this batch. No pin, selector, installed provider or deployment changed.
