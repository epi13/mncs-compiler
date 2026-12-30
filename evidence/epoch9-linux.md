# Linux AArch64 first root

The native linux_elf bounds test passed with mncs-gen10 test, using src, mncs-test/native and mncs-stdlib/library. It rejects invalid pointers, syscall numbers, unaligned branches and out-of-image writes. Two builds of mncs-alpine apps/image/first.mncs yielded the same 2048-byte static ELF (SHA256 82fc9cfddc94f9a936dba93fb7b9431988b71496170387ccdb9bdd333519d3f7). The Pi returned 125 outside PID 1.

This is a fixed-layout emission library for trusted first-root programs. The caller controls offsets and raw words. It provides neither a general SSA backend nor a security boundary.
