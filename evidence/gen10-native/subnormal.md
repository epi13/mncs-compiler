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

All three builds emitted byte-identical C and ELF files. The second and
third VM admission receipts match in full. Each executable passed all
28 encoding checks. The pinned seed loader reproduced the 15 source
hashes and the production build path admitted a function returning
`3e-324` as artifact
`sha256:ddb941732bc0898393450cf235e23f92204e0df738ec46821faa1f6377b49a50`.
Use the third executable with `--self-rebuild` and a fresh work directory
to replay construction. The parent seed, VM, native transport, host C
emitter and GCC remain dependencies of initial construction.
