# Native raw-source command

The [raw ABI controller](../../../../tools/raw_source/README.md) owns input ordering and validation, encoding, source paging, compiler dispatch, binary profile selection, payload verification and exclusive publication. The [paged source replay](../../../../docs/GENERATION-10.md#replay-the-paged-index-source-compiler) now uses that entry. The original shell transport remains a historical oracle. Its exact bytes and its Python binary64 consumer are inputs to SelfRebuild.test_binary64_constructor_profiles_and_guards, including the shallow-checkout replay. This test passed unchanged. No file retirement is claimed for this change.

## Live comparison

For each case invoke tools/compile_sources.sh with the original source paths, compiler, target and a fresh output, adding --binary64 for fp. Compare the image and the 65-byte payload receipt with the MNCS invocation on the same ordered files in numbered slots. The [digests](results.sha256) include source inputs, native q requests and image bytes. The two reviewed float143 raw compiler hashes were 6aad6625549168962bec107484b8f82cef071a809da7dba7960e43b6a2ba0712 for default and 08e89fbe2fda7f34298722ce23357ed58f3d1ec2c9809fd0c3168195783bfbd8 for binary64. The earlier paged-index compiler in the generation guide has its own identity.

| Directory | Sources and callable suffix | Profile | Image bytes | Wall seconds | Peak runner KiB |
|---|---|---|---:|---:|---:|
| one | tests/fixtures/native_chain.mncs, mncs.compiler.live.native_chain::reuse | vm | 330 | 3.51 | 278572 |
| double | tests/fixtures/native_binary64.mncs, mncs.compiler.live.native_binary64::half | fp | 202 | 3.51 | 279040 |
| process | process.mncs and process_live.mncs from the [ordered image export](../../wave/image/README.md), mncs.platform.process_live.v1::run_one_arg | vm | 912 | 0.31 | 64852 |

Prefix each target with mncs:0.2:function:. Times include concurrent workloads and cache reuse. All three images matched by cmp. The two-file input exercised independent page boundaries. The controller returned the expected digest in every case. Its only child grants were the measured raw compiler and /usr/bin/ln.

The integer result under fp returned 1 and image refused. A missing slot zero, empty input, 1,048,577-byte input, wrong compiler grant digest and existing completed directory each returned 2. All six failures had empty stdout and left no new image. The existing image matched again after refusal. The independent no-grant controls passed with a full 4,096-byte test image, both profiles, a 52-byte minimum, opposite profile, truncation and two corruption probes. This measures command and transport parity. The application still uses the patched runner. Compiler semantics, ELF generation and external effects remain separate qualifications.
