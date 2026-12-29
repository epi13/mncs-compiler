# Binary64 underflow boundary

The row-index compiler emitted zero for both 3e-324 and 4e-324. At a
right shift of 64 the high word's leading bit supplies exactly half of
one subnormal unit. Any remaining nonzero bit rounds the magnitude to
one. An exact tie rounds to zero. Both results retain the sign.

The successor uses the row-index closure plus a single MNCS insertion
in the decimal lexer. This preserves the earlier construction receipts.
To rebuild, supply the pinned parent ELF, VM and standard library directory
and a fresh work directory.

```sh
python3 tools/rebuild_decimal.py --subnormal --seed "$ROW_INDEX" --vm "$VM" --std "$STD" --work "$WORK"
python3 tools/check_subnormal.py "$WORK/first/stage3.elf"
```

The first VM-admitted build produced ELF SHA-256
`7f89352986aadf453185d2645db5575d3b33c19616c2d4314073d05b0955f5fc`.
All 28 signed literal checks passed against its emitted instruction bits.
These tests cover the underflow transition and normal boundary. They
do not establish correctly rounded conversion for arbitrary long decimal
strings or support for binary32 annotations.
