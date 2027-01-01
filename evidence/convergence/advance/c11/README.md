# Native C11 group qualification · 2027-01-01

The [new applications](../../../../tools/construction/groups/README.md) generated nine of eleven groups from just two live lowering products of the [native compiler package](../../wave/c11/bridge.md). Only p1 was present in the definition pass directory. Only p5 was present in the prototype pass directory. Both were copied from the independent package lowering run. The original backend, retained C, reference groups, and executable were unavailable through either application's grants.

| Producer | Input bytes | Output | First run seconds / peak KiB | Cached repeat seconds / peak KiB | No cache seconds / peak KiB |
|---|---:|---|---:|---:|---:|
| Type graph and codecs | 164,626 | 106 forward declarations, 14 printer prototypes, 14 printer bodies, four input readers, one result printer | 9.62 / 539988 | 7.57 / 115592 | 29.38 / 367700 |
| Function declarations | 31,517,517 | 3,169 prototypes | 37.21 / 306352 | 54.89 / 298188 | 74.98 / 306548 |

The first successful runs used a compilation cache. Repeat runs used separate fresh output directories and overlapped with other work. All nine regenerated files matched across all three runs. The full 32,138,293-byte handoff passed direct directory comparison with the independent lowering and all eleven [reference digests](../../wave/c11/inputs.sha256). The native operations generated 456,150 bytes. The two remaining upstream inputs represent most of the bytes and the bulk of the lowering work.

Truncating either input by one byte before measurement returned 1 and diagnostic I with no generated file. Reusing either completed directory returned 2 and diagnostic A. All four failures produced zero bytes of stdout. The files remained identical on comparison after the refusals.

## Scope

The upstream host still decodes the artifact, registers types and lowers functions. Its existing module API also computes prototypes internally, which this path discards. The new applications replace the downstream need for those prototype bytes, the host forward declarations and the host codec orchestration on the reviewed route. The production backend continues to serve other entries. Input staging remains manual. This run does not count as a new full compiler reconstruction.

## Downstream check

The [unchanged controller](../../../../tools/construction/unit/README.md) ran in a new group directory with the original compiler.json, proof and GCC grants. No C or ELF was present. The 254.05-second run used 783,864 KiB peak runner RSS, with child costs potentially accounted separately. Both the 32,149,296-byte C file and the 3,832,544-byte executable passed direct byte comparison with the third stage. The entire [202-byte receipt](../../wave/c11/result.row) matched. The resulting ELF processed all nine [reviewed binary requests](../../successor/selected/reviewed.sha256) y0 through y8 and reproduced all nine [reply hashes](../../wave/c11/replies.sha256).

## Automated handoff

The [chain entry](../../../../tools/construction/chain/README.md) began with a fresh working directory containing p1 and p5 only. One invocation generated all nine missing groups. All eleven files passed the same independent manifest comparison as above. The original five measurements cover p1, p5, compiler.json, proof.json and GCC. The measurement child rereads all eleven group files through the runner’s SHA-256 grants. The original fourteen-measurement verifier admits the result before assembly.

An experimental single evaluator exhausted its 128 million steps during the body scan, leaving partial prototypes and no C file. The controller uses two successive preparation calls with independent budgets. The second call sees p1, p3 and p5. An externally supplied three-file directory is refused by the top-level entry. No partial directory from the failed experiment was reused.

| Negative control | Exit | Diagnostic |
|---|---:|---|
| Replace the stage row with the manifest | 2 | A |
| Substitute p3 for the p5 measurement | 3 | I |
| Substitute third/receipt.json for proof.json | 3 | I |
| Start with p1, p3 and p5 | 5 | F |
| Overwrite one byte of p4 at offset 300 in a complete group directory | 3 | I |

All five returned empty stdout and left no C or executable. The complete warm chain remeasured a previously qualified directory and returned the exact stage receipt in 2.30 seconds with 174,584 KiB peak runner RSS. The original fourteen-grant entry also returned the same receipt. The isolated prototype application still produced the exact p3 after extracting its shared generation function.

The fresh automated run completed in 184.71 seconds with 787,548 KiB reported peak runner RSS. Separate process-provider children may be accounted independently. The C file, executable and receipt were byte-identical to the reviewed third stage and stage row. This independently built ELF again compiled the nine original y requests. Each response matched both the corresponding reference digest and the raw reply from the previous handoff. The new entry removes manual intermediate staging after p1 and p5. Upstream generation of those two inputs remains outside the entry.
