# Standalone expanded SSA framing on Linux AMD64

The [MNCS image builder](frame.mncs) uses the existing [ELF header](../../../src/compiler/elf64_leaf.mncs) to emit a fixed, descriptor-only executable. Its input is the already authenticated regular file containing one compact expanded module. Its output is the complete argument for [wire](../portable/README.md). It does not parse SSA or grant authority to an input. Keep the external file and executable identity checks. For runner-enforced filesystem and digest grants or partitioned framing use the [expanded app](../expanded/README.md).

## Build and check

Use a private, empty directory for OUT. Run from the Compiler root with the absolute release CLI and Stdlib library paths. The [qualification record](../../../evidence/convergence/sprint/frame/README.md) identifies the tested tools, input and outputs.

```
"$CLI" run-app tools/construction/standframe/controls.json --no-cache \
  --library src --library "$STD" --step-budget 128000000 </dev/null
"$CLI" run-app tools/construction/standframe/app.json --no-cache \
  --library src --library "$STD" --grant-fs fs_root="$OUT" \
  --step-budget 128000000 </dev/null
sha256sum "$OUT/f"
```

Require zero exits, OK followed by LF, and the reviewed executable digest before making f executable. The controls bind the complete image to the reviewed bytes and exercise invalid syscall selection, stack-register clobbering, invalid branch targets and overflow. Rebuild and repeat the differential after any change to the source, descriptor, imported header or scalar operations, target ABI, runner or Stdlib.

## Run

Use private immutable regular files. Verify the source digest independently before execution. Use a new output path in an empty work directory, distinct from the input. The program rewinds a seekable stdin, rejects lengths outside 1 through 268,435,456 bytes and writes the page counts and data directly. It uses Linux read, write, lseek, close and exit. It performs no path lookup and requires neither a loader nor a C runtime.

```
chmod 500 "$OUT/f"
PATH=/nonexistent "$OUT/f" <"$EXPANDED" >"$WORK/framed" &&
  sha256sum "$WORK/framed"
```

Require zero exit and the independently reviewed output hash before using the result as FRAMED. On interruption, incomplete I/O, overrun or failure, discard the output including any prefix. A changed input can retain the same length. The standalone executable does no hashing. A trusted caller must enforce authorization, budgets and immutability through the handoff. Parallel invocations share no state and must have separate output files.

For a size N, write the number of groups, one count per group and one length per page as little-endian u64 values. Each group contains at most 4,096 pages of up to 4,096 bytes. A full page or group has no trailing empty entry. Output length is N plus eight times the sum of one, the page count and the group count.
