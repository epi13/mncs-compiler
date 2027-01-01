# Local Fabric worker input and result admission

This uses the actual batch profile from Fabric 5aa288285b8b446929554a30edbb2d40ac5283ee on Fedora x86_64. No private transfer, remote reservation or deployment. The first ten rows of job.sha256 define the entire staged job (53,814 bytes). Stage only those files in a private empty root. Use job.json here as apps/job.json, Compiler tools/verification/backend/verify.mncs as apps/verify.mncs, Compiler src/compiler as the source for the three lib/compiler files and Stdlib library/std for the five lib/std files. The four remaining rows pin the external executor and CLI. The executor's outer Stdlib and process provider remain trusted dependencies.

Use trusted, immutable paths and an exclusive root. Verify the inventory and the absence of extra inputs before admission. With Compiler as ROOT, Stdlib library as LIB, the Fabric checkout as FABRIC and the pinned selector as CLI, run from the staged root. The fourteen digest grants are ordered as in job.sha256. The worker controls PATH and XDG_RUNTIME_DIR. The admitted job has no guest grants, uses 128 million steps and a 300-second child deadline with a 1,024-byte limit per stream. The supervisor retains responsibility for placement, process containment, resource ceilings and cancellation.

```
mncs-gen10 run-app $ROOT/tools/stage_policy/admit.json --no-cache --library $LIB --step-budget 6000000 \
  --grant-sha256 inputs=apps/job.json \
  --grant-sha256 inputs=apps/verify.mncs \
  --grant-sha256 inputs=lib/compiler/backend_policy.mncs \
  --grant-sha256 inputs=lib/compiler/backend_resolution.mncs \
  --grant-sha256 inputs=lib/compiler/backend_selection.mncs \
  --grant-sha256 inputs=lib/std/application.mncs \
  --grant-sha256 inputs=lib/std/byte_writer.mncs \
  --grant-sha256 inputs=lib/std/encoding.mncs \
  --grant-sha256 inputs=lib/std/json_emit.mncs \
  --grant-sha256 inputs=lib/std/sha256.mncs \
  --grant-sha256 inputs=$FABRIC/apps/run-app.json \
  --grant-sha256 inputs=$FABRIC/programs/run_job.mncs \
  --grant-sha256 inputs=$FABRIC/src/fabric/run_app.mncs \
  --grant-sha256 inputs=$CLI -- batch </dev/null
mncs-gen10 run-app "$FABRIC/apps/run-app.json" --library "$LIB" --no-cache --grant-process compiler=mncs-gen10 --step-budget 20000000 -- batch </dev/null >../job.out
```

Require admission f878c3d98430a2916979eaac3b833a17c526ce05b0ea31469ecd799c065a8d6d, then a successful uncancelled executor exit with empty stderr. Repeat the first invocation with result in place of batch and redirect stdin from ../job.out. The 737-byte response admitted as 5ce11b6882df3cd5c6c3fc29fe4ba9921cdea6c49a096eff95acfeec7a768fba and matched tools/verification/backend/expected.tsv twice. Changing the first digest grant to the second returned 3. Missing output returned 4. A digest alone cannot establish a worker identity or a successful exit. Never reuse a prior output after interruption. The active remote Control dispatch schema cannot select this local batch entry.
