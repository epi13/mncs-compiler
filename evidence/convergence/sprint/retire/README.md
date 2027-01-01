# Native Generation 8 custody recovery

The [MNCS controller](../../../../tools/custody/README.md) replaces the production restoration paths of tools/restore_gen8_artifact.py and tools/archive_gen8_corpus.py. Both scripts were removed. The guide and its report template now point to the new command. No other tracked invocations were found. The original pack actions were one-time operations which refused the existing manifests. Repacking is outside this controller's scope. Both original commands remain in cfedfc1. No archive, manifest or proof was changed.

Relative to cfedfc1 this batch removes 138 lines from two Python files and four lines of generated guide text from a Python report template. The six-extension inventory drops from 427 files and 146,979 lines to 425 files and 146,837 lines. These are historical recovery operations. Bootstrap Python for constructing new Gen 10 helpers is still required.

## Replay

Before deletion both legacy restores were run in isolated destinations. With the commands absent, fresh native restores matched both directory trees by recursive byte comparison, including the source proof and artifact provenance. [Measurements](results.sha256) list the six immutable inputs, four products and executable identities. The runner entry names the installed executable on PATH. No tool was installed or changed.

| Uncached restore | Payload bytes | Wall seconds | Runner peak KiB |
|---|---:|---:|---:|
| Compiler | 79,614,308 | 6.80 | 131,904 |
| Stage-0 corpus | 22,926,555 | 5.49 | 132,028 |

The canonical VM command `mncs-vm admit --artifact` on the newly restored compiler returned admitted with artifact ID `sha256:1e5b6e792ab8d902e167c5cee3a4610dc41a782d1e44ea722953284a254d05e1`. The corpus digest matched its source proof. This check did not rerun the historical compiler fixed point.

Both complete pairs passed on repeat. Removing either member from an isolated corpus pair and restoring again reproduced the exact pair in both cases. The permanent manifest control accepted both manifests and refused truncated and altered versions. Run the commands in the guide in a private workspace without concurrent writers. The installed runner requires local process capability support, including its process start gate.

## Refusals

For each case start with a separate corpus directory. All seven commands returned empty stdout and left no newly published output. Staged files remained after the two mismatched path tests.

| Change | Exit |
|---|---:|
| Drop the final manifest byte | 2 |
| Bind both input grants to the source proof | 3 |
| Pre-create .custody | 4 |
| Put bad bytes in the existing corpus | 5 |
| Put bad bytes in the existing proof | 5 |
| Supply archive instead of proof in argv with correct grants | 6 |
| Supply proof instead of archive in argv with correct grants | 7 |

The restore relies on the patched runner, the granted digest application, GNU cp and mv, prlimit and gzip. Publication is per file. Errors between moves require a recheck of both outputs and inspection of any staging residue.
