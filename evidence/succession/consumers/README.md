# Gen 10 consumer controls

All nine invocations used the installed patched CLI identified in the
sibling lexer evidence. These are local operational baselines for future
replacement. They do not qualify a native substitute for the CLI.
The commands, CPU time, wall time, peak KiB and exits are in the time
records. Run the two Test commands from Compiler and the others from
the parent of the ecosystem repositories. The launcher hashes are
relative to that parent. These were working trees, including the refreshed
Test descriptor with interface 1175b29fd7bf443e7b7cce1d13a0cd76fae249800c046d0baf49409794c1ea82.

| Consumer and observed base | Exercise | Result |
| --- | --- | --- |
| Atlas e83047d82c4c | help and context | Compiler experimental |
| Environment fdd8b55ab370 | help and resolve | byte-identical Compiler context |
| Test 6c1367960471 | selection and global lexer | 5 and 10 passed, lexer receipt matches direct execution |
| Harness 791f198049c6 | routing acceptance | 1 passed |
| Doctor 004927171119 | lifecycle projection | 1 passed |
| Debug 2296f6ced51d | coherence | 1 passed |
| Fabric 5aa288285b8b | worker toolchain and handle source inspection only | resolves the installed tool, remote execution unknown |

## Successor boundary

The usage capture enumerates the installed command surface. The following
groups describe required behavior and current gaps.

* All six exercised launchers delegate to run-launcher. Native apps decide
  routing. The host still loads descriptors, checks interface identity,
  projects environment and rights, handles paths and forwards arguments.
  Atlas and Environment use run-app, including filesystem grants. Matching
  a printed projection alone cannot establish grant enforcement.
* Test, Harness, Doctor and Debug delegate to test. Their native suites
  own assertions. Discovery, impact selection, verification plans, limits,
  cache identity, evidence production and receipt verification remain CLI
  responsibilities. A substitute must reject stale and incomplete runs.
* Compiler uses call, run-app, process and structured effects. The native
  selector handles bounded suite requests. Python callers still consume a
  catalogue and exceptions. General call serialization, containment,
  process cleanup and structured filesystem effects remain external.
* Native source, lexer, parser, declaration, project, flow, SSA and VM
  modules implement slices of the frontend and lowering. The manifest,
  graph, identity, canonicalization, inventory, diagnostics, proof,
  translation and ABI commands lack a qualified equivalent end to end.
* Native C11, image and ELF code covers bounded inputs. Execution, backend
  comparison, conformance, experiments, studies, trace and observation
  commands still require the patched toolchain. Bundles, corpus, evidence,
  diff, syntax and candidate-evaluation commands also remain unqualified.
* Fabric selects the tool by platform and containment configuration in
  deploy/native/worker/toolchain.go and handle.go. A local install or
  an executable with the same name cannot establish remote parity.

Keep the current CLI independently selectable until the same real consumers
pass with its path unavailable, including denial, malformed-input and
resource-boundary checks. Repeat with new input and launcher identities
whenever a dependency, descriptor, route, grant or compiler changes.
