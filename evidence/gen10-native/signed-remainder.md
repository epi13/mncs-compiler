# Checked signed remainder at the minimum integer

The Gen-10 native C11 path can still trap for a nonzero divisor.
Keep the signed overflow obligation for remainder independently of
the divisor check until the backend contracts agree.

The row-index compiler built the following single file named
`case.mncs` with entry `mncs:0.2:function:bprobe.minmod::min_mod_neg1`.

```mncs
mncs 0.19;
module bprobe.minmod;
fn min_mod_neg1(a: i64, b: i64) -> (result: i64) {
    return a % b;
}
```

VM admission produced artifact
`sha256:48f6ff9511e97014a38a24f18a39c2fea558869ecf91db527c4a054927963ce5`.
The runtime driver emitted by C11Emitter with bootstrap compatibility
was compiled with GCC using `-O1 -std=c11` and linked with libm. Each
request contained two little-endian signed 64-bit integers.

| Dividend | Divisor | Exit | Result |
| --- | --- | --- | --- |
| 9 | 4 | 0 | 1 |
| −9223372036854775808 | −1 | 42 | int mod overflow |
| −9223372036854775808 | 0 | 42 | int mod overflow |
| −9223372036854775808 | 3 | 0 | −2 |

Both the checked scalar expression in `src/compiler/scalar_ops.mncs`
and the runtime in `src/compiler/c11_runtime.mncs` explicitly guard
the exceptional pair. The wrapping implementation returns zero for
that pair. This experiment exercises the native compiler's generated
C11 program. VM admission alone does not establish execution parity.

## VM execution comparison

Running the same artifact with the local release CLI (SHA-256
`94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233`)
returned signed 64-bit values 1, 0, no value (program failure), and −2
respectively. The second row therefore disagrees with generated C11.
Use `mncs-vm run --artifact "$ARTIFACT" --callable bprobe.minmod::min_mod_neg1 --args "$ARGS"`
with the following second-row argument file.

```json
[{"integer":{"type":{"bits":64,"signed":true},"value":-9223372036854775808}},{"integer":{"type":{"bits":64,"signed":true},"value":-1}}]
```

Separately, the MNCS scalar implementation in mncs-vm at
`ca2666682315892c5f38ec2b9f04093af2e60111`, file `src/vm/scalar.mncs`,
returns program failure 114 for this pair under operation 5. This is a
source observation. The release CLI result above is the measured behavior.
