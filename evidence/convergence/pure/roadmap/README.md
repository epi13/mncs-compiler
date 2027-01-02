# Roadmap projection and stale subject repair

The [native projector](../../../../tools/roadmap/README.md) replaces tools/project_gen8_milestones.py. On the intent and evidence from the parent of dad1f40, it produced both original dad1f40 files exactly. On 8eac826 it matched both files produced by running the previous Python command in an isolated checkout. The project purpose had changed in c0a19ce. The two Gen 8 proofs still addressed the former intent. Only the two subject hashes and their derived receipt identities changed. The current intent, conformance entry, fixed point and qualification inputs did not change.

| Input | Canonical subject SHA-256 |
|---|---|
| Before initial projection, after adding milestones | 10acd0469ca603bf7dd8f84e65afd857efea79f0e3cf11c4457536bd82b5ff04 |
| Current purpose | db75c70a29b4fe908d8ccd621120e0333709cac1ce198d02115d09388baedef9 |
| Initial word Experimental changed to Changed | 958a08cc83a89da20fb3df8b53d249760a1f4c2a08c818c0cf951c879eba4ef0 |

The third subject matched the independently sorted compact JSON digest. Reapplying to the current result reproduced both files. The evidence file measured 2,087 bytes and SHA-256 9c4aee9832fde673556f82b7bfad566121a705488065d8db4dd0de093660982c. Intent measured 1,122 bytes and SHA-256 2ed3daf3ccfccd5a055e556141fc2296c4a10ab5dd42193c83b67fbbee514ed2.

A duplicate entry key and missing milestones each returned 5. Substitution of the fixed point for the qualification returned 4. A prepopulated output directory returned 2. All four had empty stdout and created no files. The no-grant control passed nested ordering, punctuation in strings, pretty-print round trip and duplicate-key rejection. This rebinds existing evidence only. It does not rerun the Gen 8 compiler or qualify a new compiler generation.
