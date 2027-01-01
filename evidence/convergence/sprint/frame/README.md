# Expanded SSA framing without a runtime runner

The [standalone builder](../../../../tools/construction/standframe/README.md) emitted a 576-byte Linux x86-64 executable. The separate release CLI (SHA-256 `e56fc3fffe388ed3cc25c758444d967fe1f0085dcfbca36b4b1ebb864f4fb1e2`) and the Gen 10 runner produced identical program bytes. The checked ELF has one read-execute load segment and a non-executable stack. Its SHA-256 is `376e7d8b13d04d82fe7929b9f981d71a3be4049cabcee8ea809efab1106a8796`.

The [checkout input](../../onward/expanded/README.md) measured 182,443,394 bytes with SHA-256 `3932a48006e47daa762c65ef579948e0454e9710f3beca1448d83a25ee9acb7e`. Direct execution with PATH=/nonexistent took 0.23 seconds wall time with 392 KiB peak RSS reported by GNU time. A second run of the release-built executable matched both files in 0.42 seconds and 444 KiB. This excludes building the helper, staging files and checking identities. The fresh output matched the earlier single-writer reference by cmp across 182,799,826 bytes, SHA-256 `f8429fd69e66ef858ba8490899e8518ec6bea64802ce33f2a0e8bc8e8693db68`.

| Input bytes | Output bytes | Check |
|---:|---:|---|
| 1 | 25 | Three one-valued u64 headers and the original byte |
| 4,096 | 4,120 | Exact comparison to expanded app |
| 4,097 | 4,129 | Exact comparison to expanded app |
| 854,082 | 855,770 | Exact comparison to release-runner component |
| 16,777,216 | 16,810,000 | Full group length |
| 16,777,217 | 16,810,017 | Two groups and a one-byte final page |
| 268,435,456 | 268,959,880 | Maximum output length |

Zero bytes, 268,435,457 bytes and a nonseekable stdin each returned 1 with zero output. Writing to /dev/full returned 1. The builder initially exhausted a 512-byte layout and subsequently returned a creation error because the first file index is zero. The corrected layout checks the success block before placing the failure exit at offset 560. The final control checks the complete image digest.

The Linux backend handles only this framing format. A release runner still builds the program. A trusted caller still authenticates the immutable input, verifies the output and arranges the descriptors. External upstream SSA serialization, compiler artifact admission and checkout C11 assembly are separate operations.
