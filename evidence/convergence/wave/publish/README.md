# Exclusive source-to-ELF publication

The [source application](../../../../tools/native_image/README.md#source-construction-and-exclusive-publication) replaces tools/native_image/construct.sh. The original six-argument wrapper staged a private library, launched another application, changed permissions and linked the file. With this runner its historical emitter fails to elaborate at line 453 (MNE183 and MNE102). The successor library already supplies the explicit type. The native publisher invokes source.main with three arguments, checks the result and performs the file protocol itself. No shell, launcher subprocess or Python participates in the new application. The runtime still supplies filesystem effects and restricted chmod and ln grants.

Use a new private working directory per invocation. The supported interface uses stdin and a logical source label instead of a path, with a single output basename in the granted root. The former --application and --wrong-pin modes in check_source.py were the only tracked executable caller. The direct typed-call oracle remains with the reviewed library and the independent check.qualify execution oracle remains unchanged. Historical pressure notes refer to the commands at their original commits.

## Repeat the checks

Run the documented construction for reuse. Compare against source.json with the same inputs, no grants and no output name. In a fresh directory repeat the publication with the first digest nibble changed from e to 0. Require exit 4, E on stderr, zero stdout and no filesystem entries. The constructor receives this well-formed but foreign digest and returns before the publisher creates a file.

With ROOT and STDLIB_REPO as in the construction example and EXE the absolute path of the immutable published reuse binary, run the following two checks. The first needs an empty scratch directory and creates a synthetic probe. Never execute that probe. Bind both verification grants and the argument to the same reviewed executable.

```sh
mncs-gen10 run-app "$ROOT/tools/native_image/publish/controls.json" --no-cache \
  --library "$STDLIB_REPO/library" --grant-fs fs_root=. \
  --grant-process protect_file=/usr/bin/chmod --grant-process link_file=/usr/bin/ln \
  --step-budget 8000000
mncs-gen10 run-app "$ROOT/tools/native_image/publish/verify.json" --no-cache \
  --library "$STDLIB_REPO/library" --grant-sha256 executable="$EXE" \
  --grant-process process_capability="$EXE" --step-budget 8000000 -- "$EXE"
```

The transport controls refuse empty, parent, nested and reserved staging names and a malformed ELF. A complete 1,024-byte test vector publishes once. A shorter replacement receives exit 2 and the first output remains intact. A mismatched process grant during protection caused a provider refusal before linking. This left only .stage, so discard that private directory. The execution test rejects an unreviewed digest before dispatch. It evaluates the expanded cubic polynomial modulo 2^64 independently over twelve boundary words in both positions, checks exact little-endian stdout and rejects input lengths 0 through 15.

## Measurements

The installed runner SHA-256 was `e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9`. The grant-free application with PATH disabled used 912.15 seconds and 11,605,864 KiB maximum RSS. The exclusive publisher took 933.99 seconds and 12,086,944 KiB under concurrent load. Measurements used distinct fresh cache paths. No warm run is assumed.

Both products matched each other by cmp and the previously reviewed 427-byte ELF SHA-256 `e86b0dd196e82fbd93b7c0fc817c1b5d15f0be991e319e2ce2572ef38091e3b8`. Publication left only reuse, mode 0500, and returned empty stdout and stderr. The native verification entry reported 144+16 on each binary. The existing independent check.qualify oracle accepted the published bytes for 144 boundary and 1,024 additional seeded full-width pairs, and refused all sixteen short inputs. The 144 boundary cases overlap the native test and are counted once. This is a qualification of reuse on Linux AMD64.

The foreign-digest run took 855.27 seconds with 12,086,664 KiB peak RSS. It returned 4, the single stderr byte E, zero stdout bytes and an empty output directory.
