# Direct source qualification on Fedora AMD64

The MNCS application in tools/source_qualification replaces the 44-line
tools/test_source_image.sh at ad1f5d171b6f75495d5c0383efe79c2b4c2f6091.
Its ten-row pin table carries forward all original independent payload
pins. The SHA-256 of that ordered table is embedded in the application.
See the direct entry qualification in docs/NATIVE-CONSUMERS.md for replay.

## Observed comparisons

* The original shell gate passed all ten pins via both the raw descriptor
  compiler and the direct files compiler in constructor-binary64.json
  (default profile). Missing target and existing output both failed.
* With neither shell script in the staged application tree the new gate
  printed `10 passed` and exited 0. It refused the missing target with no
  publication, refused the duplicate pair and verified the original pair
  after the overwrite attempt. It checked each file's header, recomputed
  the SHA-256 of its payload, compared this with both the embedded and
  independent pins, and checked the compiler's printed pin. A second
  successful run gave identical file hashes. Empty stdin returned 2 with
  diagnostic P and an empty output directory.
* The existing binary64 checker exercised the source profile from
  constructor-binary64.json against the emitter from binary64-magnitude.json.
  Its staged direct invocation with no shell driver present and the
  original raw invocation produced identical output, including 90 pin
  fields. SHA-256 of both reports was
  986608728a52aac30fef892db85d3ae5daa0c67e1f11a8ea02fbd6a4288f9bb3.
  SelfRebuild.test_binary64_constructor_profiles_and_guards passed.

The retired shell gate's live route no longer requires the 69-line shell
serializer. That file remains a historical input to the shallow-checkout
lineage check, paged-index replay and the separately selectable raw
binary64 comparison. The direct binary64 check itself still uses Python.
The direct compiler still has a C file adapter. The MNCS application
requires an explicitly granted executable, a fresh directory and a
writable process gate. The read-only sandbox refused process startup.
An approved run outside it used the same grants and a new private root.
These are existing pinned executables, not a new producer build.

## Inputs and results

Stdlib was ad3b70085ac387d6e3eb2ab045fd172603ef7706. The independent
fixture inputs are from the retained gen10-ready-20261227 inputs plus
the tracked unsplit pair. All digests below are SHA-256.

```
e22230833c80c2d29c62f81110a5737aa885bcb06fb6d4c1c6b61e86a1f77af9  mncs-gen10
4250d55d9ae17c3f38e6e14615c69d858e30654c7b10ec0d5908d27a339c8e08  float143/default/files
6aad6625549168962bec107484b8f82cef071a809da7dba7960e43b6a2ba0712  float143/default/raw
bbcbac26069b22ce29c8ae1cad58bb73a21c006dd7135496cdfa45f351188da8  float143/final/files
08e89fbe2fda7f34298722ce23357ed58f3d1ec2c9809fd0c3168195783bfbd8  float143/final/raw
c3be9bc1d44e740b5d4d3e18e21dc88e9cf933c5a43ecfae7d0115cd2a2c61b7  magnitude201/emit
1f5772f81ae313ae2e7170348a86a6ac6604f3951cd91930c65a94f02aa17d64  inputs/children.mncs
6043a3aa2be1c664fa7004cc68f1d28874df261cc4834c47b89d99dbba35b4f4  inputs/process.mncs
0b9db5f45c3e9079fd57c947845b640dcd9e67ca39f2acec42d7fe925451062d  inputs/process_live.mncs
809249d91b1143dc5f270cf396df5a18e02ff59c9b9a3f33ba2b1753ad7120bf  inputs/fs_durable.mncs
c7f471844c715477235b55d93f12576909dad5d2693407b6bb1f4512efef8083  tests/fixtures/gen10_process_pair.mncs
cf555defdcdb83812ff9267ae8852038b231e8c0c7d52b053d27bdb4ba3ca762  tools/source_qualification/pins.txt
bc905d864ccd55be61cadb181ec158eec611fee4d5aa4351ac19486f902444b0  published/0
e454d89689d47f6de7b1e11175c401a58ef7aaf4174e97e0cd4a974409e314f1  published/1
ef7fb7939f8eaddd152029e763cbbfdef2b9cbe5bd0a403d2d221d7cb080b960  published/2
52c2f637513c5a6960f5ab122c26ff0e2dc08a02b4da80cd1a86f5e974ee63d9  published/3
def3e1b9f1880020f178143690815b3057f68c2508d8af7584d7cfd4da193d64  published/4
bd14cab69b4b1a2a3b2b7a84e98aaf6e546bc0d379955e1a09d4c544e6d4d231  published/5
2ccf4cf6ec044fcea8bce08c45118981c18be836f8c484d7e19e5e0336b0d384  published/6
1b89b73d8168c8ec69203c6ae52bff80ff750a6ba6625c9de0ec9b906972be23  published/7
1910f0b506adff87f6d94ec5e8406bce3370620214b003dc7b59757192f13a7d  published/8
94100d33e760200667d64fe2411d0d7a92a585388734bb4eb140c0628ddf1310  published/9
```

## Compact literal gate

The 48-line Python fixture generator and binary validator
tools/check_compact_literals.py passed on the retained literals213/files
before removal. Its replacement in compact.mncs imports the direct
qualification module under lib/compiler to share the refusal and sealed
image checks. No Python or shell driver was staged for either MNCS gate.
The documented no-cache runs returned 4 passed and 10 passed with exit 0.
The ten source images were identical to the earlier run. The four generated
sources and three compact images were identical across two runs.

The 64-addition results matched both prior-64 binary files byte for byte.
The 65-distinct case returned 1 with no output. The 65-repeated case
retained one literal and all 65 additions matched the expected compact
instruction bytes. Using the older float143/default/files instead exposed
an eager stdout index on refusal. The corrected gate checks length before
indexing and exits 1 with diagnostic 2 for that compiler, with the third
image absent. No comparison pins changed.

```
fe9ceb8ec15c3d145675abe39de1df18468ff70bc7a24dc301f24225de81d120  tools/source_qualification/app.json
e6378c046e027fd89662e41d18e387139b848bd2710face0ebcb8e5ec28e9f39  tools/source_qualification/lib/compiler/source_qualification.mncs
2d9a00c1950adde1d83807de160986eac77a377b804a2d6d67d0a68ea0f3d9d6  tools/source_qualification/compact.json
350d15e7a11d37cdcef4fd833465ab54ba5167a5c84f8db2f7f6f5aaca38fd55  tools/source_qualification/compact.mncs
a4846ed3498715321e24598fc6662a8cbf53e1cca563cc103d78550cd94d66ee  literals213/files
613ff1e39a21d286e7ac73a81d315363cfc9c8a3cfbaad1bc4b1a1d981edbfae  compact/0
42e66fb11f349af52d1b52671c00247ddc369dfeda0a5cd555f8e5ccb831d9c3  compact/1
5adaf9109adedc8938eed0cccfff04efa94054674922609dd1a839fe7e3d5ebd  compact/2
1fdca5a605c929458facaa197b5147c6d42429c21703ea28b4a6d459f3d187b1  compact/a.mncs
a90077bf8fe33053d03fda19d47f3596465b7f3f1cfb14e397884ea2db9c0958  compact/b.mncs
c003ebb21ddd7a721539204b67b4c677572e162b719447f5c7407826615cbf89  compact/c.mncs
b1e5b4cb56ccc6b5f35cb4deeaf8d01379c07593a20a50bcb36686b8ab4bcd15  compact/d.mncs
```

## Raw snapshot construction and admission

The 58-line tools/test_full_image.py previously invoked emit_full_image.emit,
gen9.project_snapshot and the project_input.elf helper. Its replacement
full.mncs invokes the existing project_wire.snapshot, project_wire.identity
and artifact_digest code in process. Two source snapshots supply the
seven requests. It checks all former table and operation conditions,
requires exact operation order and verifies every payload against the
independent pins. The JSON report binds each file digest to the same
bytes used to construct the request. The raw compiler is the only program
granted to this application.

The prior Python gate ran at 593c306 with the verified project_input.elf
and the journal image compiler. Its 3,278-byte stdout and both no-cache
MNCS runs matched full-image-report.json byte for byte. All seven request
files and all seven images also matched the retained gen10-journal-20261227
requests and images by cmp. The private roots matched between the two
MNCS runs. Request indices follow the same order as images 0 through 6
above. See the first reproduction command in docs/NATIVE-CONSUMERS.md.

The isolated tree held only full.json, full.mncs, the shared qualification
module, pins.txt, project_wire.mncs and artifact_digest.mncs. Stdlib was
supplied separately. No Python adapter, helper ELF, archive, shell driver
or C toolchain was staged. A missing PATH stopped the runtime at systemd-run.
A launcher PATH limited to systemd-run, systemctl, env and cat passed.
The raw compiler itself received an empty environment. The process gate
still requires a writable private runtime directory.

A renamed process_live input returned 1 (G) without staging requests.
The older JSON-envelope compiler returned an envelope for the first case.
The new raw-only gate rejected it with exit 1 (S). Neither failure
published a partial report. The old Python suite also failed to complete
against this older compiler. The independent emit_full_image.py command
and JSON transport tests remain available for other profiles. This change
does not retire general artifact packaging or the initial compiler build.
The fixture gate accepts at most sixteen 1 KiB pages per source group.
A failed run can leave diagnostic artifacts in its private directory.

```
dc8d0f3359d3029b56e9cacb129a19ea8cd078986e87101b229ce6e9f50f604f  tools/source_qualification/full.json
b1e4a3f5b86143233ffc3ba89fd4fdb24742af6d01efa9015cae10d002d78b30  tools/source_qualification/full.mncs
37560a439cde95b0e7ef6c88cf54742a5b0c200b526ff20ae4b1caa5a9cd43e4  src/compiler/artifact_digest.mncs
632730c534bb1de1d9553b40c9034444139b60ea240e87c15174335490a7dab0  src/compiler/project_wire.mncs
69498f81241d6fa0ce4cfb4e3ce41cd79769b89094c2c0563d2d54cc95b69fdb  .build/gen9/project_input.elf
90ab6efd17f3c13567ae728f2fa2eae85d9737fa6d9d7361fb47f288bdda129b  gen10-journal-20261227/image-compiler
fc3e7d7ed57307ec2da2a7476e7aad9c6639c7c2fa5b623b9a62aa23b4b34a36  gen10-full-consumers-20261227/bin/image-compiler
e3c769e9b3ab1758590de60aa20847661dcda051e88a19226710a72d1e0c6899  evidence/convergence/full-image-report.json
0732001fd1be4aef4287d1d0bf0c19e6f5d871f7ce09b8424cf912eb7d3d69ac  requests/r0
46d6bfa05532c6dc1924d0be05ef409972b181bdb986488da0c410be83b4fc41  requests/r1
4518fbbc8966d698828717c748f19685cb838346a53aebd4a74d927cbde9cfbd  requests/r2
8677e461161246fa75f353eb54bdfc33277808287bdae679fb27be41edf5d2ce  requests/r3
9729a3008780a95b92a1976ae422d6c4cc55c60f47cf5631572968d60a26955d  requests/r4
b6826fcf87e26a2bde4d565aae6704e2f4e8b35eb72e9331221a0a8e0e3d33a3  requests/r5
5b1537d6536828048a9d0d33b43ade25a9420ba4d236d8855c576cb72b79e4da  requests/r6
```
