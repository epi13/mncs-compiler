# Sealed scalar image to static AMD64

Run python3 -B tools/native_image/check.py "$FILES" "$VM_REPO" "$LANGUAGE_LIBRARY"
on Linux x86-64. The existing source compiler produces pinned MNCSVM01.
The native MNCS emitter imports the VM decoder and shared ELF leaf encoder.
It accepts one nongeneric function with two u64 inputs, a straight-line
return, up to 110 instructions and 64 slots. Only unsigned u64 constants
and supported wrapping operations are selected. An unused failure block
is permitted. The input signature is an operator obligation of the trusted
pin because bytecode does not carry complete parameter types.

The static ELF reads a single 16-byte little-endian stdin record, writes
eight bytes to stdout and exits nonzero on short I/O. The fixed host I/O
belongs to this standalone filter profile. No guest effects, dynamic
linking, compiler, assembler or external linker are needed to execute it.
The build harness still needs the source compiler and research toolchain.
Cache per verified image digest, ABI, loader and emitter revision. Emission
is pure and bounded by the fixed image buffer. No partial outputs escape
on refusal. The qualification covers 288 input pairs and refusal cases.

## Grant-free binary application

The native application profile removes JSON byte arrays and a host driver
from the image-to-executable step. Supply a trusted lowercase image digest
separately from the binary stdin stream. Both input and output must fit the
1024-byte application boundary. For larger images use the existing emit
entry. Use a fresh private output path and check the exit code before use.

```sh
mncs-gen10 run-app tools/native_image/filter.json --library src \
  --library "$VM_REPO/src" --library "$LANGUAGE_LIBRARY" \
  --step-budget 10000000 -- "$REVIEWED_PIN" < "$IMAGE" > "$NEW_ELF"
```

Exit 2 indicates an invalid argument or short header, 3 a pin mismatch,
4 a rejected image or output bound. Rejection writes no executable bytes.
Run the check.py invocation above with --application for all 288 comparisons,
foreign pin, truncated image, altered payload, checked arithmetic and short
record tests. The files compiler is used only to produce qualification inputs.
The command above uses no Python, assembler, C compiler, linker or guest
process/filesystem grants. The Gen-10 application launcher remains required.

## Single-call bounded source experiment

Run one case at a time in an isolated high-memory workspace. From the
compiler root use the current Stdlib library for the compiler lexer.

```sh
python3 -B tools/native_image/check_source.py "$VM_REPO" "$STDLIB_REPO/library" mix
```

The pure construct entry in source.mncs takes a source key (up to 256
bytes), one source unit (up to 1024 bytes), a fully qualified target
(up to 512 bytes) and an independently trusted 32-byte image pin. It
calls the project source compiler and feeds its sealed output directly
to the VM decoder and the native emitter. No compiler subprocess, process
grant, intermediate file, external assembler or linker is used by construct.
The test harness supplies arguments and verifies the resulting ELF.
Gen-10 still elaborates and runs the construction entry on research
bytecode. See pressure/0040-native-construction.md for the high memory
cost and the scope of the measured result. Only mix is qualified through
this combined path. The harness imposes a 900-second timeout.

### Staged low-memory profile

Run `python3 -B tools/native_image/check_staged.py "$FILES" "$VM_REPO" "$LANGUAGE_LIBRARY"`
with the reviewed Linux files compiler from the Gen-10 multi-consumer
bundle. The harness checks the executable digest and grants that exact
program and a fresh private workspace. The MNCS staged_source.construct
entry retains ownership through readiness, compilation, reap, bounded
image read, digest verification and native emission. Use trusted source
paths and operator-pinned callable signatures. Never grant the compiler to
untrusted callers. Use one workspace per invocation.

The four serial cases (mix, reuse, checked and wrong pin) took 27.75 s
with 564756 KiB maximum RSS reported by GNU time for the test process
tree. This excludes separate systemd worker units. Both successful ELFs
matched the existing pins and passed 144 comparisons each. The original
two-source grant retained its 2056-byte image. The staged mode depends
on a reviewed compiler executable. It does not reduce the monolithic
source entry's measured cost or establish bootstrap independence.

## Grant-free source application

On Linux AMD64, use the current Stdlib and VM checkouts and a trusted
Gen-10 application runner. Run one construction at a time with a memory
limit. From the compiler root, the following example compiles a source
unit and publishes an executable at a fresh path.

```sh
tools/native_image/construct.sh "$VM_REPO" "$STDLIB_REPO/library" \
    tests/fixtures/native_chain.mncs \
    mncs:0.2:function:mncs.compiler.live.native_chain::reuse \
    e490e726bf8176ab96605608cb89df3fbed1b91200e8a7b680613f53869c42d3 \
    ./reuse
```

The application takes source bytes on stdin (1–1024 bytes) and three
arguments, the logical basename, callable identity and reviewed image
digest. The digest binds the compiled bytecode payload. The operator
must independently approve the two-u64 input and u64 output ABI. The
application refuses a malformed pin before compilation, and rejects a
different payload or unsupported lowering before writing any ELF bytes.
The binary application output is limited to 1024 bytes. The shell script
supplies the emitter library and publishes the completed ELF through an
exclusive hard link in a trusted output directory. It leaves an existing
destination alone. No guest filesystem or process grants are requested.

This entry uses the project compiler, serializer, VM loader and native
emitter in one MNCS application. It needs no files compiler, generated
C translation unit, assembler, external linker or intermediate image.
The installed Gen-10 runner still elaborates and executes the application.
This is a bounded source compiler for the scalar profile above.

For differential qualification, run the following commands serially.
The harness checks the ELF digest before executing it, compares 144
boundary pairs and 1024 seeded full-width pairs, checks all 16 short record
lengths, and verifies refusal to replace the output.

```sh
python3 -B tools/native_image/check_source.py "$VM_REPO" "$STDLIB_REPO/library" reuse --application
python3 -B tools/native_image/check_source.py "$VM_REPO" "$STDLIB_REPO/library" reuse --application --wrong-pin
```
