# CP-0041 — Native integer literal range

Commons ID MNCS-COMPILER-EBDA960DD998. The Linux Gen-10 decimal compiler
at 7d1a587 accepted this source and returned 1844674407370955161.

```mncs
mncs 0.19; module audit.integer;
fn value() -> (r: u64) { return 18446744073709551616; }
```

The decimal accumulator flagged overflow, but lowering used the surviving
prefix. The semantic integer operation also accepted a two's-complement
payload without checking the token sign against the destination. Positive
2^63 in i64 became its minimum, -2^63 - 1 became its maximum, and -1 in
u64 became its maximum. Commons preserves the exact six-case baseline in
evidence/gen10-native-integer-20261228.json.

Require native producer rejection before artifact publication and exact VM
readback of valid extrema. Run tools/check_integer.py with --compiler and
--vm. These checks cover the native scalar widths through 64 bits. The
research backend's wider interchange contract remains a separate question.
