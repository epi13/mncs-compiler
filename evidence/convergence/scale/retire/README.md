# Source export production retirement

The [native controllers](../../../../tools/source_export/README.md) replace tools/link_source_object.sh (31 lines) and tools/rebuild_source_export.sh (32 lines). Both commands were deleted. Relative to bf00ee3 this batch removes two tracked host files and 63 net host lines. No copy of either script is needed for execution or shallow lineage tests. Both remain recoverable at the base commit. The historical process-schema record and previous inventories are unchanged.

The former CLI took a source path and a user-chosen destination. The replacement publishes a fixed name in a fresh private workspace and returns the ELF digest. The [consumer guide](../../../../docs/NATIVE-CONSUMERS.md#relocatable-seed-fedora-x86-64) and [constructor and binary64 replays](../../../../tools/native_image/README.md) now use this contract. There were no other live in-tree invocations. Both existing historical tests now read the authenticated catalogues directly. Only their paths changed. All 133 tests selected by the Gen 10 lineage workflow passed with both scripts absent. Revision 73 of the verification inventory registers the native catalogue check, which returned OK with the cache disabled.

## Measured results

Use the [recorded hashes](outputs.sha256) and the instructions linked above. Directories o0 through o12 correspond to the thirteen successive rows of the object catalogue. The old linker ran once per object before removal. After removal the uncached native command linked all thirteen in fresh directories. Every executable compared byte for byte with its independent reference. Each receipt matched its actual ELF. Wall time ranged from 3.06 to 3.95 seconds.

| Rebuild | Translation row | Object directory | Wall seconds | Peak runner KiB |
|---|---:|---|---:|---:|
| plain | 8 | o7 | 95.63 | 127804 |
| dispatch | 4 | o3 | 99.46 | 128096 |
| exp (binary64) | 1 | o2 | 87.75 | 127832 |

These three real compressed exports exercised all flag combinations. Each generated object and each published executable matched its independently retained counterpart by direct comparison. The old compressed builder also rebuilt the binary64 adapter before removal in 72.91 seconds. A fresh end-to-end native replay with both commands absent took 75.95 seconds and returned the same executable and receipt. Timings include concurrent work. Parent RSS excludes Clang's memory. The other eleven translation rows were checked for catalogue identity only.

The unchanged tools/native_image/check_binary64.py --direct consumer used the newly reconstructed binary64 adapter and the [reviewed emitter](../../../gen10-native/binary64-magnitude.json) with SHA-256 c3be9bc1d44e740b5d4d3e18e21dc88e9cf933c5a43ecfae7d0115cd2a2c61b7. The full 90-row receipt matched the archived direct replay and the published direct_and_raw digest, including 12,641 runs and 2,675 expected traps.

## Refusals and boundaries

* Truncate files.o to 256 bytes. Exit 6, O.
* Drop the last byte of the object or translation catalogue. Exit 2, A or T respectively.
* Replace the archive with the three bytes bad, or gzip 32,819,727 zero bytes. Both returned 3, G.
* Gzip tools/source_files.c in place of the reviewed full.c. Exit 4, C.
* Repeat object admission in an occupied directory. Exit 2, A. The prior published executable still matched.
* Bind the publication grant to /usr/bin/false. The runner refused the process request with exit 3 before publication.

Each refusal left stdout empty and published no new executable. Ignore intermediate files on failure. The runner was mncs-gen10 e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9. The [external tools and C inputs](toolchain.sha256) remain dependencies. The Python consumer was used for independent qualification. The separate historical raw serializer and its frozen input checks remain unchanged. This work did not change the installed compiler, any accepted source identities or promotion state.
