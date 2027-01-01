# Two measured checkout toolchains

The [LLVM application](../../../../tools/construction/unit/llvm.json) has a separate entry, [ordered inputs](inputs.sha256) and [receipt](llvm.row). Both profiles use the [same assembly code](../../../../tools/construction/chain/README.md) and remeasure the eleven generated groups, the final C and the final executable. No profile fallback is allowed.

The [standalone framer](../frame/README.md) ran on the authenticated 182,443,394-byte expanded compiler. Its output fed the previously compiled [LLVM helpers](../../onward/portable/README.md) wire, p1raw and whole with PATH=/nonexistent. Direct comparisons matched the reference argument, indexed graph, definitions and complete body group. The two clean construction runs independently started from copies of the previously measured, identical p1 and p5.

| Gen 10 application runner, no cache | Wall seconds | Peak KiB | ELF bytes | Exact ecosystem replies |
|---|---:|---:|---:|---:|
| GCC 16.2.1 | 201.33 | 831,088 | 3,832,544 | 9/9 |
| Clang 22.1.8 with LLD and compiler-rt | 140.74 | 829,388 | 16,152,840 | 9/9 |

The runs overlapped and used different optimization settings. Each compiler produced the exact [previously measured executable for its toolchain](../../onward/portable/README.md) and expected 202-byte receipt. The identical C source measured 32,149,296 bytes. See [measurements](outputs.sha256) for both builds, standalone intermediates and the shared replies. The pl directory denotes LLVM and gcc denotes GCC.

The LLVM application refused the GCC receipt at exit 4 and a Clang measurement in the linker slot at exit 3. Both left just p1 and p5 and no stdout. The runner requires a writable process lifecycle gate. A read-only sandbox refused child startup. Repeat in a supported process provider with the grants in the guide.

The GNU build remains the reviewed checkout identity. The LLVM assembly path requires no GCC invocation. It still relies on the operating system, C runtime, toolchain and runner. The measurements do not cover every system library. No new self-host proof or change of default follows from these comparisons.
