# Compiler function body qualification

[The MNCS lowerer](../../../../tools/construction/bodies/README.md) generated all 3,169 functions. Concatenating fourteen disjoint ranges yielded 31,517,517 bytes. Direct comparison against the independently produced [p5](../../wave/c11/bridge.md) succeeded. SHA-256 was 37c99039a7aa87884213a8f61f4a313a8d569c921d720647dc502490756059bd.

The [measurements](checks.sha256) cover graph inputs, type table, templates, helper artifact, bootstrap projection, executable, all fourteen raw output ranges and the joined group. The retained first range starts at zero. Each partNNNN starts at NNNN. The declared native helper identity was sha256:ad0c0fe7c6554f2614864439252a8d9e9f4f91e657b42a4401fdabc3592054df. Input framing for this independent run used the established bootstrap wire functions. It was compared against the same DAG section and registered type table used for the checkout projection. Python and GCC built the helper. Execution used the helper directly, followed by jq for reading byte arrays and cat for joining outputs. The helper never received the original p5 or its expected digest.

| First | End exclusive | Bytes | Seconds | Peak KiB |
|---:|---:|---:|---:|---:|
| 0 | 48 | 2,514,075 | 16.70 | 629232 |
| 48 | 256 | 3,663,509 | 6.00 | 750700 |
| 256 | 512 | 2,748,774 | 2.96 | 663796 |
| 512 | 768 | 1,996,850 | 1.83 | 592620 |
| 768 | 1024 | 1,958,903 | 1.82 | 591464 |
| 1024 | 1280 | 1,866,489 | 1.77 | 583732 |
| 1280 | 1536 | 2,251,690 | 2.15 | 620776 |
| 1536 | 1792 | 2,582,222 | 2.68 | 646640 |
| 1792 | 2048 | 2,401,117 | 2.66 | 630896 |
| 2048 | 2304 | 2,400,862 | 2.51 | 633448 |
| 2304 | 2560 | 2,031,109 | 2.11 | 597540 |
| 2560 | 2816 | 2,505,910 | 3.29 | 637804 |
| 2816 | 3072 | 1,865,758 | 1.78 | 581748 |
| 3072 | 3169 | 730,249 | 0.78 | 473396 |

Times cover the projected executable alone, including input and JSON output. Three concurrent workers shared the machine. Each invocation reported error zero and its expected next ordinal. The first four functions were also checked separately during development.

## Failure and discrepancy checks

* A first full pass found two record constructors where the finite_types field and following fields were unnamed. Node zero is a valid field name. Treating the zero node as array exhaustion lost 220 bytes despite every invocation succeeding. The reader now tests the cursor and rejects missing constructor keys. Rerunning all ranges recovered the complete reference bytes. The final group digest is a mandatory check even when all local statuses pass.
* The empty range 3169 through 3169 returned error 3, next_id 3169 and no batches. Truncating the four-function input by one byte trapped on a short u64, with exit 42 and no rows.
* The index application refused the type table substituted for b with exit 1. It refused a populated work directory and a shard letter beyond x with exit 2. All three cases left the inputs unchanged.

## Index replay

All 24 native shards ran against the freshly generated compiler DAG, independently of the retained section. Each returned OK. Joining them in ordinal order reproduced the initial offset directory by direct comparison. It contains 1,052,084 offsets and a sentinel in 4,208,340 bytes. The final reader identifies the quoted null marker from its bytes. A wider development shard exhausted the step budget after adding this check. Limiting each shard to 51 groups of 1,024 windows fit the existing 128 million step ceiling. No budget override was needed.
