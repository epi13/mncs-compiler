# Global lexer regression succession

The permanent native lexer obligation selects every test in
`tests/global_lexer_suite.mncs`. The previous Python keyword driver also
provided the imports for the scanner driver. Neither had another live
consumer in the tree. The two drivers (228 lines) are now historical
Stage-0 comparisons. Retain their Git objects and the probe separately.

The complete replay uses exactly the old order, 30 seams, 60 identifier
near misses, 1,024-byte pages and one 31,188-byte input. It checks every
trivia, keyword, identifier and EOF kind, span and diagnostic, final cursor
and exact list exhaustion against explicit expectations. The independent
comparison established 180 non-EOF tokens. Scanner mode coverage uses the
original five seams and 11 non-EOF tokens. The aggregate exceeds the
200,000-step per-test default. The regular suite also runs five six-seam
windows, the isolated near misses, scanner and invalid-cursor checks.
Run the aggregate on any change to scanner traversal, code assignments,
fixture or token order. Requalify after changes to compiler, runner,
libraries, backend, budget or grants. There is no shared writable fixture.

## Native replay

From Compiler, with both historical drivers absent and no process search
path, the application result must be a returned boolean true. A successful
process exit alone is insufficient. The test result must pass every
selected declaration with zero fallback and zero host subprocesses.

```
env -i PATH=/nonexistent /home/epi13/.local/bin/mncs-gen10 test tests/global_lexer_suite.mncs --no-elaboration-cache --library src --library /home/epi13/Documents/Projects/mncs-test/native --library /home/epi13/Documents/Projects/mncs-stdlib/library --format receipt --result /tmp/lexer-suite.json
env -i PATH=/nonexistent /home/epi13/.local/bin/mncs-gen10 call tests/global_lexer_suite.mncs --module mncs.compiler.tests.global_lexer --function full_replay --args-json '[]' --no-cache --library src --library /home/epi13/Documents/Projects/mncs-test/native --library /home/epi13/Documents/Projects/mncs-stdlib/library --step-budget 4000000
```

## Independent differential

From the current checkout, restore only the two reference scripts in a
fresh private scratch directory with the current compiler sources and
probe support. No checkout switch or tracked file replacement is needed.
The two reports matched `evidence/convergence/keywords.log` and
`evidence/convergence/scan.log` byte for byte. Stage-0 reported a cold
miss and a warm hit. Repeat after changes to the source closure or reference.

```
ref=$(mktemp -d)
git archive ad1f5d171b6f75495d5c0383efe79c2b4c2f6091 tools/test_global_keyword_dispatch.py tools/test_global_scan_modes.py | tar -x -C "$ref"
cp -R src mncs-language.lock.json "$ref/"
cp tools/*.py "$ref/tools/"
cd "$ref"
export MNCS_POLICY_BIN=/home/epi13/.local/bin/mncs-gen10
export MNCS_PROBE_BIN=/home/epi13/Documents/Projects/mncs-compiler/tools/stage0-probe/target/release/mncs-compiler-stage0-probe
export MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT=/home/epi13/Documents/Projects/mncs-compiler
export MNCS_STDLIB_ROOT=/home/epi13/Documents/Projects/mncs-stdlib
python3 -B tools/test_global_keyword_dispatch.py
python3 -B tools/test_global_scan_modes.py
```
