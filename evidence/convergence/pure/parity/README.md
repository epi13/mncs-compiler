# Gen 8 native payload parity

The [native application](../../../../tools/parity/README.md) replaces tools/verify_gen8_native_parity.py for its historical canonical artifact profile. No tracked callers of the old command remained. The old implementation parsed two complete JSON documents and compared decoded fields. This one compares serialized bytes under the compact native VM schema and rejects other representations. It requires previously authenticated inputs. It does not generate a negative JSON report or create directories on failure.

| Input | Bytes | SHA-256 |
|---|---:|---|
| VM artifact | 79,614,308 | 3d7af717132881f77f85c34464d258d8c5c01aa7ddf40add3a2ffe798641734f |
| Native build 2 | 79,614,275 | 3d191e45a43711191e4ee51711dd149f3df4b7f771c668e92cb45fc09eb46824 |

Using the original observation time 2026-12-24T05:49:39.179222+00:00 reproduced all 1,032 bytes of the [retained receipt](../../../gen8-native-payload-parity-20261224.json). The uncached Gen 10 run took 67.22 seconds with 1,345,380 KiB peak RSS. The artifact IDs and lowering references differed. The remainder matched. The initial implementation returned nested bytes with the wrong application exit record name. The final paged result passed direct comparison.

An isolated boundary fixture joined the first 512 and last 154,013 bytes of the VM file. This exercises the range comparator without claiming the fragment is an artifact. Identical fragments returned equal IDs and equal references. Changes to the prefix at 111 and suffix at 154390 returned P. Changing the array opening at 1488 returned L. All three refusals exited 1 with empty stdout. The no-grant control also checked array state across a chunk boundary, an injected field, incomplete keys and timestamp framing.

On a full-size copy, replacing byte 79,613,442 in the native selected SSA fingerprint with Z also returned P at exit 1 with zero stdout bytes. Both SHA grants were measured from the actual comparison inputs.
