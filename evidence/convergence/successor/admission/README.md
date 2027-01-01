# Independent checkout admission and rollback

The [standalone gate and probe](../../../../tools/successor_admission/README.md) use the same two explicit identities as the selected producer. A successful check reports the measured executable SHA-256. Neither route changes the installed selector. Admission checks frozen measurements and independently invokes the canonical VM on each transport. It is separate from compilation and the build controller's own VM calls.

## Measured tools

| Component | SHA-256 |
| --- | --- |
| Installed Gen 10 runner | `e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9` |
| Paged bootstrap ELF | `deadbf9a4fcff244866feed5c5508586675cc7e900cf5eddfe713dd5f8aa204e` |
| Canonical VM | `94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233` |
| GCC | `f71c9b95b020cd56378a766e7f1cbfecc9818a4e12db831579ee0d0a5d148154` |
| Rollback proof | `079722bc17f946a1e5f962c87801484ac39d33f8c311bf9ff95fef20aba0c278` |
| Rollback ELF | `c4c797ec0d32fdd62114f13703a100c4503f4b2d47be540ab8f8a0aa4a603d7d` |
| Candidate ELF | `29c7e025a3d1c86a627bff289762a2400931ba3b8c3c787df235687697a6519a` |
| Candidate proof | `61bec31d149be2c026757a212a3ce4e271699f726261086c657ad7dcc06c8229` |

## Results

With the final shared library and the application cache disabled, the candidate returned the expected digest in 10.83 s, then explicit rollback returned the parent digest in 10.95 s. The two runs admitted six transports in total. GNU time reported 111476 and 111560 KiB maximum runner RSS respectively. These are per-run observations, not an aggregate process-tree memory bound. The check dispatched the pinned VM and left installed providers untouched.

The two candidate self-produced stages matched byte-for-byte on compiler.json, stage3.c, stage3.elf and receipt.json. Stage one used the paged bootstrap producer, hence a different transport identity. It produced the same C and ELF. The accepted rollback generation is the separately retained checkout producer. The unchanged source snapshot and its own proof, transport, C and ELF grants were used on rollback.

| Negative control | Rejection |
| --- | --- |
| Parent measurements in candidate mode | C, exit 4 |
| Candidate measurements in rollback mode | R, exit 4 |
| Replace the SSA grant with vm_emit | R, exit 4 |
| Substitute the VM digest in the GCC slot | T, exit 5 |
| Change one letter of the proof schema after granting the original digest | H, exit 7 |
| Grant the first compiler transport in the second-stage slot | I, exit 8 |
| Give the VM the valid second transport in place of the first while preserving all grants | V0, exit 10 |

The source, tool, schema, transport and child-response substitutions were exercised on the rollback path before enabling the candidate. The two opposite-role tests used the completed shared library.

The in-memory probe checked both ordered bundles independently. The unsplit test exceeded the runner's 128 million step ceiling. The final test partitions indices 0–271 and 272–543 without changing that ceiling. All four invocations returned `272` and exit zero. For each bundle both roles refused all 544 shorter prefixes, the one-byte extension and all 544 individual low-bit mutations. The unchanged measurement was accepted only for its requested role.
