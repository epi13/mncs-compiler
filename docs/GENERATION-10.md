# Generation 10 native compiler

See [native installer and recovery checks](../evidence/convergence/pure/README.md) for the Unix proof gate, registered rollback, roadmap projection, integrity and payload parity.

See the [native handoff and release runner checks](../evidence/convergence/sprint/README.md) for direct selected SSA export, standalone Linux framing, alternate LLVM assembly and archive recovery.

See [standalone graph and C11 lowering](../tools/construction/portable/README.md) for execution and [four-graph qualification](../evidence/convergence/onward/README.md) for the earlier registration and body comparisons.

The [full compiler DAG generation, native type and body lowering and host retirements](../evidence/convergence/scale/README.md) report documents the earlier range-based construction.

See [native fingerprinting, component DAGs and two-input C11 construction](../evidence/convergence/advance/README.md) for the earlier handoffs.

See [native sealing, packaging and host retirements](../evidence/convergence/wave/README.md) for the 9/9 result, compiler-scale envelope, C11 reproduction and remaining dependencies.

See the [directional comparison successor](../evidence/convergence/successor/README.md) for the isolated corrected producer, three-stage proof and owner review.

See the [integrated succession ledger](../evidence/convergence/integrated/README.md)
for the current local qualification, [native Test replay](../tools/qualification/README.md)
and [versioned source constructor](../tools/native_image/successor/README.md).
The pinned historical closure remains independently selectable.

Gen 10 starts with the compiler change required by three tooling consumers.
The acceptance criterion for retiring a host path is an equivalent MNCS
implementation, tests included, with observable failure behavior preserved.
A green compiler run alone cannot establish that a repository is host-free.

## Native arithmetic and bounds proofs

The [range constructor receipt](../evidence/gen10-native/constructor-ranges.json)
covers the default and opt-in Linux AMD64 builds from the same checkout
successor. The [reproduction commands](../tools/native_image/README.md#proving-unsigned-ranges-during-native-construction)
exercise checked integer operations and indexing through the standalone
constructor. The [forward branch receipt](../evidence/gen10-native/constructor-edges.json)
extends the optional unsigned proofs across branch arguments and joins.
Function entries and loop headers discard incoming bounds.
The [division and remainder receipt](../evidence/gen10-native/constructor-divisors.json)
covers index proofs after checked division, including unsigned
boundary inputs and retained zero-divisor traps.
The [native remainder replay](../evidence/gen10-native/constructor-residues.json)
checks quotient-dependent lower and upper bounds against executable results
and traps. The native emitter computes these facts directly in MNCS.

For binary64 finiteness, signed arithmetic and loop reasoning, use the
[isolated bootstrap proof checks](../bootstrap/gen10/README.md#linux-and-freebsd-installation).
These results describe the verified bootstrap CLI. The separate
[AMD64 binary64 profile](../tools/native_image/README.md#checked-binary64-filters-on-linux-amd64)
lowers f64 arithmetic, comparisons, negation, eager selection and acyclic
branches. It can prove division safe on a guarded path and retains that
proof at a join only when every predecessor establishes it. Its [qualification receipt](../evidence/gen10-native/constructor-binary64.json)
compares source transports and executed output bits. The [single-process constructor](../tools/native_image/README.md#single-process-binary64-construction) checks the same payload pins before emitting ELF. The combined integer
constructor and VM interpreter do not consume these images.

## Test digest application replay

The [Linux receipt](../evidence/gen10-native/checkout-test-digest.json) covers
the three nested Test requests, an independent Stage-0 oracle and seven calls
in a retained reference VM session. The VM runner builds offline from pinned
Git archives. A live Cargo workspace in the VM checkout is unnecessary.
The pinned commits and Cargo dependencies must be locally available.

Run the declared differential executor with the optional CLI comparison
from a compiler checkout beside Test, Stdlib, Language and VM.

```sh
MNCS_TEST_DIGEST_APP_NATIVE_CLI="$(command -v mncs-gen10)" \
  python3 tools/test_vm_test_digest_app.py
```

The CLI comparison stages Test's pinned application descriptor with just
the five source files used for the oracle. It checks public JSON against
the typed oracle result, including empty failure lists. It also checks
missing authority, an occupied destination and an invalid request. Set
`MNCS_ENV_SESSION_ARTIFACT_DIR` to a fresh existing directory to capture
the report and bounded VM artifact chunks. Without the CLI variable the
existing reference executor runs alone. Neither path verifies execution
of this application by the pure MNCS VM.

### Environment dispatch and Store readback

The digest obligation is an external integration. Use its registered
executor. An exit code of zero from `verify --only` can mean the native
suite selector excluded the external executor (`unsupported=1`,
`executed=0`). A compiler-only session can invoke the executor even if
it has no Test coherence binding. For a separate selection audit, enter
with [the scoped definition](../.mncs/digest-verification.json) inside a
registered workspace. It requests Test coherence v2 and leaves ambient
execution disabled.

From the compiler root, use a Store-backed session with verification
authority, a provisioned Stage-0 probe and the dependencies above.
Keep the local files until readback completes. Environment exposes only
the latest invocation on the binding.

```bash
set -eu
out=$(mktemp -d)
cap=mncs-compiler:verification-executor/mncs-compiler.native-test-digest-effectful-app-canonical-vm
export MNCS_TEST_DIGEST_APP_NATIVE_CLI=$(command -v mncs-gen10)
test -x "$MNCS_TEST_DIGEST_APP_NATIVE_CLI"
export MNCS_TEST_DIGEST_APP_ARTIFACT_PATH="$out/app.json"
export MNCS_TEST_DIGEST_APP_EVIDENCE_PATH="$out/proof.json"
mncs-env invoke "$SESSION" "$cap" >"$out/invocation.json"
python3 -B tools/check_digest_store.py "$SESSION" "$out/invocation.json" \
  "$out/proof.json" "$out/app.json"
```

The checker compares each Store response with the invocation reference,
binding and local bytes. It checks the VM and CLI results in the report.
It does not authenticate arbitrary local reports or replay the VM itself.
Artifact IDs can differ between checkouts when the provisioned Stage-0
revision appears in only one set of lowering references.

## Current compiler and helper reconstruction

To reconstruct the paged-index producer without any installed compiler or
helper executables, run the isolated Linux x86-64 build with the pinned VM
and qualified GCC toolchain from the repository root.

```sh
vm=$PWD/../mncs-vm/target/release/mncs-vm
work=$(mktemp -d)
bash tools/check_cold_construction.sh --paged-index "$vm" "$work/cold"
seed=$work/cold/full/self/stage3.elf
```

Run the variants sequentially on a 32 GiB host. During local qualification
two builds each reached a service memory peak of about 9.4 GB through
divmod compilation. With three builds and a range replay running together,
the kernel stopped one build for lack of memory.

When several builds must overlap on Linux, create a single private empty
file on a local filesystem and export its absolute path to each driver.
For example, before launching the builds from the same shell, run

```sh
slot_dir=$(mktemp -d)
export MNCS_BOOTSTRAP_SLOT="$slot_dir/producer"
touch "$MNCS_BOOTSTRAP_SLOT"
```

Each participating snapshot or full-image build takes an exclusive advisory lock while
the native producer runs. Leave the same file in place until every build
exits. The child inherits its read-only descriptor so terminating the driver
does not release the slot early. A busy slot has a separate wait budget equal
to the snapshot producer timeout. Full-image builds wait up to 600 seconds
for the slot and retain their unlimited producer runtime. A timeout,
missing file, final symlink or nonempty file stops the build.
Unset the variable after use.

This limits simultaneous native producers in both drivers. It does
not limit a single compiler's memory or serialize VM admission, C emission,
GCC, or direct invocations of compiler binaries. Without the variable,
builds run independently as before.

A local Linux replay launched three independent drivers with the same
Gen-9 compiler and divmod input. Sampling child RSS at 10 ms intervals
observed one native producer at a time and a peak of 8,658,628 KiB across
those children. Each wire output matched an independent unslotted run
byte for byte (SHA-256
`ed2ce70d1ecd2421fc8b481c4394b2b50750b7485540fce4484cb9aaea472b42`).
The sample excludes drivers, admission and other build processes.

The script stages the Gen-9 compiler and 23 helper archives in a fresh tree.
Gen 9 first compiles a temporary streaming digest helper. The only source
change makes the final 32-byte array conversion to a bounded view explicit.
The one-source snapshot hash covers this helper’s own admission. Its source
closure, admitted artifact, C and ELF are pinned in
`evidence/gen10-native/cold-digest.json`. Divmod rebuilds the unchanged
digest source and the temporary executable is removed before paged-index.

Gen 9 builds the schema, layout and instruction helpers from MNCS source,
in that order, before compiling divmod. Their archives are excluded. The
build uses the pinned catalogues and replays the 13 schema, 7 layout and
115 instruction responses through the rebuilt helpers. Gen 9 cannot compile
the type helper directly. To reach divmod, the build uses the 787 standard
type rows and 1,388 additional exact requests in `bootstrap/cold_type.json`.
The extension is pinned to the type helper source and only loaded for cold
construction. An unknown request stops the build. Divmod compiles the type
helper from source and the build replays all 2,175 responses through that
executable before producing paged-index. The type archive is excluded.
Divmod also builds the specialization helper from source. Before that
helper exists, only four exact Nat argument tuples are accepted, `(64,)`,
`(1024,)`, `(1024, 1024)` and `(4096, 1024)`. The build checks the suffix,
canonical bytes and decimal spellings for each tuple by calling the new
executable directly before paged-index compilation. The temporary answers
never enter the normal specialization cache.

Gen 9 builds the C11 cycle solver from source once the type helper is
available. To emit Gen 9 and divmod themselves, the backend accepts a
temporary recursive layout only for their shared 876-node nominal graph.
The digest covers every dependency and the order of all 115 finite roots.
The new solver must reproduce the complete set of 106 recursive roots
before paged-index construction. Later compilation uses live cycle analysis.

All three variants use this bootstrap through divmod. Omit `--paged-index`
to build the subnormal compiler or pass `--provider-stack` to build the
compact provider compiler. Each requires a new work directory. The driver
keeps 30 bootstrap executables in `full/helpers`. The archived decoder
is needed to read the Gen-9 compiler itself. Once divmod is running, it
compiles all 40 helpers from pinned MNCS sources into `full/renewed`.
Each build passes VM admission and uses live C11 lowering. The
[divmod receipt](../evidence/gen10-native/divmod-transport.json) records
the distinct VM artifacts and the same C and ELF digests as the paged-index
renewal. The qualification script compares the complete receipt.

Both subsequent compiler stages reopen only the 40 verified executables
in `full/renewed`. A missing or stale helper stops construction before the
successor runs. For the two binary64 variants the script copies the 11
required helpers from this rebuilt set into `fresh/.build/gen9` for the
wire checks and range constructor. The first compiler still needs its
Gen-9 artifact, 23 helper archives, the VM and a host C toolchain.

The paged-index path overlays the nominal table and two SSA readers,
then builds paged-index twice. The divmod-produced and self-produced VM
artifacts have distinct pinned identities. The emitted C and ELF must be
byte-identical across those builds. The complete three-stage receipt is
`evidence/gen10-native/cold-paged-index.json`. Use `"$seed"` in place of
`.build/gen10/paged-index.elf` in the commands below. No compiler is
installed automatically. This still depends on archived bootstrap inputs.

To replay all four catalogues with the same run’s compiler and helpers:

```sh
python3 -B -s tools/rebuild_artifact_tables.py "$seed" "$vm" \
  "$work/cold/full/helpers" "$work/recovered"
```

The additional cold type rows can also be regenerated without the extension
file. Supply a verified Gen-9 compiler, the standard type catalogue and the
29 helpers other than the digest executable from a completed build. This
command rebuilds the temporary digest, schema, layout and instruction
helpers, observes their type requests and those of the admitted divmod
artifact, and writes the extension only if its digest matches.

```sh
python3 -B -s tools/rebuild_artifact_tables.py --cold-types \
  "$work/cold/full/gen9.elf" "$vm" "$work/cold/full/helpers" "$work/extra"
cmp "$work/extra/cold_type.json" bootstrap/cold_type.json
```

The paged-index parent can compile the current checkout without Git history.
Use a qualified Linux x86-64 host, its matching GCC toolchain and the VM
identified by the paged-index receipt. Both output directories must be new.

```sh
seed=$PWD/.build/gen10/paged-index.elf
vm=$PWD/../mncs-vm/target/release/mncs-vm
std=$PWD/../mncs-stdlib/library/std
work=$(mktemp -d)
python3 -B tools/rebuild_decimal.py --transport --seed "$seed" --vm "$vm" \
  --std "$std" --work "$work/helpers"
python3 -B tools/rebuild_decimal.py --checkout --seed "$seed" --vm "$vm" \
  --std "$std" --work "$work/compiler"
```

The transport command rebuilds the helper set from the source hashes in
each receipt. The running tool set packages the new artifacts. The VM must
admit each artifact and the generated C and ELF must independently match
their pinned hashes, including the three helpers that normally bootstrap
from compressed C. Only a completed run writes the top-level proof.
The output is separate from the installed tools. To exercise the renewed
set, copy its ELF files into an empty `.build/gen9` in a fresh source export.

The [renewal proof](../evidence/gen10-native/transport-renewal.json) covers
40 helpers. With the checkout successor, the
[renewal check](../tools/check_transport_renewal.sh) exercises three source
exports. All three must reproduce the pinned checkout transport receipt and
identical executable bytes for every tool.

```sh
tools/check_transport_renewal.sh "$PWD/.build/gen10/checkout.elf" \
  "$vm" "$std" "$work/transport-check"
```

The first export has no installed helpers. It starts with 25 compressed
VM artifacts and three compressed C files. The decoder, renderer and
codec visitor are required to emit their own C, so the cold installer
checks their C and ELF digests directly. Their archived VM artifacts
remain independent regression inputs. The historical compiler installer
still verifies its VM archive.

The second export starts with 28 of the first run's executables, no
compressed archives, and only five bootstrap tables (backend policy,
binding, flow, runtime and scalar operations). It uses live native
lowering even for a helper emitting itself. The 11 ordering and C11
bootstrap tables used by the cold path are absent. Both runs construct
specialization and cycle analysis before their first consumers. Renewed
tools are scoped to this run and checked against their ELF pins before
use. A changed child fails renewal without falling back to the parent.

The third export starts with 11 verified helper executables and bootstrap
tables. It first builds the scheduler and then the digest helper. For these
two compilations only, the MNCS project reader hashes each nonempty
canonical byte sequence as one source, bounded at 1 MiB. Above that
limit the build fails. The rebuilt digest helper streams all later hashes,
including those for the larger integer emitter. This removes the need
for a parent digest executable. Seven checked C11 tables include the
additional requests needed to render the digest helper before the other
emitters exist.

The temporary builds also need nominal schema selections. The pinned
[bootstrap catalogue](../bootstrap/artifact_schema.json) holds 13 exact
request and response pairs. The builder rejects unknown requests, compiles
and admits the schema helper, disables the catalogue and checks every
answer against the rebuilt executable. A mismatch stops the build before
it can produce any final helper. This replaces a 30,056-byte executable
with 7,116 bytes of checked data. The archive-based cold route retains
its original inputs.

For artifact layouts, the [layout catalogue](../bootstrap/artifact_layout.json)
covers seven requests. These templates are only available during priming.
They bypass the live layout cache, so a cached value cannot mask a missing
request or retain a temporary template. The newly built layout executable
must reproduce all seven byte strings before renewal can continue.
The 3,511-byte catalogue replaces a 38,344-byte parent executable.

Paged-index helper builds use 787 [type encodings](../bootstrap/artifact_type.json)
and 115 [instruction plans](../bootstrap/artifact_instruction.json).
Each row stores the wire fields and the corresponding MNCS result.
For types, the request is the header followed by both type descriptors.
The reply keeps the exact ASCII fragment, source slot, result slot and
copy count. Instruction requests carry an empty capability and preserve
every routing field. The builder rejects an unknown request or duplicate
key. These lookups bypass the live caches and end when priming exits.

Before final renewal, both admitted MNCS executables must reproduce every
recorded answer, including its successful status. These catalogues total
132,513 bytes and replace 188,096 bytes of parent executables. They remain
trusted bootstrap inputs. A change to a pinned helper or its requests
requires renewed evidence from the corresponding MNCS implementation.

The builder primes 11 C11 emitters in total and retains admitted SSA until
it has rebuilt the decoder. It then regenerates all 40 tools with
the normal backend. Each executable and the complete receipt must match
the cold run. The producer ELF and the VM remain prerequisites.

### Compiler output memory

The snapshot driver reads native UTF-8 output directly into text. The JSON
object hook builds linked sequences in reverse order as each tail completes.
VM packaging reads them in source order through `flist`. Only the private
packaging path shares empty constructors and small value records within a
single request. The public `decode` hook still exposes individual nodes.

On Linux the Gen-9 compiler produced 140,188,404 bytes for the divmod
closure (31,596 blocks and 84,756 instructions). In separate Python
processes the former decoder peaked at 977,484 KiB RSS and the packed
decoder at 534,620 KiB. These measurements cover decoding alone. Native
producer memory and the VM admission process are separate.

During DAG construction the driver regenerates comparison keys from
completed child representatives for each native page of up to 4,096
nodes. Spill buckets store packed ordinals. Keys over 16 MiB still use
the separate chunk reduction path. Regeneration trades CPU for memory.
On the same divmod build, Linux driver peak RSS (Python
`resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` after `gen9.build`
in a fresh process) fell from 2,939,388 to 2,296,576 KiB. This excludes
child processes. The admitted 79,896,620-byte artifact was identical.

To compare both paths using a cold build from the preceding section,
run the following from the compiler root.

```sh
PYTHONPATH=tools python3 -B - "$work/cold/full" "$work/request" <<'PY'
from pathlib import Path
import sys, bootstrap_gen9, bootstrap_gen10, gen9
full, request = map(Path, sys.argv[1:])
_, sources, parent, _, _ = bootstrap_gen10.inputs()
with bootstrap_gen9.use_transport(full / "renewed"):
    request.write_bytes(gen9.project_bytes(sources, parent["target"]))
PY
"$work/cold/full/gen9.elf" "$work/request" "$work/response"
for mode in original compact; do
  PYTHONPATH=tools python3 -B - "$mode" "$work/response" <<'PY'
import json, resource, sys, gen9
from pathlib import Path
path = Path(sys.argv[2])
wire = (gen9.read_wire(path) if sys.argv[1] == "compact" else
        json.loads(path.read_bytes(), object_hook=gen9.decode)["value"])
print(sys.argv[1], resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
      wire["block_count"], wire["instruction_count"])
PY
done
```

### Binary64 helper renewal

The subnormal and provider-stack producers emit four additional exact
byte-array constructions of lengths 64, 128, 224 and 256. Their renewal
loads [four extra type rows](../bootstrap/provider_type.json) and replays
all 791 type answers through the rebuilt helper. The parent set stays at
11 executables. To recover the extension from either binary64 cold build,
point `cold` at the directory passed to `check_cold_construction.sh`. The
recovery uses 15 verified helpers and the base type and instruction catalogues.

```sh
python3 -B -s tools/rebuild_artifact_tables.py --provider-types \
  "$cold/full/self/stage3.elf" "$vm" "$cold/full/helpers" "$work/provider-types"
cmp "$work/provider-types/provider_type.json" bootstrap/provider_type.json
```

### Recover the four artifact catalogues

Run the recovery command in a fresh process with the paged-index compiler,
its pinned VM and a directory of verified helper executables. Recovery
uses the 11 ordinary parents plus `artifact_schema.elf`, `artifact_layout.elf`,
`artifact_type.elf` and `artifact_instruction.elf`. A complete renewed
helper directory also works. Only those 15 executables are selected.

```sh
python3 -B -s tools/rebuild_artifact_tables.py .build/gen10/paged-index.elf \
  "$vm" "$work/helpers" "$work/recovered"
```

The output directory must be new. The four corresponding JSON files can
be absent from `bootstrap/`. Keep the remaining C11 tables, source files
and receipts. The command observes live MNCS calls while compiling and
admitting the temporary helpers, then replays each request against the
newly built executables. It checks the exact serialized bytes of all four
catalogues against the same pins as the normal builder before creating
the directory. It never updates pins or installs the files.

A clean export without helper archives or an installed helper cache
reproduced 13 schema selections, 7 layouts, 787 type encodings and 115
instruction plans. The ordinary 11-parent build still requires the four
catalogues. When the additional executables are unavailable, the
following alternative builds the recovery helpers in a private temporary
directory from checked repository archives. It requires the same pinned
compiler and VM. The four catalogue files may be absent.

```sh
python3 -B -s tools/rebuild_artifact_tables.py --from-archives \
  .build/gen10/paged-index.elf "$vm" "$work/recovered"
```

Choose one recovery input. Combining a parent directory with
`--from-archives` is an error. Neither route changes the checkout.

### Replay the paged-index source compiler

Use an absolute path for the empty output directory and a directory of 40 verified helpers.
The builder checks each tool against its ELF receipt and disables archive
fallback when `--transport` is supplied.

```sh
python3 -B tools/build_full_image.py --compiler .build/gen10/paged-index.elf \
  --stdlib bootstrap/stdlib --vm "$vm" --transport "$work/helpers" \
  --sources --raw --export-c "$out/full.c" --output "$out/compiler" > "$out/build.json"
cmp "$out/build.json" evidence/gen10-native/paged-source-image.json
root=$PWD
mkdir -m700 "$out/raw-work"
cp tests/fixtures/native_chain.mncs "$out/raw-work/00"
(cd "$out/raw-work" && mncs-gen10 run-app "$root/tools/raw_source/app.json" --no-cache \
  --library "$root/src" --library "$root/../mncs-stdlib/library" --step-budget 128000000 \
  --grant-fs fs_root=. --grant-process process_capability="$out/compiler" \
  --grant-process link_file=/usr/bin/ln --grant-sha256 producer="$out/compiler" -- \
  "$out/compiler" 92d6bfb29e3a3cf99253d543ed9bfca0b23c9d8c506ddad0ce3e10ca91602935 vm \
  mncs:0.2:function:mncs.compiler.live.native_chain::reuse native_chain.mncs)
echo "b7706016b7087841d6b0ebcf3b463110c9ba021521d58a31a18156b50680e62d  $out/raw-work/image" | sha256sum -c -
```

To start with the 11 parent helpers alone, use the following alternative
in a fresh output directory. The staging step takes an existing verified
helper set as input. Only the files it selects need to cross into the
build environment. An already staged directory works directly.

```sh
PYTHONPATH=tools python3 -B -s - "$work/helpers" "$work/parents" <<'PYTHON'
from pathlib import Path
import sys
from build_cold_ranges import stage_helpers
stage_helpers(Path(sys.argv[1]), Path(sys.argv[2]))
PYTHON
python3 -B -s tools/build_full_image.py --compiler .build/gen10/paged-index.elf \
  --stdlib bootstrap/stdlib --vm "$vm" --source-parents "$work/parents" \
  --sources --raw --export-c "$out/full.c" --output "$out/compiler" > "$out/build.json"
cmp "$out/build.json" evidence/gen10-native/paged-source-image.json
```

`--source-parents` and `--transport` are mutually exclusive. The former
requires a pinned VM even for SSA-only checks. It verifies the parent
compiler and the 11 selected helpers. It primes 11 emitters and five artifact
helpers, then rebuilds all 40 helpers from source with
the compiler's bootstrap standard library.
Renewal progress goes to stderr. The builder checks the regenerated ELF
hashes before constructing the requested image and removes the private
helper directory on normal return or exception. It does not consult the
installed helper directory or compressed helper archives. The pinned
compiler, initial helpers, bootstrap tables, VM and host C toolchain
remain build inputs.

### Build an image without installed helpers

With the four catalogues present, select `--archive-parents` in place of
`--source-parents DIR` or `--transport DIR`. Use a fresh output directory.

```sh
python3 -B -s tools/build_full_image.py --compiler .build/gen10/paged-index.elf \
  --stdlib bootstrap/stdlib --vm "$vm" --archive-parents --sources --raw \
  --export-c "$out/full.c" --output "$out/compiler" > "$out/build.json"
cmp "$out/build.json" evidence/gen10-native/paged-source-image.json
```

The private archive build uses 20 VM artifacts and three compressed C
inputs. These cover the 11 source parents, 11 C11 emitters and decoder.
For the decoder, renderer and codec visitor the input is the compressed
C file. The other inputs are compressed VM artifacts. The five archives
for digest, schema, layout, type and instruction helpers are unnecessary
for this image route. Table recovery from archives additionally consumes
the last four of those five.

All recursive helper builds use the same temporary directory. Each archive
is checked before rendering and the generated C and ELF must match their
receipts. The 11 selected helpers then enter the normal source renewal
path. Neither private archive mode uses the installed helper cache, even
if an archive is missing or corrupt. Both still require the pinned
producer, VM, C toolchain and bootstrap data.

### Source compiler memory measurement

The paged-index parent emitted 145,405,299 JSON bytes for 32,546 blocks
and 90,154 instructions. The full-image driver now packs linked sequences
while keeping identifier and long-text buffers as immutable bytes.
Parameter liveness filters the packed sequence in reverse storage order,
applying the mask in source order to both block parameters and edge arguments.

On Linux, separate Python processes decoding the same wire file with
`json.loads(wire.read_bytes(), object_hook=build_full_image.decode_image_record)["value"]`
and `gen9.read_wire(wire, decode_record=build_full_image.decode_image_record)`
peaked at 915,020 and 456,148 KiB RSS respectively. These figures cover
decoding only. The parent still emits the full JSON response and peaked
at 6,781,248 KiB RSS in this run.

The checkout command freezes three standard modules, eleven current
compiler modules and the bootstrap entry in the order of the pinned
parent ABI. It does not splice historical source text. The first child
compiles the second, which compiles the third. Admission runs independently
at each generation. The first and second C and ELF hashes must agree.
The last two receipts must agree in full, including artifact identity
and producer. A child stays local to this run and is never automatically
registered as a trusted seed.

The [three-generation receipt](../evidence/gen10-native/checkout-rebuild.json)
pins the current successor. Only this exact executable can be installed as
`.build/gen10/checkout.elf`. With `MNCS_COMPILER_GENERATION=10`, discovery
selects it before the paged-index parent and builds its own scanners.
A missing or changed input fails qualification. To reproduce the successor,
use `--self-rebuild` with that executable and a fresh output directory.
The [two-pass receipt](../evidence/gen10-native/checkout-self-rebuild.json)
was produced from the b02b1dd driver in an export without Git metadata,
bootstrap archives or earlier compiler executables. It contained the checkout
executable and 40 renewed helpers. Both passes matched the third generation
byte for byte for compiler JSON, C and ELF. Together they took 10m39.21s
with peak RSS 6,555,772 KiB. This tests an installed compiler with external
VM, standard library and system tools. It still requires an initial seed.

```sh
python3 -B tools/rebuild_decimal.py --self-rebuild \
  --seed "$PWD/.build/gen10/checkout.elf" --vm "$vm" --std "$std" \
  --work "$work/replay"
cmp "$work/replay/proof.json" evidence/gen10-native/checkout-self-rebuild.json
```

The same seed can renew the helpers with `--transport`. The
[qualification report](../evidence/gen10-native/checkout-qualification.json)
records the renewed artifacts, compiler constructor SSA, integer readback,
binary64 literals and three original VM scalar tests.

Both modes still require an existing native tool set or its bootstrap
archives, Python packaging and orchestration, the VM and a C11 compiler.
They do not establish cold reconstruction from MNCS source alone.

## Rebuild and use

The [Alpine division and remainder candidate](../pressure/0036-literal-divmod.md)
has a different compiler source closure. Run the historical commands below
from an unmodified checkout at `13561732c19ee790e486b551a501d69a8c5692f1`.
For candidate verification use the isolated replay in the linked note.

From the Compiler checkout on the qualified host, use a fresh work directory.
The [receipt](../evidence/gen10-native/receipt.json) pins the parent ELF,
ordered sources, compiler revision, VM, GCC and both outputs.

```bash
set -eu
tools/bootstrap.sh
python3 tools/rebuild_gen9.py --gen10 --seed .build/gen9/stage3.elf \
    --std ../mncs-stdlib/library/std --vm ../mncs-vm/target/release/mncs-vm \
    --work .build/reproduce-gen10
mkdir -p .build/gen10
install -m 755 .build/reproduce-gen10/second/stage3.elf .build/gen10/stage3.elf
export MNCS_COMPILER_CHECKOUT="$PWD" MNCS_COMPILER_GENERATION=10
../mncs-test/bin/mncs-test gen9 tests/gen10_nested_rows.mncs tests/gen10_byte_comparison.mncs \
    tests/gen10_repeat.mncs tests/gen10_bounded_views.mncs
../mncs-test/bin/mncs-test gen9 --dependency ../mncs-stdlib/library/core/bytes.mncs \
    --dependency ../mncs-stdlib/library/std/byte_cursor.mncs \
    --dependency ../mncs-stdlib/library/std/decimal.mncs tests/gen10_view_consumers.mncs
../mncs-test/bin/mncs-test gen9 ../mncs-data/pressure/nested_rows.mncs \
    ../mncs-cli/pressure/context.mncs ../mncs-test/pressures/nested_identity_views.mncs
```

The runner keeps its existing command name. The environment variable selects
the compiler for the planner, declarations and folds. Discovery uses the
pinned Gen 9 scanner. Unset the variable to reproduce the baseline. For one
standalone build pass `--compiler .build/gen10/stage3.elf` to `tools/gen9.py`.
The separate Gen 9 provider stays pinned to its qualified executable.

Gen 9 builds the first compiler. That compiler builds the second from the
same ordered inputs. Both artifacts must pass canonical VM admission and
match their respective hashes. Producer revision changes the sealed artifact
identity. Both builds must emit identical C11 and ELF bytes. A change to the
source closure, producer or published binary requires requalification.

## Shared failure

The emitter recognized nested scalar types but restricted constructors,
repetition and specialized literals to flat sequences. Record and finite
rows also needed schema indexing, reachability and projection. Nested values
now preserve both bounds and the leaf identity through the VM wire. Only
the outer bound can widen on borrow. Invalid row types, missing schemas,
a third nesting level and out-of-range bounds remain rejected.

| Consumer | Gen 9 pressure | Gen 10 result |
| --- | --- | --- |
| Data P-DATA-009 | Exact rows in a record | Grid passes. All 50 tests pass with StoredRow and again with direct Cell rows. |
| CLI P-CLI-009 | ApplicationContext.argv | Context passes. All 54 parser and dispatcher tests and four entry tests pass. |
| Test P-018 | Nested identity views | Identity fixture, four provider and three selection cases pass. Across 11 suites 74 pass and one is intentionally skipped. |

The [prior validation record](../evidence/gen10-native/consumers-62105e5.json) lists checkout
revisions, commands, source and artifact identities and VM totals. The
[compiler regressions](../tests/gen10_nested_rows.mncs) cover finite repeats,
record indexing, ragged views, Nat specialization and exact-to-view returns.
[Negative checks](../tests/vm_emit_nested_seq_suite.mncs) cover row length,
bound kind, outer narrowing and invalid indices or element types.

## Process output pages

Test needs a 4096-byte page for compiler output. The Gen 10 emitter accepts
concrete repeat lengths through 4096. Above 256 it encodes one operand
and a repeat count. The artifact adapter validates that count against the
sequence width and expands it before canonical VM admission. The
[page tests](../tests/gen10_repeat.mncs) cover the first compact run,
a short view, a full view and an exact page. The emitter suite checks
oversize and invalid view lengths.

## Byte sequence comparisons

Selection tests compare long UTF-8 identities under a fixed instruction budget.
Profile 0.19 admits equality and ordering for matching byte sequences.
VM opcode 30 compares the live bytes in unsigned lexicographic order. A
shorter equal prefix sorts first. The operation does not normalize text.
Earlier profiles and sequences of other element types remain ineligible.
This support covers VM emission and execution. Scalar and WASM lowering
do not implement this operation.

The [regressions](../tests/gen10_byte_comparison.mncs) exercise all six
predicates, empty slices, embedded zeros and the high bit. See the
[consumer runs](../evidence/gen10-native/consumers.json) for the current build.

## Bounded views and profile limits

The [view tests](../tests/gen10_bounded_views.mncs) cover the two
[stdlib probes](https://github.com/epi13/mncs-stdlib/tree/ee07504b8cb0ca4b116e96cf62cd4103c3a07f7d/pressures).
Gen 10 already emitted the live element count for literals. Slicing an
exact generic array now converts its bound to the view encoding of the
same Nat parameter. This also works when the source length is the second
parameter and the slice is empty.

The proof pass checks concrete traversal bounds. VM emission checks the
specialized sequence capacity against the defining module's profile.
A profile 0.19 caller can traverse its own 4096-byte page, while a call to
the profile 0.13 cursor is limited to 1024 even for a short live view.
The [stdlib tests](../tests/gen10_view_consumers.mncs) use the updated
cursor and decimal parser from stdlib `ee07504`.

Compile the two targets in [the boundary fixture](../tests/fixtures/gen10_view_limits.mncs)
separately. Gen 10 selects the reachable functions for each entry point.
The first target must produce a VM-admitted artifact. The second must fail
at the sequence guard with error code 7, leaving no output artifact.

```sh
set -eu
work=$(mktemp -d)
compile_limit() {
    python3 tools/gen9.py --compiler .build/gen10/stage3.elf \
        --vm ../mncs-vm/target/release/mncs-vm \
        --target "mncs:0.2:function:tests.compiler.view_limits::$1" \
        --output "$work/$1.json" ../mncs-stdlib/library/std/byte_cursor.mncs \
        tests/fixtures/gen10_view_limits.mncs
}
compile_limit at_limit
if compile_limit over_limit 2>"$work/rejection.log"; then exit 1; fi
grep -F 'native vm_emit rejected input: error_code=7 ' "$work/rejection.log"
test ! -e "$work/over_limit.json"
```

The [previous consumer results](../evidence/gen10-native/consumers-b2e30b7.json)
and [updated results](../evidence/gen10-native/consumers-3f08d3b.json) identify the
executables and input sources. These checks establish bounded execution.
They do not settle outstanding formal proof obligations.

## Inventory and recall

Gen 10 restores the enclosing lexical scope at conditional joins inside
iteration bodies and after loop exits. Only the loop header keeps the
iteration bindings. A branch-local byte can now be used for a comparison
without becoming an extra value carried into the next iteration.

A slice or indexed byte view can widen to a compatible bounded view in a
call or record field. Widening preserves the live length and requires
matching element types. Constructor checks read the language profile using
the full source length, independently of the number of fields.

The [iteration and projection regressions](../tests/gen10_iteration_join.mncs)
and [consumer runs](../evidence/gen10-native/consumers.json) cover the
compiler changes, inventory filtering and verification recall.

## Remaining conversion work

* Data and CLI have no tracked host implementations or test scripts. Data
  still uses StoredRow for Gen 9 compatibility. The [earlier direct-layout run](../evidence/gen10-native/consumers-66f91bf.json) used
  temporary copies of table, ops and image with StoredRow replaced by
  [Cell; 4], row wrappers removed and row projections used directly.
  Data P-DATA-010 remains a VM cost issue. The two generated CSV batches
  use 107452 and 107504 steps. Keep the 200000-step default and all eight
  indices. A single batch needs a new cost measurement before adoption.
* Test still has Python tools, compatibility tests and launchers. The native
  capture application handles one-shot output through 4 MiB per stream
  with explicit timeout and truncation flags. P-001 and P-006 still need
  process lifecycle control and retained VM session transport. Replace discovery, manifest and
  artifact I/O, isolation, Store checks and evidence transport with native
  interfaces before removing compatibility tests.
* Compiler still has Python transport, sealing, C11 generation, bootstrap
  and verification tools, plus Rust and shell sources. A native build
  interface must preserve source hashes, test spans, callable signatures,
  VM admission and artifact identity. No new host test runner is required.
* This result concerns VM emission. The separate Commons WASM report
  MNCS-COMPILER-F124E232DEB3, source-level language requests such as
  literal syntax, enum equality and generic inference, and the external
  application-build obligation have no closure evidence here.

## Atlas structured reads and ordered records

The [Alpine run](../evidence/gen10-native/atlas.json) used the Gen 10 ELF
in the rebuild receipt under gcompat. The compiler accepts a two-argument
`structured_read` returning a nominal record with a single matching
authorization. VM emission resolves the capability against the declaring
function. The artifact packager carries that name into the HostCall, effect
and capability metadata. Adding a capability to the runtime cannot repair
an undeclared operation. Missing declarations and duplicate effects were
rejected before emission.

To replay the grouping tests with the environment above, use mncs-stdlib
bb5b11a or a compatible byte cursor.

```bash
../mncs-test/bin/mncs-test gen9 --dependency ../mncs-stdlib/library/std/byte_cursor.mncs tests/gen10_atlas.mncs
python3 tools/gen9.py --compiler .build/gen10/stage3.elf \
  --vm ../mncs-vm/target/release/mncs-vm \
  --target mncs:0.2:function:mncs.compiler.fixtures.structured::read \
  --output .build/structured-read.vm tests/fixtures/gen10_structured_read.mncs
```

The VM fixture read a typed Item with count 42. The VM denied an unbound
input and the bound provider refused both a different path and a different
schema. Inspect the returned outcome even when the VM exits successfully.
Both real Atlas input functions compiled and passed VM admission. Atlas
uses the Language CLI structured provider to decode the original owner
JSON. The VM file provider consumes typed execution values. This evidence
does not extend to arbitrary JSON decoding, writes or process execution.

## Experimental file effects, 2026-12-27

The [candidate receipt](../evidence/gen10-native/file-effects-20261227.json)
identifies an experimental compiler built from the Gen 10 source order with
the current compiler sources. The pinned Gen 10 seed still rejects the four
new operations with VM emission error 5. Keep the seed and its promotion
receipt unchanged. Rebuilding requires the updated artifact_type transport
seed in this revision. Its source, artifact, C and ELF hashes are bound by
the [codec receipt](../evidence/gen9-native-20261225/artifact_type.json).

The emitter retains the declared capability name and operation slot on
opcode 31. It checks arity against the declaration table, rechecks unique
authorization in the current function, and requires a u64 result for the
four new operations. The codec independently validates the operation,
capability count, operand count and result shape. Cache identity depends
on both the compiler and codec closures. No provider is selected at compile
time. The C11 backend still refuses all five HostCalls.

| Fixture and entry | Candidate VM evidence |
| --- | --- |
| gen10_structured_write.mncs, publish | Exact path and schema v1 created a typed Item with count 42. Missing grant, wrong path and repeated creation failed. |
| gen10_structured_read.mncs, read | A fresh VM invocation read the same Item from disk. |
| gen10_fs_create.mncs, create | Denied without fs_root. The recorded request retained name a and bytes 41 00 42. |
| gen10_fs_inventory.mncs, count and generation | Both zero-argument calls reached capability denial with the directory binding. |

Compile fixtures as separate projects. The read and write fixtures deliberately
share the nominal record identity. For the writer pass one absolute output
path as a sequence of byte values. Bind output to the existing VM
mncs.vm.structured-file-provider/1 with an existing read endpoint and a
distinct absent write endpoint at that path, schema v1. For the reader
bind input to a fresh provider with the created file as its read endpoint
and another absent write endpoint. Pass the absolute path and schema v1 as
two byte sequences. Check the outcome, returned value and effect record.
A zero exit code alone also occurs on capability denial.

The execution witness uses the pinned VM executable with its historical
Rust build origin. It does not qualify the converted VM source, direct
MNCSVM01 execution, or general filesystem access. The existing VM file
provider handles typed values only. The three fs operations have admission
and denial evidence only.

### Remaining Platform boundary

At Platform 88eb5e0, fs_durable_create ran through the Language research
bytecode runner with a private fs_root. Five effects wrote 41 00 42,
synchronized once and verified readback. Both native compilers reject the
whole module with error 1. The isolated [entry name](../pressure/repro/fs_entry_name_at.mncs)
and [byte read](../pressure/repro/fs_read_bytes_at.mncs) examples also fail
with error 1 before VM instruction emission. The Language frontend emits
SSA for both. fs_sync_at and fs_entry_size_at reach error 5 separately.
Doc regeneration, Doctor repair and journal recovery therefore remain
unqualified on the candidate. Keep Commons MNCS-LANG-270D33E72EA5 and
MNCS-LANG-6EADB5B43079 open for their broader requirements.

### Self-rebuild witness

The pinned parent built the candidate in 329.44 seconds. The candidate then
compiled the same ordered sources in a complete 318.69-second rebuild.
Both VM artifacts were admitted with distinct producer identities. With
the same candidate2.c basename and GCC -std=c11 -O1 on Fedora x86-64,
both C files and both executables matched byte for byte. These single
runs used different producers and concurrent workloads. They establish
reproduction, not a performance improvement. Python transport, artifact
packaging, C11 emission and GCC remain construction dependencies.

## Bounded filesystem views and guarded calls, 2026-12-27

This [experimental continuation](../evidence/gen10-native/fs-views-20261227.json)
supersedes the failure observations above. The previous candidate reproduced
both failures before instruction selection. Neither intrinsic had a call
slot. Declaration proof, SSA and artifact encoding now preserve a bounded
64-byte view and unsigned 64-bit indices, offsets and lengths. The name
requires fs_list and content requires fs_read. The mutation signatures
also distinguish scalar indices from byte sequences. No grammar change
or new Platform operation was required.

A second failure surfaced when linking the real consumers. The VM emitter
rejected calls with effects even after declaration coverage succeeded.
The single-grant path now preserves the callee requirement in Call.
Missing transitive authorization fails compilation. A missing runtime
grant fails before entering the helper, even if it would return early.
Multiple grants remain unsupported. C11 policy refuses both a guarded
call and a direct HostCall until the backend can mediate them.

| Surface | Observed result |
| --- | --- |
| Experimental compiler and pinned VM CLI | All 14 raw filesystem operations admitted. Each denied without a grant and executed against a fixed test provider. The structured provider rejects these operations. |
| Typed files | Separate processes wrote and recovered count 42. Wrong paths and repeat publication failed without replacing data. |
| Platform 88eb5e0 | All seven effectful durable targets and five Doc, Doctor and store targets admitted. Empty replacement returned status 4 after one fixed generation observation. No real indexed mutation on this path. |
| Application entry | MCP initialize returned JSON-RPC success. Malformed MCP and LSP inputs returned exit 2. LSP returned a 73-byte framed error. Mutation and workspace read stopped at the ungranted durable call. |
| Research runtime only | Projection preserved README, Doctor restored health 0, journal recovery distinguished two complete records from one plus 15 trailing bytes. Process timeout, cancellation, executable denial and Test receipt passed. |
| Process consumers | All three candidate targets stop in std.process.run at phase 12, bytes [4795,4806). |
| Pure C11 and VM | Decimal conversion now selects a signed exponent before conversion to u64. Five f64 samples matched bitwise. Calls and records at 16, 17 and 32 returned the last value on both paths. |

The ApplicationContext stores up to 1024 bytes in a single stdin value. These runs
do not establish a resident stream. Next bind the indexed provider on the
artifact runner with the existing grant, budget and observation contract.
Replay replacement and restart recovery before claiming durability.
Coordinate streaming reads, writes, cancellation and EOF with Platform
before running multi-message sessions. Direct x86-64 emission and a
mediated native call ABI remain open. No second backend was introduced.

The rebuild used the existing ordered compiler snapshot, Python packaging
and C11 emission, and GCC -std=c11 -O1 with the same candidate.c basename.
The receipt reports elapsed seconds per phase excluding initial producer
wait, and separate process high-water marks in KiB. Packaging dominated
elapsed time. Native compiler emission had the largest memory peak.
The observations are single runs. The frozen compiler seed remains unchanged.

## Indexed provider and native construction, 2026-12-27

The [qualification record](../evidence/gen10-native/indexed-20261227.json)
extends the bounded view work. The compiler and its policy probes remain
experimental. The checked-in [binding](../src/compiler/indexed_binding.mncs)
is a pure operation router. Its caller must verify the artifact, the full
ordered capability identities, the local capability and canonical root.
For each request the caller looks up an explicit operation grant and
passes its name, the requested operation, arity and byte-view mask. The
policy uses the compiler's lexer slots and returns zero on refusal. It
runs as an admitted artifact with an empty capability environment. The
adapter also checks the Language effect kind and operand types. Only
the existing Language filesystem implementation performs I/O.

The Fedora replay uses the archived VM provider interface and a private
test adapter. The production native VM has no new provider installed.
The adapter is bound to trusted test artifacts in isolated directories.
The VM records requests, outcomes, provider identities and usage, but
replaces provider notes with a generic marker. Full OS provenance and
concurrent adversarial mutation remain outside this evidence.

* All 14 distinct raw operations completed on real files. Negative cases
  cover missing operation, zero effect budget, wrong artifact, traversal,
  duplicate creation, occupied staging name and a symlink read.
* Doc replaced a stale projection and preserved README. Doctor changed
  health from 2 to 0, verified again in another process. Both verified
  readback and two barriers. A 32-byte journal recovered two records.
  Truncation to 31 bytes gave status 3, one record and 15 trailing bytes.
  This tests restart and partial input, without a power-loss guarantee.
* A retained VM session served four MCP inputs including a real state
  mutation. The unmodified Platform LSP success reply declared 97 bytes
  and wrote 98. A private patch fixes the count and validates the incoming
  length. The [frame fixture](../tests/fixtures/compiler/stream_frames.mncs)
  handled all 80 incomplete prefixes, coalescing, early cancellation,
  malformed lengths and EOF. A separate retained application session
  answered three fragmented or coalesced inputs with workspace reads.
  The harness still transports bytes over VM JSONL. There is no native
  resident editor transport or in-flight request cancellation here.

### Construction experiments

The native instruction planner now selects the binding count and checks
the identifier for opcode 13 directly. The transport no longer models a
guarded call as opcode 31. The artifact type seed occupies 4,003,128
uncompressed bytes. Its bounded verification limit is now 4 MiB and
the digest check remains mandatory.

The [ELF64 probe](../src/compiler/elf64_leaf.mncs) consumes the existing
scalar catalogue's opcode, operation, intent and width. It emits one
relocation-free SysV leaf per object. The VM produced six 592-byte
relocatable objects without a C compiler or assembler. GNU ld linked
them into test libraries. Each operation passed the Cartesian product
of 16 operands including 0, 1, the high bit and the maximum u64. Nine
unsupported combinations returned no bytes. This is a construction
probe. General SSA selection, allocation, branches, relocation, linking,
runtime metadata and capability invocation remain open.

### Process lowering and verification

Slots 32 through 36 cover run, start, observe, cancel and reap under the
existing process_run effect. The source and SSA checks distinguish request,
handle, observation, start result, ordinary result and paged capture.
Long nominal references compare the full module and record name. Inline
identities require the record prefix and schema delimiter. Provider-side
schema validation is still required.

The six standard entry points, Platform run_one_arg, start_cancel_reap
and run_discovered_suite all passed admission. The three Platform entries
refused missing grants. C11 refused all nine. Seven invalid sources were
rejected, including a foreign module and swapped handle and request roles.
The run_one_arg artifact produced the correct stdout and exit 0 through
a separate one-shot adapter to the existing research runtime. Its grant
was restricted to /usr/bin/echo. A different executable failed. No
lifecycle or Test execution through this adapter is claimed. Those need
session-owned handles and separate filesystem and executable bindings.

The new compiler reproduced 40 previously successful target wires and
three new qualification inputs. Platform consumers were repackaged with
the new producer and rerun. The native binding itself and the isolated
14-operation matrix used the prior producer. Windows checks verified
the seed sizes and digests, projected operation sets and the Python Call
transport with mocked planner and encoder boundaries. Live provider
and ELF execution were qualified only on Fedora.

## Native VM binding and direct executables, 2026-12-27

The [session qualification record](../evidence/gen10-native/session-20261227.json)
continues bc577ac and checkpoint chk_c5c19a7ce6818d76. VM b0e48f7 adds
a digest-pinned indexed execution entry to its native MNCS CLI module.
The [image emitter](../src/compiler/indexed_image.mncs) takes one recognized
filesystem observation name, scalar arity and local capability ID. It emits
152 bytes of MNCSVM01 with a single HostCall and a SHA-256 payload digest.
The callable ID is the compiler slot plus one. The owner independently
selects a trusted digest, operation set and root. Altering the image or the
pin caused zero filesystem observations. The image emitter refuses writes.

Platform fs_durable_create used the previously compiled wire and a private
projection into the same loader. This preserved all three functions and
the 64-body comparison loop, with one additional header activation for
exit. A literal entry wrapper supplied z and BB. The VM observed generation,
create, sync, readback and generation. A second process using the directly
emitted read image returned byte 66 at offset 1. This establishes restart
readback. Power-loss behavior and general wire conversion remain open.
See VM evidence/gen10-indexed-session.json for 14 operation coverage,
failure controls and the scoped Fedora process transaction. Lifecycle
HostCalls still need general record and handle decoding. The native VM
source runs under the research toolchain. C11 effect refusals remain.

The [frame fixture](../tests/fixtures/compiler/stream_frames.mncs) now
returns a frame and the unconsumed suffix, with explicit overflow, EOF
and cancellation handling. A separate private OS-pipe study used the prior
framer, corrected Platform LSP artifact and two retained runner sessions.
It answered four requests before stdin closed in each of three runs.
The Python bridge still owns the pipes. Native transport and cancellation
during execution remain open.

The [AMD64 emitter](../src/compiler/elf64_leaf.mncs) now builds static
Linux executables for the six existing wrapping leaves with immediate
u64 operands. Each 216-byte image contains one RX segment and an RW stack
declaration. Linux ran the images without a C compiler, assembler, dynamic
loader or linker in their construction path. The status checks observe
only the low byte. This is separate from the general compiler closure,
which still uses Python packaging, C11 and GCC. No promotion occurred.

## Full Platform closures and resident I/O

See [native consumer images](NATIVE-CONSUMERS.md) and the
[qualification record](../evidence/gen10-native/consumers-20261227.json).
The native serializer supersedes the private wire converter for the four
qualified closures. The resident stdio entry runs compiled handlers in
process. The canonical seed and general C11 effect policy are unchanged.

### Durable consumers and raw output

The [native image guide](NATIVE-CONSUMERS.md) describes compact instruction
rows and offline reconstruction with Clang. The original four closures
retain their bytes. Three additional unmodified Platform closures now
execute under the native VM, including a replacement with two sync
barriers and journal recovery after restart. The [qualification record](../evidence/gen10-native/journal-20261227.json)
distinguishes snapshot replay, translation-unit reconstruction and parent
reconstruction. Gen-10 remains experimental.

### Direct source entry and process supervision

The [source-file entry](NATIVE-CONSUMERS.md#native-compilation-from-source-files)
moves fingerprinting and snapshot construction into the image compiler.
The direct source checks cover seven Platform closures, chunked binary
input, and two different representations of concurrent process control.
The unsplit pair exercises high SSA IDs in a short closure. Compact layout
is retried when wide serialization fails. The same representability
checks apply to both attempts, with narrower immediates in compact mode.
See [the measured build and live results](../evidence/gen10-native/supervision-20261227.json).

### Direct unsigned shifts

The ELF64 construction probe also emits wrapping u64 shl and shr
(catalogue operations 9 and 10). The x86-64 CL count is masked to six
bits as required by the VM wrapping intent. The only additional scratch
register is caller-saved RCX. Checked, signed and narrower shifts remain
outside this profile. On Linux x86-64 run python3 tools/test_elf_shifts.py
to exercise 512 full-width linked calls and six independently emitted
static executables. The latter expose only the low exit byte.

## Scalar control flow and internal calls, 2026-12-27

The experimental [native image emitter](../tools/native_image/README.md)
now constructs Linux AMD64 filters with metered iteration, checked u64
addition and direct calls to later helpers. The compiler emits a separate
frame per helper. The power case calls a helper six times from a loop and
fits the binary application boundary at 1,014 bytes.

The [qualification record](../evidence/gen10-native/scalar-control-20261227.json)
pins the source image and ELF for each of 12 cases. Each of the typed,
binary application and supervised staged paths passed 14,016 input pairs
and 192 short-input checks. These suites use the pinned files compiler.
The separate direct fold test runs through the installed Gen-10 application
runner and bypasses the files compiler. These measurements do not establish
compiler self-construction or authorize promotion.

### Native decimal literals (MNCS-COMPILER-89053DBC555F)

The historical Gen-10 stage3 eagerly casts both signed exponent branches to
u64. The corrected compiler selects the signed magnitude before conversion.
Rebuild the archived closure with just this correction using the pinned
Gen-9 seed, VM, standard library, Git history and GCC from the receipts.
Run from the compiler root with sibling VM, Test and stdlib checkouts.

```sh
set -e
vm=../mncs-vm/target/release/mncs-vm
python3 tools/rebuild_decimal.py --seed .build/gen9/stage3.elf --vm "$vm" \
  --std ../mncs-stdlib/library/std --work .build/decimal-replay
cmp .build/decimal-replay/proof.json evidence/gen10-native/decimal-rebuild.json
python3 tools/check_decimal.py --compiler .build/decimal-replay/second/stage3.elf \
  --vm "$vm" --projects ..
mkdir -p .build/gen10
install -m755 .build/decimal-replay/second/stage3.elf .build/gen10/decimal.elf
```

Use a fresh work directory for each replay. With MNCS_COMPILER_GENERATION=10
discovery uses decimal.elf when installed without integer.elf. Explicit stage3.elf callers
still get the historical binary. The check requires the VM scalar suite with direct floating-point literals
and a signed minimum written as -9223372036854775808. It compiles all three
checked-in scalar tests unchanged and checks exact bits for nine examples. This qualifies that
workload only. The rebuild still uses the Python C emitter and GCC.

### Native integer boundaries (CP-0041)

The integer successor includes the decimal correction. Its archived source
closure also includes the parser guards and integer typing functions from
the compiler checkout. Follow the same prerequisites as the decimal replay.

```sh
set -e
vm=../mncs-vm/target/release/mncs-vm
python3 tools/rebuild_decimal.py --integer --seed .build/gen9/stage3.elf \
  --vm "$vm" --std ../mncs-stdlib/library/std --work .build/integer-replay
cmp .build/integer-replay/proof.json evidence/gen10-native/integer-rebuild.json
exe=.build/integer-replay/second/stage3.elf
python3 tools/check_integer.py --compiler "$exe" --vm "$vm"
python3 tools/check_decimal.py --compiler "$exe" --vm "$vm" --projects ..
mkdir -p .build/gen10
install -m755 "$exe" .build/gen10/integer.elf
```

Before the divmod successor, Gen-10 discovery preferred integer.elf, then decimal.elf, then stage3.elf.
An installed successor must match its pinned digest and fixed-point receipt.
The earlier executables remain available for explicit replay.

The integer check covers extrema and adjacent invalid values for signed
and unsigned 8/16/32/64-bit destinations, oversized decimal tokens, typed
locals, arithmetic operands, negative zero and wrapping subtraction. A
rejected case must fail in the producer and leave no artifact. Accepted
values must survive VM admission and execution with the exact width, sign
and value. An unconstrained literal defaults to i64 before an explicit
cast. Use a typed u64 binding for values above i64::MAX. These checks do
not qualify a 128-bit interchange format.

### Native literal division and remainder (CP-0036)

The Linux divmod successor retains both the decimal and integer fixes.
Only the lexer module changes from the integer closure. The rebuild takes
the MNCS `is_threaded` definition from the current compiler source, including
the dividend inference rule. It still uses the pinned Gen 9 parent, VM,
transport, C11 emitter and GCC. The second stage reproduces the first
stage's C and ELF bytes. This does not establish seed independence.

From the compiler root with the pinned parent and VM available, run

```bash
set -eu
vm=../mncs-vm/target/release/mncs-vm
python3 tools/rebuild_decimal.py --divmod --seed .build/gen9/stage3.elf \
  --vm "$vm" --std ../mncs-stdlib/library/std --work .build/divmod-replay
cmp .build/divmod-replay/proof.json evidence/gen10-native/divmod-rebuild.json
exe=.build/divmod-replay/second/stage3.elf
python3 tools/check_divmod.py --compiler "$exe" --vm "$vm" > .build/divmod-report.json
cmp .build/divmod-report.json evidence/gen10-native/divmod-check.json
python3 tools/check_integer.py --compiler "$exe" --vm "$vm"
python3 tools/check_decimal.py --compiler "$exe" --vm "$vm" --projects ..
install -m755 "$exe" .build/gen10/divmod.elf
```

For generation 10 discovery, divmod.elf takes priority over integer.elf,
decimal.elf and the historical stage3.elf. A rejected installed producer
does not trigger an older compiler retry. The discovery scanner retains
its own Gen 9 identity.

### Rebuild from the installed Gen-10 compiler

On the qualified Linux x86-64 host, the divmod producer can reconstruct
its own archived MNCS source set without a Gen-9 compiler executable or
compressed Gen-9 compiler artifact. The historical receipt still binds
the ancestry and the entry point. Keep the qualified Gen-10 binary, the
pinned VM, Stdlib and compiler Git history available. The bootstrap
transport still uses its archived MNCS helper artifacts, Python and GCC.

Run one reconstruction at a time. The following limit applies to each
process individually. It does not cap total memory across processes.

```bash
set -eu
work=.build/divmod-self
vm=../mncs-vm/target/release/mncs-vm
(
  ulimit -v 12058624
  /usr/bin/time -v python3 tools/rebuild_decimal.py --self-rebuild \
    --seed .build/gen10/divmod.elf --vm "$vm" \
    --std ../mncs-stdlib/library/std --work "$work"
)
cmp "$work/proof.json" evidence/gen10-native/divmod-self-rebuild.json
for file in compiler.json stage3.c stage3.elf; do
  cmp "$work/first/$file" "$work/second/$file"
done
cmp .build/gen10/divmod.elf "$work/second/stage3.elf"
python3 tools/check_divmod.py --compiler "$work/second/stage3.elf" --vm "$vm"
python3 tools/test_self_rebuild.py
```

Use a new work directory for each attempt. An interrupted run may leave
intermediate files. Only a completed proof binds both stages. Each stage
requires independent VM admission and must match the recorded self-produced
artifact and the pinned C and ELF digests. The second stage executes the
first stage's binary. A different compiler, VM, ordered source closure,
artifact, C translation unit or ELF fails the replay. The original
`--divmod` route remains available to construct the initial Gen-10 binary.

Local qualification used a clean worktree with the Gen-9 compiler artifact
withheld and no Gen-9 compiler executable. At an 8 GiB address-space limit
the compiler exited 42 before producing the first artifact (8,381,912 KiB
peak RSS). At 11.5 GiB per process the run completed in 594.22 seconds
with 8,654,528 KiB peak RSS reported by GNU time. The second attempt
could reuse transport helpers materialized during the first attempt.
Both stages matched the previously admitted self-produced artifact
byte for byte. The second executable reproduced the 87 VM cases and
eight compile-time refusals in the Alpine replay. The lineage workflow
checks receipt consistency and rejection paths without running GCC or
the full native reconstruction.

### Paged nominal index

The Linux x86-64 paged-index successor changes only the declaration module
and its SSA readers in the qualified divmod source set. The bucket remains
`start % 64`. The immutable table stores eight rows of eight buckets. Each
insertion replaces one row and its directory entry and prepends the item
to the previous collision list. Neither the input table nor any other
bucket changes. A full rebuild invalidates the previous producer identity.

To construct the successor from the older installed binary, use the
original parent's memory allowance. Keep the same VM, Stdlib, compiler
history, transport helpers and GCC as the divmod build.

```bash
set -eu
vm=../mncs-vm/target/release/mncs-vm
std=../mncs-stdlib/library/std
work=.build/paged-index-replay
(
  ulimit -v 12058624
  python3 tools/rebuild_decimal.py --paged-index --seed .build/gen10/divmod.elf \
    --vm "$vm" --std "$std" --work "$work"
)
cmp "$work/proof.json" evidence/gen10-native/paged-index-rebuild.json
exe="$work/second/stage3.elf"
(
  ulimit -v 8388608
  /usr/bin/time -v python3 tools/rebuild_decimal.py --self-rebuild \
    --seed "$exe" --vm "$vm" --std "$std" --work "$work/self"
)
cmp "$work/self/proof.json" evidence/gen10-native/paged-index-self-rebuild.json
for file in compiler.json stage3.c stage3.elf; do
  cmp "$work/self/first/$file" "$work/self/second/$file"
done
python3 tools/check_divmod.py --compiler "$exe" --vm "$vm"
python3 tools/check_integer.py --compiler "$exe" --vm "$vm"
python3 tools/check_decimal.py --compiler "$exe" --vm "$vm" --projects ..
install -m755 "$exe" .build/gen10/paged-index.elf
```

Generation 10 discovery prefers the installed paged-index.elf, then
divmod.elf and the previous producers in the order documented above.
An invalid installed successor fails closed. The memory limit applies
per process. First construction still invokes the older producer.

The [memory measurements](../evidence/gen10-native/paged-index-memory.json)
use the same input bytes for both compilers. At 8 GiB the parent exited 42
with an arena allocation failure. At 11.5 GiB it produced the same wire
bytes as the paged compiler did under 8 GiB. The complete paged self-rebuild
peaked at 6,561,864 KiB RSS. Both stages used the archived transport helpers
and host build dependencies. Neither required a Gen-9 compiler executable
or its compressed compiler artifact.

For a direct comparison, create the request from the pinned closure in the
compiler root after setting the variables above. Each invocation must use
a separate output. A failure may leave a trap diagnostic at that path.

```bash
PYTHONPATH=tools python3 - "$exe" "$vm" "$std" "$work/input" <<'PY'
import sys
from pathlib import Path
import gen9, rebuild_decimal
exe, vm, std, request = map(Path, sys.argv[1:])
_, sources, stage = rebuild_decimal.self_inputs(exe, vm, std)
request.write_bytes(gen9.project_bytes(sources, stage["target"]))
PY
(ulimit -v 12058624; /usr/bin/time -v .build/gen10/divmod.elf "$work/input" "$work/parent.wire")
(ulimit -v 8388608; /usr/bin/time -v "$exe" "$work/input" "$work/paged.wire")
cmp "$work/parent.wire" "$work/paged.wire"
```

### Commons selection sites on x86-64 Linux

With Commons at `f45cd8e`, the patched CLI at `$MNCS`, LLVM assembler and
disassembler, Clang 22.1.8 and GNU objdump 2.46.1, run from the compiler root

```sh
work=$(mktemp -d)
source=../MNCS-Commons/src/mncs_commons/mesh/mncs/commons/pressure/lifecycle.mncs
"$MNCS" compile "$source" --target mncs-llvm-ir --emit ssa,backend --output-dir "$work" --quiet
python3 tools/check_selection_object.py "$work" > "$work/report.json"
cmp "$work/report.json" evidence/gen10-native/commons-llvm-selections.json
```

The checker starts with independently checked LLVM selections. It compiles
the same IR twice through Clang stdin at -O0 for the host target, then swaps
each pair of select candidates separately. Each mutation must change exactly
one byte in the entire object and reverse a distinct conditional move in the
expected function. The contiguous loads, comparison, conditional move and
store are checked in disassembly. A different code layout requires review.

This evidence covers three sequences in the identified relocatable ELF.
It does not describe a linked binary, optimized builds, other targets,
constant-time execution or whole-function control flow. It grants no
source-level promise and does not change the exact iteration cost verdicts.

### Store P2-004 publication qualification

On Linux, run `python3 tools/check_store_publication.py /path/to/mncs /path/to/mncs-platform/src`
with the patched CLI and Platform 13425a6. The MNCS fixture receives a single
private filesystem root. One writer creates two binary chunks, distinguishes
retries from conflicting bytes and atomically replaces an eight-byte head.
The driver checks bytes, effect order, directory sync receipts, cold retry
and preservation of a foreign chunk even when its prefix matches.

The Unix Gen-10 distribution adds the Profile 0.19 intrinsic
`fs_try_create_file(name: [byte; up_to 64], content: [byte; up_to 64]) -> u64`.
Declare `capability fs_root` and `effect fs_write authorized_by fs_root`.
Grant a trusted, stable directory via `--grant-fs fs_root=/absolute/root`.
The operation accepts one nonempty component and writes through the exclusive
open handle. No existing entry is opened. Its result is a status, never an index.

| Code | Meaning |
| --- | --- |
| 0 | Created and written. Durability requires a separate sync. |
| 1 | Name occupied. No assertion about type or content. |
| 2 | OS permission denied at open. |
| 3 | Unsupported operation. |
| 4 | Open failed or the bounded inventory was full. |
| 5 | Creation may have left incomplete or unverified state. Inspect before retry. |
| 6 | Intent only. No creation attempted. |

Invalid arguments, missing authority and inaccessible initial snapshots still
fail closed. The original `fs_create_file` retains its index and trap contract.
The collision test races eight creators. The publication path serializes
writers across listing, type and exact byte comparison, sync and rename.
Even a matching retry syncs the chunk before publishing the head because an
interrupted writer may have missed that barrier. This probe does not establish
general non-trapping mutation, truncate or recovery semantics.

### Named durable file mutations on Unix

The patched Profile 0.19 CLI accepts the following intrinsics with
`capability fs_root` and `effect fs_write authorized_by fs_root`.
Supply a stable, trusted directory with `--grant-fs fs_root=/absolute/root`.

```text
fs_try_write_at(name: [byte; up_to 64], expected: u64, offset: u64, data: [byte; up_to 64]) -> u64
fs_try_truncate(name: [byte; up_to 64], expected: u64, size: u64) -> u64
fs_try_delete(name: [byte; up_to 64], expected: u64) -> u64
```

Each name is one byte-exact component. The caller must serialize all
namespace and file writers from verification through the operation and any
recovery. Check content or identity under that lock before relying on a
binding. The expected byte length cannot detect a same-size replacement.
Deletion uses a pathname under this writer model. No protection against
an uncooperative writer swapping a binding is claimed.

Positioned writes may extend from an offset at or before EOF. Truncate
only shrinks or preserves length. A successful write or truncate syncs
the open file and then the grant directory. Delete syncs the directory.
No operation makes a multi-call update atomic. Continue to use staged
replacement for publication.

| Result | Meaning |
| --- | --- |
| 0 | Mutation and required barriers completed |
| 1 | Absent |
| 2 | Permission denied before mutation |
| 3 | Unsupported |
| 4 | Other failure before mutation |
| 5 | State uncertain after a mutation attempt, barrier failure or failed post-state observation |
| 6 | Intent recorded without performing I/O on the target |
| 7 | Length mismatch or changed binding detected on open |
| 8 | Nonregular file or shared hard link |
| 9 | Disallowed growth or offset |

After 5, inspect the actual state under the writer lock before deciding
whether to retry. Missing grants, malformed inputs and unavailable initial
directory snapshots still fail the call. Existing indexed operations keep
their contracts. Run `python3 tools/check_file_mutation.py /path/to/mncs`
for the real-directory tests and the patched model's `fs_resource` tests
for intent and injected barrier failures.

### Native SSA digest application replay

With the registered Test, Language, Stdlib and VM siblings, the Gen-9 helper
executables and an existing frozen Cargo runner, run

```sh
python3 tools/check_native_digest.py .build/gen10/stage3.elf \
  ../mncs-vm/target/release/mncs-vm "$DIGEST_RUNNER"
```

Set `DIGEST_RUNNER` to the executable returned by
`tools/test_vm_test_digest_app.py`'s `build_runner()`. The native compiler
produces the effectful application SSA. The harness derives the context and
request identities from that artifact and checks three typed publications
against the stored Stage-0 input and output hashes. Between successes the
same process handles missing authority, an invalid request, failed publication
and a one-step budget. None may publish a result. This replay still uses
Python packaging and the archived Cargo VM. It does not qualify MNCSVM01.

## Check live Environment pressure coverage

Commons CI compares the committed Environment registry. To check the separate
machine-local reports, use a Git-backed operational installation of
`mncs-env` and the [Gen-10 bootstrap CLI](../bootstrap/gen10/README.md).
Run from the compiler checkout with Environment and Stdlib as siblings.

```bash
python3 -B tools/check_live_pressures.py "$CLI" ../mncs-environment ../MNCS-Commons --commons-ref origin/main --controls
```

This read-only bootstrap check selects compiler and language owners, including
shared owners. It hashes each complete report locally and joins Commons
aliases to historical observations and reviewed evidence. Both pressure
checks resolve `--commons-ref` once and read records and observations from
that commit. Fetch Commons before using `origin/main`. The default is the
local `HEAD`. The installed
provider can use the reviewed source revision only when the provider bytes
are identical. The receipt keeps both revisions. The adapter passes digests
and identities to Environment's MNCS planner in a temporary directory.
It never submits reports or changes pressure status.

Exit 5 requires review. The native decisions are 0 current, 1 missing,
2 stale, 3 rejected, 4 missing from the repository view and 5 conflicting.
Removed or reassigned sources are listed separately. On a clean match,
`--controls` corrupts five in-memory inputs and requires the corresponding
decisions plus an unchanged result for every other source. The expected
negative run may print `pending` on stderr. The [local replay](../evidence/gen10-native/live-pressure-plan.json)
covers mapping and drift detection only. A current link leaves reproduction
and consumer migration to their own checks.

### Replay compiler observations against Commons

Use a full compiler checkout with historical blobs, a freshly fetched Commons
remote and the Environment and stdlib revisions in
`evidence/gen10-native/compiler-pressure-plan.json`.

```sh
python3 -B tools/check_compiler_pressures.py "$CLI" . ../mncs-environment ../MNCS-Commons --commons-ref origin/main
```

For the recorded run use `--compiler-ref 9667ac0 --commons-ref d8f7fbf`.
The native Environment planner compares each source and pressure separately.
The audit verifies historical blob hashes and retains the reviewed revision
when bytes match. It reads committed sources and publishes nothing. Exit 5
means at least one link needs review. A current link proves content agreement
only. It does not close an engineering pressure.

The replay of Commons `d8f7fbf` matched all 60 compiler links and ten
live Environment reports. Of 248 compiler observations, 94 had verifiable
source records and 154 fell outside this schema. For the 43 numbered
reports the audit also checks the explicit observation pointers in
`evidence/compiler-pressure-heads.json` against the latest observation
for the same report path and canonical pressure. A duplicate report,
stale pointer or inconsistent source digest stops the audit.

The inventory explicitly includes Numerics P-016 and P-018 alongside Store P1-012, P1-013, P2-002, P2-003 and
Web WEB-P-002 even when Commons has no matching observation. In the earlier
Store and Web replay against Commons `1c09cad` the planner identified five missing links and the
stale Unix installer digest for module constants. The updated observations
record compiler tests only. The planner checks for drift and does not
publish observations automatically.

Five new observations record Numerics P-010 and P-017 backend results,
Math P001 elaboration, the module constants installer replay and CP-0040
helper reproduction. These observations preserve all lifecycle states.
Numerics adoption, directed rounding, upstream profile availability and
independence from compiler seeds remain separate questions.

The installed Commons CLI lacked its Python entry point. For this replay
the archived Commons adapter at `d0f2a8a` ran in isolation with the current
repository manifest, manifest IDs as aliases, and the current MNCS lifecycle
kernel. The original 257 declarations validated and regenerated unchanged
views. On the updated registry, page sizes 256 and 129 produced identical
views. The native Environment plans matched before and after publication.
This was a manual evidence refresh. The planner has no publication authority.

### Profile 0.19 sequence capacity

Replay Rights Provenance pressure `MNCS-LANG-510A137D824C` with the CLI
identified by the [capacity receipt](../evidence/gen10-native/profile-capacity.json).

```sh
python3 -B tools/check_profile_capacity.py "$MNCS"
```

The fixture checks a persistent update at index 4095, whole byte and
signed 64-bit views, a 3072-byte suffix, and an empty end slice. It
uses `iterate i over a` to visit the actual sequence length in one loop.
Each property must return true on the reference executor, bytecode,
portable Wasm, C11, LLVM IR and Cranelift. Profile 0.18 rejects a
1025-element sequence. Profile 0.19 rejects 4097 elements. A literal
`iterate i up_to 1024` executes, while 1025 and 4096 still produce MNE142.
The requested higher literal limit remains open. These are CLI backend
results. The standalone source constructor and Rights Provenance consumer
have separate qualification requirements.

### Environment session projection and structured backend coverage

Replay the [session receipt](../evidence/gen10-native/session-projection.json)
against Environment e12a20e and stdlib 6006ca2.

```sh
python3 tools/check_session_projection.py "$MNCS" ../mncs-environment ../mncs-stdlib
```

The Profile 0.19 fixture uses Environment's own session type and lifecycle
functions. It checkpoints an active scratch allocation, publishes a typed
snapshot and resumes in a fresh process. The checker compares the record
digest with independently serialized JSON, denies a read without the
snapshot grant, and changes the repository count to test digest mismatch.
The snapshot is a compiler fixture, separate from installed session storage.

The Profile 0.18 fixture probes read, write and digest individually in the
same module. A successful compile process can report unresolved obligations
without producing a backend artifact. Bytecode emitted an artifact. C11,
Cranelift, LLVM IR and portable Wasm explicitly refused all three host calls.
The Environment projection evidence does not establish compiled backend
agreement or Rights Provenance migration.
