# Sequence copy verification

The shared application in `tools/verification/copy` takes over six standalone
regression drivers at Compiler 61bf8cf7f1413211497541c597c529bac160179b.
The retired family had 1,562 lines and no caller outside the family in the
tracked source tree. Its Python imports, temporary application assembly,
VM invocation, wire conversion, result comparison and evidence formatting
are absent from the new execution path. Stage-0 and the canonical VM remain
external executable dependencies. This is a native test controller, with no
claim of a native compiler or native VM implementation.

## Reproduction

Use an empty private directory WORK with copies of the ten regular files
under `tools/verification/copy/fixture` in its root. Use absolute paths for
the compiler checkout COMPILER, Stdlib library LIBRARY, Stage-0 probe PROBE
and canonical VM executable VM. Run from COMPILER.

```
mncs-gen10 run-app tools/verification/copy/app.json --no-cache --library "$LIBRARY" --grant-process probe="$PROBE" --grant-process vm="$VM" --grant-fs fs_root="$WORK" --step-budget 128000000 -- "$PROBE" "$VM" "$WORK" "$COMPILER" "$WORK/cache"
```

Use a fresh root per run. Files A through H hold live images, I through Z
and a through l hold the arguments, z holds the empty generic arguments.
The process provider must be able to start contained children. Each probe
has a 120 second deadline and a 512 KiB stdout ceiling. Each VM call has a
60 second deadline and a 64 KiB stdout ceiling. Both reject truncated
observations, missing exit status and nonzero exits. No extra CPU or memory
limit is selected. The historical measurements include GNU time RSS and CPU
data. This pass reports semantic evidence only.

## Review and results

The six JSON reports here were generated **before** retirement using each
original driver with its original SSA and transformation assertions. The
ordered identities in input 8 are those exact reviewed artifacts, including
the duplicate image for A and F from distinct source paths. The current
controller requires fresh verified compiler entries, exact artifact IDs, VM
admission and a matching execution record on every call. Changes to lowering,
obligations, provenance or the artifact format require review before changing
these pins. The controller does not independently thaw arbitrary SSA graphs.
The negative observation in tamper.json came from changing the first module
name in A from runtime_dynamic_offset_copy to runtime_dynamic_offset_kopy
without resealing the artifact. The VM rejected it with exit 1.

Inputs 0 through 7 are exact build requests. Input 9 contains literal wire
fragments and callable names. The ordered file lengths and SHA-256 of all ten
inputs are checked before any process is started. Changing the first byte of
input 8 from 7 to 8 failed with P. Output scanning is specific to these
trusted producer schemas and page bounds. It is unsuitable for general JSON
admission. The model is independent of the output pins. The application
generates argument bytes, computes checked endpoints without overflowing,
executes 29 live source oracle calls and checks all 30 canonical VM results.
It also rejects an intentionally wrong byte, a mismatched receipt and a
false success expectation against live responses. The static case retains
the independent source model used by the original driver.

| Row | Original report | Coverage |
|---|---|---|
| A | dynamic.json | three-byte span, overlapping values, short source, overflow |
| B | zero.json | empty span with dynamic endpoints including maximum u64 |
| C | constant.json | empty span with fixed nonzero endpoints |
| D | branches.json | dynamic source only |
| E | branches.json | dynamic destination only |
| F | branches.json | both dynamic, forward and reverse overlap |
| G | runtime.json | 32-byte view and 31-byte short view |
| H | static.json | 8-byte and 320-byte record fields, 300 copied bytes |

In results.txt each plus denotes a checked return and each minus a checked
runtime failure. All 16 returns and 14 failures passed. H alone uses a
302,618-byte image. The expected 328 returned bytes are checked in order
across process capture pages.

## Measured inputs

- Stdlib ad3b70085ac387d6e3eb2ab045fd172603ef7706
- Installed selector SHA-256 e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9
- Probe SHA-256 c6072aa943027aab089892f6505994a1e0f8f0dfed6c5c538c81b2f7ccd22757
- VM SHA-256 94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233
- Ordered fixture SHA-256 0f7b22324b4f910aa4a16927d3ecf95f037fada257c6ebac146d49a2dd4f6e64
