# Unix installer proof gate

The [Unix archive](../../../../bootstrap/gen10/build-unix.sh) now ships the [MNCS gate](../../../../bootstrap/gen10/proof_gate.mncs) and its descriptor in place of check_static_proofs.py. The [installer](../../../../bootstrap/gen10/install-unix.sh) executes the staged compiler on static_proofs.mncs before switching directories. It keeps the report under proofs/report and gives the gate a read-only directory capability and the staged executable's digest. No Python is included or launched during Unix installation. The shared Python reference remains a separate oracle and a dependency of Windows installation and Fabric rollout. This batch removes a runtime dependency without removing a tracked host file.

## Contract

The checker consumes a single CLI-produced report, bounded to 16,384 bytes. Stdlib's strict JSON cursor validates syntax and UTF-8. The gate expects the pinned CLI's literal schema with no escapes. It checks operation ownership, method, status, freshness and fallback together. Each record consumes one slot in an ordered multiset. There are two finite and two trig slots. Every slot must be used. All ten PASS rows must be current with null fallback, and all five UNKNOWN rows must have unknown freshness and a nonempty fallback. The gate rejects duplicate checked fields and duplicate obligations arrays. On success it prints the sorted reference receipt including the measured binary digest. The CLI under test runs the MNCS gate. Archive authentication remains independent and mandatory.

The obligations timeout uses the signal and seconds syntax documented by [GNU](https://www.gnu.org/software/coreutils/manual/html_node/timeout-invocation.html) and [FreeBSD](https://man.freebsd.org/cgi/man.cgi?query=timeout&sektion=1). Only Linux x86-64 was exercised. The previous 60-second subprocess limit applies to obtaining obligations. Application verification has a 128,000,000-step budget and requires no process grants. Installation still needs the shell and filesystem utilities. Building the replacement archive still uses Rust and Cargo.

## Checks

* The installed selector (SHA-256 e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9) produced 10,892 report bytes. The standalone application with the archive's pinned libraries returned exactly the Python reference's 914 bytes. Reversing all 15 records gave an identical receipt. A changed owner, missing row, extra row, duplicate status, stale pass, wrong method, truncated JSON, absent fallback value and duplicate obligations array each gave exit 5 and empty stdout.
* A private installation with this selector and pinned libraries succeeded with only mkdir, cp, chmod, sh, mktemp, grep, readlink, mv, ln and timeout on PATH. Renaming finite in the staged test source made reinstallation return 5 and preserved the previous root inode and receipt. Restoring the original source allowed reinstallation and retained the previous root with its receipt. No user installation was touched.
* The permanent [controls](../../../../bootstrap/gen10/proof_controls/controls.json) passed uncached. They cover subject prefix and suffix parsing, multiset exhaustion, wrong methods, field completeness, all freshness and fallback inversions, reversed order and receipt size. Run from Compiler with mncs-gen10 run-app bootstrap/gen10/proof_controls/controls.json --no-cache --library ../mncs-stdlib/library --step-budget 128000000.

## Cold archive

The [documented build](../../../../bootstrap/gen10/README.md#linux-and-freebsd-installation) ran with Rust 1.99.1 on x86_64-unknown-linux-gnu, CARGO_NET_OFFLINE=true, an empty target directory, CARGO_BUILD_JOBS=4 and CARGO_PROFILE_DEV_OPT_LEVEL=0. The build took 55.46 seconds including packaging, with 1,479,368 KiB peak RSS. The resulting archive contained zero Python sources. The archived gate source had one trailing blank line trimmed during the final whitespace check. The installer and descriptor were byte-identical. The archive is a local test product. Its hash is descriptive only.

The freshly built archive installed under a second private prefix with the same restricted PATH in 59.24 seconds with 260,592 KiB peak RSS. The obligation report matched the earlier selector. Its receipt matched the independent Python check of the new executable byte for byte.

| Product | SHA-256 |
|---|---|
| Cold archive | e1d91d86a893c3c75e799e30c376c4003a2bfe119ac27780484a19a779aa2b91 |
| Cold compiler | 18aa21350f9337777e02b9b41410f117f95e690ab081f15a646867d2d736c393 |
| Obligation report | 27b1f709a51c5267dcac425dce9c4f30c35af2599ae377af8695e6757cba32b7 |
| Cold receipt | 4dcac378f8a85c249ebbd055bc0120172fc2ccaa746d37984b7f42751e56bb1a |
| Selector receipt | 18d7d0122c5522703bee4d3d214350a3acb822da80477c7a5de646e45272e249 |
