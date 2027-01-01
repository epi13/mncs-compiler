# Declaration and project parser regression succession

Three standalone drivers had no active imports, workflow callers or
explicit obligation entries. Their replacement is the native Test suite
`tests/provider_retention_tests.mncs`. The historical drivers are retained
in Git for independently selected differential checks. No compiler code,
seed toolchain or production proof decision changed in this batch.

The native suite fixes the expected signature structure and spans, including
empty generics, contracts, capabilities and effects. Both declaration modes
must parse all syntax before body discard. A provider must retain zero
statements, an ordinary target or a whole project must retain eight, and
the direct full parser must retain one. The malformed bindings have Stage-0
spans [106,107) and [107,108). A second corpus checks all 65 enum variant
names by position, exact payload placement and type, list exhaustion,
absence of unrelated declarations and the malformed payload span [428,429).
The native enum source ends at its final brace. The comparison driver pads
shorter cases with spaces to its suite-wide bound.

Use the command in native.time from Compiler with a new result path.
Require eight selected tests, a complete resolution closure, PASS, no
fallback and no host subprocesses. The three Python drivers were removed
before this run. A nonexistent PATH directory excludes implicit tool lookup. The CLI itself
is the patched runtime. The inputs list identifies the source closure
and the general Python harnesses. Use the CLI and Stage-0 identities from
the evidence/succession/lexer directory. Repeat after source, dependency,
selection, grant, budget, backend or toolchain changes.

## Independent Stage-0 replay

Use a fresh scratch directory. The Stage-0 reference toolchain must be
built separately. The older drivers omitted split declaration modules.
The original invocation failed with MNE173 before executing assertions.
Supply missing library inputs through the supported probe configuration.
The general declaration harness additionally seeds a function moved to
decl_prove. MNE131 refused that unrelated seed. In the scratch copy only,
remove the obsolete prove_unit entry from the generic seed list before
running the parse-only comparison. No assertion, expected value, target
or seed for an executed operation changes. The general production
test_decl.py still needs an independent migration for its proof calls.

```
ref=$(mktemp -d)
git archive ad1f5d171b6f75495d5c0383efe79c2b4c2f6091 tools/test_decl_provider_body_retention.py tools/test_project_provider_body_retention.py tools/test_decl_variant_loop.py | tar -x -C "$ref"
cp -R src mncs-language.lock.json "$ref/"
cp tools/*.py "$ref/tools/"
cd "$ref"
export MNCS_POLICY_BIN=/home/epi13/.local/bin/mncs-gen10
export MNCS_PROBE_BIN=/home/epi13/Documents/Projects/mncs-compiler/tools/stage0-probe/target/release/mncs-compiler-stage0-probe
export MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT=/home/epi13/Documents/Projects/mncs-compiler
export MNCS_STDLIB_ROOT=/home/epi13/Documents/Projects/mncs-stdlib
export MNCS_PROBE_LIBRARY_MODULES=mncs.compiler.decl_lex.v1,mncs.compiler.decl_prove.v1,mncs.std.text_utf8.v1
export MNCS_LIBRARY_PATH="$PWD/src:$MNCS_STDLIB_ROOT/library"
python3 -B tools/test_decl_provider_body_retention.py
python3 -B tools/test_project_provider_body_retention.py
sed -i "s/\['parse_unit', 'check_unit', 'prove_unit'\]/['parse_unit', 'check_unit']/" tools/test_decl.py
python3 -B tools/test_decl_variant_loop.py
```
