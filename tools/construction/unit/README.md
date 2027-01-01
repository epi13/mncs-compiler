# Construct the checkout compiler from lowered C11 groups

The [two-input controller](../chain/README.md) prepares and measures all eleven groups in place before calling this same unit verification and assembly path.

Use this application for the reviewed four-input compiler entry from the Gen 10 comparison successor. It replaces the final Python driver and translation-unit builder on this path. It requires independently lowered groups, the admitted compiler.json and proof.json. The [native group producers](../groups/README.md) supply nine of those inputs from the lowered type definitions and function bodies. Do not treat the application as an arbitrary SSA backend.

## Handoff

The group files consist of ASCII bytes without a terminal LF, except p1. Use a fresh private directory with bytewise ordering, no links and no concurrent writers. The input digest grants and process paths must measure the same immutable files used by the controller. The supervisor owns this binding. File names denote the following groups.

| File | Content |
|---|---|
| p0 | Forward declarations from the registered type set, blank line between entries |
| p1 | Individual type definitions, each ending in LF, separated with byte 30 |
| p2 | Output helper prototypes, blank line between entries |
| p3 | All function prototypes, blank line between entries, compiler entry first |
| p4 | Output helper bodies, blank line between entries |
| p5 | Lowered function bodies, blank line between functions |
| r0 through r3 | One input reader block per argument, LF between statements |
| s0 | Result printer block, LF between statements |

The reader codec's starting line numbers are 19, 55, 71 and 73. They include the preceding argument declaration and count the runtime reader section as a single logical line. The result printer starts at 85. This entry has no input helper prototypes or bodies. The first prototype supplies the C result type, symbol and four argument types. Codecs, names and bounds are fixed by the reviewed handoff. The controller never executes content from the input directory.

The driver plan and runtime sections come directly from the compiler's MNCS modules. The renderer binds the plan's argument names and invocation template. The controller streams at most 64 bytes per filesystem operation and joins the sections. There is no shell command, external concatenation utility or host C11 catalogue in this stage. The runner measures the resulting file through a separately granted digest application before GCC runs. It measures the ELF before returning the complete 202-byte receipt.

## Reproduce

Set ROOT to the Compiler checkout, LIB to the Stdlib library directory, CLI to the installed Gen 10 runner, BUILD to the completed three-stage build and WORK to a fresh group directory. Use absolute paths and a Fedora process provider with GCC at /usr/bin/gcc. In WORK run

```
"$CLI" run-app "$ROOT/tools/construction/unit/app.json" --no-cache \
  --library "$ROOT/src" --library "$LIB" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process reader="$CLI" --grant-process compiler=/usr/bin/gcc \
  --grant-sha256 inputs=p0 --grant-sha256 inputs=p1 --grant-sha256 inputs=p2 \
  --grant-sha256 inputs=p3 --grant-sha256 inputs=p4 --grant-sha256 inputs=p5 \
  --grant-sha256 inputs=r0 --grant-sha256 inputs=r1 --grant-sha256 inputs=r2 \
  --grant-sha256 inputs=r3 --grant-sha256 inputs=s0 \
  --grant-sha256 inputs="$BUILD/third/compiler.json" --grant-sha256 inputs="$BUILD/proof.json" \
  --grant-sha256 inputs=/usr/bin/gcc -- "$CLI" \
  "$ROOT/tools/construction/controller/digest.json" "$LIB" \
  <"$ROOT/evidence/convergence/successor/construction/retained.row"
```

The only extra allowed files are stage3.c and stage3.elf. A complete C file resumes at GCC. Both valid outputs take the verified warm path. Never publish partial output. An interrupted writer can leave an incomplete file. Start with a clean directory after a digest rejection. A new compiler, toolchain or section layout requires a new reviewed manifest, closure qualification and exact reference comparison.

## Differential fixture

The application above consumes upstream groups without needing an earlier C or ELF. For repeatable isolated testing only, the separate fixture application can recover the **same** groups from a previously qualified C file. Place a copy of the compared stage3.c named 0 in a separate empty directory FIXTURE. Run

```
"$CLI" run-app "$ROOT/tools/construction/unit/fixture.json" --no-cache \
  --library "$LIB" --step-budget 128000000 --grant-fs fs_root="$FIXTURE" \
  --grant-sha256 reference="$FIXTURE/0"
cp "$FIXTURE"/p? "$FIXTURE"/r? "$FIXTURE"/s0 "$WORK/"
```

This replay excludes the header, runtime templates, argument declarations, invocation and driver wrappers. It cannot establish independent source renewal. The controller also checks the entire expected group vector. See [measurements and failure controls](../../../evidence/convergence/wave/c11/README.md).
