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
