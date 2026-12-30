# AArch64 setup and linking

The Linux ELF tests passed with mncs-gen10 test against src, mncs-test/native and mncs-stdlib/library. The new relocations test covers invalid symbol and slot indices, register bounds and setup operands. The object writer uses fixed tables for 15 global symbols and 16 CALL26 relocations. This is for trusted generators with explicit layout. It does not validate arbitrary code, detect every overlap or lower general SSA.

Replaying mncs-alpine apps/image/prepare.mncs, sdl.mncs and first.mncs with a million steps produced byte-identical 2048-byte outputs. The SDL object (SHA256 71db49080e5756bd039cfdf4cba3a2648d36364f65a907227ccfa3db5bf46aab) links 12 calls for window, surface, blit, update and teardown through LLD. The Alpine Pi dummy driver acknowledged five frames. The setup executable (SHA256 0eaa910e0c86bc17337e2c7602baf79e3eaac733e0229ec61290ac81ba682bb3) exited 125 as a non-root caller.
