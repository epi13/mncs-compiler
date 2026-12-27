# CP-0037 Diagnostics for equality of SSA slot lists

Open compiler diagnostics finding. The [SSA registrar tests](../tests/c11_register_tests.mncs)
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
