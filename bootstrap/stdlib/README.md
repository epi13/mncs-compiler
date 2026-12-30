# Compiler bootstrap library

These seven unmodified MNCS source files come from
[epi13/mncs-stdlib at f0ddbb4](https://github.com/epi13/mncs-stdlib/tree/f0ddbb43bcc23dff97322a72ba26cca3ed5e3947/library/std).
They are covered by the [Apache License 2.0](../../LICENSE).
This is the exact input set referenced by the verified compiler and
the 40 helper receipts. It is private to bootstrap. Applications should
continue to use the standard library selected by their build.

The compiler uses text_utf8, utf8_primitives and utf8_scalar. The helper
set additionally needs byte_writer, encoding, json_emit and sha256.
The receipt checks in tools/test_self_rebuild.py reject drift in the
membership or bytes of this directory. Do not update the snapshot
independently of the compiler and transport receipts. Keep upstream
development and fixes in mncs-stdlib.

The transport runner checks every source listed in a helper receipt before
dispatch. This includes compiler dependencies and these pinned library
files. The seed reproduction test uses this directory even when
`MNCS_STDLIB_ROOT` selects a newer application library. To replay all 40
helpers with a built VM and the Gen-10 seed available, run from the root

```sh
(cd tools && python3 -B -m unittest -v test_gen9_transport.NativeTransport.test_native_tools_reproduce_seeds)
```
