# Compiler-scale VM envelope

The native [packaging controller](../../../../tools/compiler_package/README.md) operates on the verified Gen 10 successor's actual 1,052,084-node DAG, 3,169 callable rows, 3,169 exports, 1,802 generic rows and 1,824 lowering references. Use the second or third compiler.json from the [three-stage proof](../../successor/proof.json) as a differential fixture. Its 81,251,011-byte SHA-256 is `153eff92a076b6e2d69ec43451e3cdb1da50662e9422ddd74c526ba7d35fa871`.

## Reproduce the sections

The original typed packager does not expose a section sink. To isolate its envelope work, extract these exact JSON values from the admitted file. The [manifest](sections.sha256) covers the five extracted values, typed fields f, trusted templates g and independently measured order projections h and i. Only a through g are controller inputs. No original top-level envelope, VM artifact ID or preimage is supplied. Keep the original compiler outside the directory. The following zero-based offsets are specific to this fixture and are not used by the packager.

| File | Byte offset | Length |
|---|---:|---:|
| a · callables | 289 | 807679 |
| b · DAG | 808007 | 79568401 |
| c · exports | 80376440 | 253382 |
| d · generics | 80629845 | 467501 |
| e · lowering references | 81097556 | 152589 |
| f · fingerprint then identity | 81250173 and 81250264 | 66 and 86 |
| g · tools/compiler_package/templates | 0 | 1345 |

For example, `dd if="$REFERENCE" of=b bs=1M iflag=skip_bytes,count_bytes skip=808007 count=79568401 status=none`. Copy [typed-values](typed-values) as f and templates as g. Run the driver with the checked-in [pin](pin) following the tool README. The same input rows support both modes. The driver calls only the existing runtime and canonical VM. The standalone order and assembly programs use filesystem and digest effects. The measured assembly processes had PATH=/nonexistent and no process grants.

## Live compiler check

[args.json](args.json) is the existing reference driver's ProjectSnapshot and semantic-identity argument fixture for `00_a.mncs` at stride 1024, source index 0, targeting `mncs:0.2:function:pressure.compare::equal`. Input bytes come from [the original comparison](../../clusters/comparison/inputs/a.mncs). The installed reference helpers test_vm_hosted_vm_emit._build_project_args and _semantic_id_wire_value supplied this independent control. It is not part of the packaging process.

Set E to this evidence directory, REFERENCE to the original compiler.json, NEW to the native-mode y, and SEAL to the 64-byte stdout of the driver. Use absolute paths. Run

```
"$CLI" run-app "$ROOT/tools/compiler_package/behavior.json" --no-cache --library "$STD" \
  --grant-process process_capability="$VM" --grant-sha256 inputs="$REFERENCE" \
  --grant-sha256 inputs="$E/args.json" --step-budget 128000000 -- \
  "$VM" "$REFERENCE" "$NEW" "$E/args.json" <"$SEAL"
```

The checker requires two successful VM processes, a completed outcome, true inner compiler result, the frozen return digest and identical 456,073-byte execution records apart from the two occurrences of the artifact identity. Both new fields must equal the measured seal. This exact VM version matters for the representation. The test is deliberately separate from admission.

## Results

| Output | Bytes | Measurement |
|---|---:|---|
| Replay x | 81,250,923 | SHA-256 exactly equals the reference's b2564d21 artifact identity |
| Replay y | 81,251,011 | cmp against the complete third compiler.json passed, independent VM admission passed |
| Native x | 81,250,924 | Fresh SHA-256 b71612aa from the schema-order content |
| Native y | 81,251,012 | File digest 4a1e4861, VM admitted the freshly attributed artifact |

[Full hashes](products.sha256) use pkg for replay and pkg-native for the fresh transport. [Independent admissions](admitted.jsonl) were successful. Both assembly modes used only file reads, file appends and the existing SHA-256 capability. The integrated native driver regenerated both ordered tables, x and y from a through g in 334.50 s and verified the returned artifact identity through the canonical VM. Both x and y matched the separately staged native products byte for byte. The repeated artifact identity matched [native.id](native.id). The measured runner peak of 95,932 KiB excludes external process provider children. The largest standalone assembly peak was 1,584,028 KiB. The memory and time costs include runtime file operations. See [costs](costs.txt). No aggregate memory claim is made.

The differential returned [the expected digest](return.digest) in 7.70 s. Both compiler calls executed 102,015 steps, accepted the directional byte comparison, returned error_code 0 and emitted four instructions. This exercises the compiler itself on one input. It does not establish another self-rebuild or authorize replacing an installed artifact.

| Perturbation | Expected refusal observed |
|---|---|
| Append invalid bytes to the DAG under the old aggregate pin | assembly exit 4 |
| Omit the final digest grant | assembly exit 3 |
| Leave a preexisting x | assembly exit 3 |
| Cut the first callable table to 130 bytes | driver exit 4 |
| Substitute the original artifact in both behavior slots under a distinct expected ID | behavior exit 6 |

A development request for a 600-second child deadline was rejected. The final driver uses the supported 300-second bound for each child. Running the outer process provider with PATH disabled cannot reach systemd-run. That restriction was exercised on standalone assembly instead. A host toolchain mismatch during independent fixture collection was resolved by using the installed patched Gen 10 CLI and the selected workspace. The CLI and VM match the [successor tool identities](../../successor/admission/README.md).

This replaces outer table ordering, envelope layout, file streaming and seal placement for the measured compiler surface. The 79,568,401-byte DAG was supplied, not regenerated from raw SSA. Next expose the independent section handoff before the current host serializer, derive the typed fingerprint from original field order, and qualify DAG generation at this scale. Preserve the historical reference producer and its receipts.
