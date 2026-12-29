# CP-0037 Diagnostics for equality of SSA slot lists

Single-source CLI diagnostic coverage. The [SSA registrar tests](../tests/c11_register_tests.mncs)
initially compared two bounded lists of unsigned 64-bit slots directly.
The pinned Gen 10 compiler rejected both the tests and the isolated
[comparison](repro/ssa-slot-equality.mncs) with
`native vm_emit rejected input: error_code=1 fn=0 blk=0 inst=0`.
This reproduces on every build of the example. The message identifies
neither the operator nor the operand types.

Run from the compiler checkout with a fresh output path.

```sh
python3 tools/gen9.py --compiler .build/gen10/stage3.elf \
  --vm ../mncs-vm/target/release/mncs-vm \
  --target mncs:0.2:function:mncs.compiler.pressure.slot_equality::same \
  --output "$(mktemp -d)/probe.json" pressure/repro/ssa-slot-equality.mncs
```

Checking length and each slot individually works for the short test vectors.
It also makes longer expected lists tedious to maintain. The production
registrar uses byte sequence equality for identity chunks, which compiles
successfully. No production correctness failure was observed. A diagnostic
that identifies the unsupported comparison and its source location would
make similar test failures easier to isolate. This finding makes no claim
that the language requires general sequence equality.

## Single-source diagnostic evidence

Add `--source-context` to the command above to print a second stderr line
of JSON. The pinned Gen 10 stage3 reports line 5, byte column 12 (both
one-based), span `a == b`. The preceding text shows both parameters
declared as `[u64; up_to 512]`. The rejected build exits 1 without publishing.

The opt-in excerpt can contain private source. It includes up to two prior
lines plus the current line prefix (512 bytes total) and up to 256 bytes
of the span. The CLI omits it for multiple sources, invalid offsets or
a span slice that cannot decode as UTF-8. The default message is unchanged.

For this example the JSON includes a comparison object.

```json
{
  "operator": "==",
  "operands": [
    {"name": "a", "declared_type": "[u64; up_to 512]"},
    {"name": "b", "declared_type": "[u64; up_to 512]"}
  ]
}
```

The CLI reads explicit declarations from the same bounded excerpt. It
recognizes equality and inequality between named parameters returned
directly as the first statement of a function with a named Boolean result.
It omits the object for truncated expressions, intervening bindings,
missing annotations and unsupported declaration syntax. This evidence
does not establish the cause of rejection or add sequence equality.
The native emitter still lacks general expression types and a source
identity for multi-file errors.
