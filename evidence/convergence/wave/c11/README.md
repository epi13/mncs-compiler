# Successor C11 construction · 2027-01-01

The [native controller](../../../../tools/construction/unit/README.md) assembled the 32,149,296-byte successor translation unit from eleven typed lowering groups. It used the checked-in c11_driver, c11_runtime and c11_render modules directly. The manifest binds the actual compiler.json, complete reconstruction proof and GCC. No C file or ELF existed in the fresh assembly directory.

## Independent production handoff

A private copy of fde7dd0 omitted the Python backend's _translation_unit and _emit_driver methods. Its abbreviated mncs_c11_backend.py SHA-256 was 054233569503d59e22548faa9c888e833adfe54a4b40bc927be8491d5975f9b6. The original candidate compiler.json entered decode_dag_ssa_module and C11Emitter with bootstrap_compat enabled. The existing _module_functions API returned 3,169 prototypes and bodies. The retained _render_functions helper with an empty separator produced 106 forward declarations and 893 type definitions. These existing APIs still use Python registration, traversal and the approved Gen 9 helper set, including the native statement renderer.

The first function supplied the four input types and single output type. Existing _emit_bin_reader_for_type calls with the a_0 through a_3 slots produced the independent reader blocks. The initial logical line positions were 19, 55, 71, 73 and the respective final positions were 54, 70, 72, 83. Starting _emit_json_printer at 85 with res produced the output statements and 14 helper prototypes and bodies. The entry needed no recursive input helpers. Direct interactive calls to these unchanged upstream APIs exported groups in the documented format. The handoff is manual. The default Python build still calls its own driver and translation-unit methods.

The isolated native assembly pass ran twice on these live groups. Both C files matched the reconstructed file by cmp. The sandbox-only pass had no process provider and stopped at digest invocation. The full pass used a supported Fedora process provider. A separate fixture replay in 69.71 seconds with 600,032 KiB maximum RSS recovered every pre-assembly group byte for byte from the independent retained C. That replay was a differential test only.

## Failure controls

| Change in a new directory | Exit | Observed |
|---|---:|---|
| Substitute the entire historical 830-byte plan for the 202-byte stage row | 2 | rejected before assembly |
| Supply receipt.json in place of proof.json | 3 | incorrect ordered grants |
| Truncate p5 to one byte before measuring | 3 | incorrect ordered grants |
| Rename p3 to p7 and grant it in the p3 slot | 5 | unexpected inventory |
| Retain one-byte stage3.c | 8 | no GCC invocation |
| Retain valid stage3.c and one-byte stage3.elf | 10 | no success receipt |

Every negative control produced zero stdout bytes. An early development invocation appended two extra leading LF bytes because boolean expressions eagerly evaluated a guarded write. The final path uses explicit conditional statements before effectful operations. A mismatched translation unit cannot reach GCC.

## Successful runs

| Run | Wall seconds | Peak KiB | Verified result |
|---|---:|---:|---|
| Fresh groups through C generation and GCC | 153.71 | 678804 | 32,149,296 C bytes and 3,832,544 ELF bytes |
| Existing C and ELF | 2.14 | 169440 | same 202-byte output receipt |

Both used the runner cache. Timings cover assembly or revalidation and any GCC call. They exclude upstream grouping, and process-provider children may fall outside the observed maximum RSS. Neither run counts as another full source reconstruction. [Inputs](inputs.sha256) list the ordered grants. The complete [output receipt](result.row) matches the original C and ELF SHA-256 identities. The new executable agreed with the third stage by cmp. It compiled all nine prior ecosystem requests. Every reply had ok true and error_code zero and matched the previously executed successor result byte for byte. Check the [reply digests](replies.sha256) against the z rows of the [successor review](../../successor/selected/reviewed.sha256).

This step replaces final assembly on the reviewed route. General ABI selection, module traversal, group projection, codec generation, the patched runner, file digest provider, GCC and system libraries remain dependencies. Retain the default until the upstream group stream can be supplied automatically and the broader entry profiles pass parity tests.
