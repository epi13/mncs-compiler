# Generating DAG nodes from fresh compiler SSA

## Reproduction boundary

The Gen 10 successor ELF from the [three-stage proof](../../successor/proof.json) compiled the actual compiler module [artifact_dag](../../../../src/compiler/artifact_dag.mncs) with the source label `00_artifact_dag.mncs`. A direct run targeted `mncs:0.2:function:mncs.compiler.artifact_dag.v1::intern`. The other runs appended one of [collision.mncs](../../../../tools/dag_producer/collision.mncs) or [check.mncs](../../../../tools/dag_producer/check.mncs) to exercise the interner from a zero-argument function with concrete generic instantiations.

| Source label | Semantic target |
|---|---|
| 01_collision.mncs | mncs:0.2:function:mncs.compiler.dag_collision::verify |
| 01_check.mncs | mncs:0.2:function:mncs.compiler.dag_check::verify |

Use the existing `gen9._compile_snapshot` oracle with these ordered label/byte pairs, a fresh output path, no revision or test declaration, `retain_ssa=True`, and the normal compiler entry `mncs:0.2:function:mncs.test.vm_emit_4096_compiler_caller.v1::call_compile_and_emit_project_callable_4096_1024`. The oracle checks the typed fingerprint after VM admission. Serialize the returned second value with `native_vm_artifact.artifact_bytes` and `sort_keys=True`. This is the expanded typed module retained before interning. A second, distinct output is the admitted oracle artifact. Never expand its DAG to create this input.

Use the [native producer](../../../../tools/dag_producer/README.md) with only the expanded file and its digest. Compare output b byte for byte against the oracle's compact JSON value at `.code["mncs-selected-ssa"].module`. Other packaging inputs are compact sorted JSON from the same oracle's `.callables`, `.exports`, `.generic_entrypoints`, `.source.lowering_refs`, and concatenated quoted `.source.selected_ssa_fingerprint` and `.source.selected_ssa_identity`. Supply these as a, c, d, e, f and the frozen template as g. The oracle DAG is used to calculate the expected aggregate digest alongside independently generated h and i projections. Use the **newly generated** b in the [packaging driver](../../../../tools/compiler_package/README.md).

| Tool | SHA-256 |
|---|---|
| Successor ELF and producer identity | 29c7e025a3d1c86a627bff289762a2400931ba3b8c3c787df235687697a6519a |
| Gen 10 runner | e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9 |
| Canonical VM | 94dddf6d10d20c743722994479959485e0bfeea64bf5c6d3988ba5802f102233 |

## Controls

The [small valid input](controls/valid.json) exercises the JSON codec only and produces [ten nodes](controls/expected.json). Run each case with its own file named `module` and a fresh private root. The [duplicate key](controls/duplicate.invalid) and [trailing comma](controls/comma.invalid) each returned exit 6. A stale digest for the valid file returned exit 5. No b was created in any of the three refusal cases.

## Measurements

The first implementation used the general byte writer for every decimal edge. It matched the 13-function compiler component byte for byte (551,078 bytes expanded, 215,099 bytes compact, 3,934 nodes), but exceeded the 128 million step budget on the larger check. A request above that bound was refused. The final implementation uses bounded decimal slices for five-digit ordinals and copies complete scalar spans directly.

The [oracle manifest](oracles.sha256) lists expanded module hashes, expected section b hashes and reference artifact hashes. The filenames `intern`, `collision` and `verify` correspond to the direct target, collision fixture and check fixture respectively. The historical-DAG `native` packaging mode was rechecked with the check oracle section. It passed the driver and VM with ID `sha256:082599e024284cd03899e1d3a9a96cb3a9a786c6bee527c6d376944fc9e7552d`. The first sandboxed driver attempt could not create its process start gate. A fresh private run with the Fedora process provider succeeded.

The new stage replaces interning, postorder compaction and DAG serialization on this surface. Expanded SSA construction and several envelope fields still come from the existing oracle for these tests. The full 1,052,084-node compiler module requires a larger interner and wider containers. Neither these tests nor changing an attribution switches the operational compiler.

### Final direct encoding

Both tests used the successor to compile new source closures under the standard 128,000,000-step application limit. Both compact outputs matched the independent expected b exactly. Wall times include concurrent build load.

| Workload | Functions | Instructions | Expanded bytes | Unique nodes | DAG bytes | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| collision | 15 | 353 | 628,857 | 4,346 | 240,850 | 202.65 |
| check | 16 | 494 | 854,082 | 5,791 | 330,150 | 263.57 |

### Integrated check

The larger case exercises duplicate keys in a hash chain, radix prefixes and two concrete specializations. The 64-byte digest supplied to the driver was `82ca72bd5e9c09b7bb7f1603115ac1e44f11fa24a5f587913ccd96bc65dd4f6d`. The [manifest](package.sha256) lists all nine sections, the preimage x and the artifact y. A clean `replay` driver run with the fresh b reproduced all 337,164 bytes of the reference file, including its historical ID. A separate `produced` run identified both native stages, measured preimage SHA-256 `10239a38251ad65ca317919ed758467aee36bca7ff5179ea1e5a58738ca44d64` and passed VM admission under that ID. The output file's SHA-256 was `75b2ed59dd70dc10c42288027514480dad7cfb2ec89ba0ba1a82fc1d45e45364`.

Run the VM with callable `mncs.compiler.dag_check::verify` and JSON arguments `[]`. The [reference execution](reference.run.json) and [produced execution](produced.run.json) both returned true in 18,519 steps. Their complete records differ only in artifact_id and runtime_id.
