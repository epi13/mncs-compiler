# Direct graph and C11 replay

The [standalone helpers](../../../../tools/construction/portable/README.md) were compiled and admitted once using the existing bootstrap. For each of the four graphs the same executable handled a given transformation. The full run used the authenticated [expanded SSA](../../scale/graph/README.md), [native input framing](../expanded/README.md) and the checked [byte writer](../transport/README.md). The compiler graph and both lowering products matched by direct comparison. No reference type table, offsets, prior C, compiler ELF or precomputed ranges were arguments to these helpers.

## Measurements

The [file list](outputs.sha256) includes the admitted helper artifacts, intermediary drivers, projected C, helper executables, staged inputs, reference comparisons and final outputs. The four .pin files here measure only intermediate bootstrap projections. They do not designate a compiler version for installation.

| Operation | Wall seconds | Peak KiB | Output bytes |
|---|---:|---:|---:|
| Expanded SSA to paged argument, single writer | 193.03 | 3,035,520 | 182,799,826 |
| Graph production with embedded index and framing | 68.24 | 5,105,828 | 83,940,437 |
| Definitions from indexed graph | 4.51 | 535,980 | 164,626 |
| Optional standalone type table | 4.37 | 362,664 | 15,855 |
| Complete body group from indexed graph | 60.43 | 4,291,124 | 31,517,517 |
| Fresh checkout assembly, compile and link | 162.80 | 797,604 | 3,832,544 |

The graph replay used joined native input groups. The single writer independently produced identical bytes. The first wire run from the earlier bootstrap framing took 68.02 seconds and its complete output also matched. The recorded definition and table timings use that first identical graph. The integrated run repeated definitions on the second graph. Wall times include contention. RSS is per invocation. The whole-body command holds more memory than the range path.

After framing, the compiled wire, p1raw, traw and whole programs ran with PATH=/nonexistent. Wire replaced 24 separate indexing shards and external graph framing. Whole constructs its own names, embeds the checked forms catalogue, visits 128 functions per segment and emits the final p5 directly. It replaced external table exchange, fourteen range requests and joining for this checkout. The 5,791-, 4,346- and 3,934-node modules also reproduced the independently indexed arguments, definitions, tables and function bodies. The [body comparisons](../bodies/README.md) cover 3,213 functions including the compiler. The installed language checkout's separate release runner (SHA-256 e56fc3fffe388ed3cc25c758444d967fe1f0085dcfbca36b4b1ebb864f4fb1e2) framed the 854,082-byte component identically. Only the patched runner was used for full input framing.

## Alternate toolchain

The same projected helper C files compiled with Clang 22.1.8 using -std=c11 -O1 -fuse-ld=lld -rtlib=compiler-rt -unwindlib=none and -lm. On the independently single-framed input, wire, p1raw and whole produced the same graph, p1 and p5 in 51.09, 5.90 and 49.16 seconds. This comparison retained the normal system headers and C runtime. It did not require invoking GCC to compile or link those files.

The reviewed GCC chain reproduced the prior C, stage receipt and ELF exactly. Separately compiling this same 32,149,296-byte translation unit with the Clang options above and -O0 in place of -O1 took 9.44 seconds. Its 16,152,840-byte executable is distinct. Both binaries produced all nine exact [ecosystem replies](../../successor/README.md). Both also recompiled the nine-source whole-body helper request, producing the same 7,333,031-byte reply as the reference, with 138 functions, inner success true and error code zero. These checks do not authorize the alternate executable as a successor or change the GCC-specific construction manifest.

## Refusals and boundaries

* Duplicate keys and a trailing comma in expanded SSA each returned 1 from wire with empty output. The three graph consumers each returned 1 and zero bytes on the altered component root. A one-byte-short argument trapped with status 42. Writing the component body to /dev/full failed with status 1.
* The component indexer recognizes delimiters across read windows. A three-node compact test with a quoted N starting at offset 73 and a string containing braces produced offsets 10, 73, 77 and 88. Changing the root from 2 to 3 returned 6 and removed the incomplete index. An incorrect printer kind returned 4 before output.
* The first attempt to express 2,769 bytes as a single literal exceeded the bootstrap profile. The reviewed version uses 96-byte source fragments and an explicit bounded view. An independent native control checks the resulting bytes against the existing body forms.

Only trusted upstream SSA within the supported profile is covered. No full native source-to-SSA packaging adapter or new three-stage proof is claimed. Rebuilding and independently verifying helpers still uses bootstrap Python, the VM and a C toolchain. The patched runner still hosts the checkout's native framing and assembly applications. Real filesystem, memory and C runtime services remain necessary.
