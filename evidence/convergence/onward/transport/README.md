# Direct binary output qualification

The [two typed wrappers and writer projection](../../../../tools/construction/transport/README.md) use compiled MNCS for the complete graph or function range and binary output. No jq, Python, JSON result file, JSON return parser or patched application runner was required while executing the two generated binaries. The native join application used the patched runner to combine the fourteen body parts. The existing Python bootstrap, canonical VM and GCC still built the helpers, and a trusted caller staged and authorized the inputs.

## Identities and results

The [measurements](outputs.sha256) name the graph and generalized body products as graph and bodyalt. In each case a is the normal strict-input bootstrap projection, out.c is the binary projection and .elf is the compiled helper. The [graph](graph.pin) and [body](body.pin) measurements are the respective 64-byte inputs to the native projector. Use the [documented labels](../../../../tools/construction/transport/README.md#project-the-writer-once), the [same verified bootstrap](../../scale/graph/README.md#build-the-executable) and the [generalized body implementation](../bodies/README.md). Both helpers passed admission through gen9._compile_snapshot. Their artifact IDs were sha256:84238e7f2fd1aa4135815de6ea6ca1e844fcd5c14a489274399a136bd08e0833 and sha256:22435e27f35c7345fa2e6908adb8209bc4c05ce9fbf93b35eb1591d3a164c2bd respectively.

The projector ran cache-disabled against the ordinary strict-input driver alone in a fresh directory. Projection took 7.57 seconds for graph and 8.43 seconds for body. The writer appends existing runtime spans selected in MNCS, preserves the EOF check and emits a failure exit for incomplete pages. It verifies the exact runtime templates and the entire terminal JSON printer before substitution. This stage requires a trusted typed projection. It cannot validate arbitrary C files.

| Workload | Direct result | Check |
|---|---:|---|
| Full graph | 79,568,401 bytes | cmp with the previously admitted section |
| Verify, collision and intern graphs | 330,150 / 240,850 / 215,099 bytes | Three independent section comparisons |
| Compiler functions | 3,169 in fourteen ranges | Every part matched independently |
| Joined p5 | 31,517,517 bytes | cmp with the independent lowering |
| Verify, collision and intern bodies | 180,701 / 134,931 / 118,286 bytes | Three independent C11Emitter comparisons |

The full graph used [the measured expanded binary request](../../scale/graph/outputs.sha256). The native binary completed in 73.71 seconds, 4,817,968 KiB peak RSS. The [earlier JSON result](../../scale/graph/README.md) used less memory inside the compiler and a separate 263,427,919-byte file and export step. The new binary has its own 4,096-group limit. The cost includes flattening spans into that bounded page.

Body requests were the [earlier fourteen framed ranges](../../scale/bodies/README.md), unchanged. Four concurrent sequences of invocations took 1.18 to 18.56 seconds per range, with a peak of 817,512 KiB for the largest process. The previous fixed-dictionary implementation also passed all fourteen direct comparisons before repeating with the generalized implementation. Place the generalized binary results in ordinal order in files a through n and run the joiner with [this expected aggregate](join.pin). The verified join took 59.39 seconds, 594,024 KiB peak RSS, and matched the earlier group by direct comparison. A single-part verify join took 1.28 seconds and reproduced all 180,701 bytes. Costs are wall times on this machine under concurrent load.

## Refusal and invalidation controls

* A shortened ordinary driver with stale authority returned 1. With its actual digest granted and supplied, it returned 4 at printer matching. An unknown mode and an occupied directory returned 2. All four emitted zero receipt bytes. Removing either end of the permitted runtime templates was refused in the no-grant controls.
* A duplicate graph key and a trailing comma each produced exit 1 with zero output. The valid ten-node fixture produced 169 bytes. Sending that output to /dev/full returned 1.
* An empty body range returned 1 and no bytes. A truncated argument trapped with exit 42 and a diagnostic. For the generalized wrapper, all [four component mutations](../bodies/README.md) returned 1 and zero bytes, including the excessive range and changed instruction tag.
* A join with the wrong expected digest returned 2. A single correct file under name b returned 3. Neither created z. Verify successful exit and output measurements separately. Never consume failed or interrupted results.
