# Gen-10 structured publication

Use a fresh Stage-0 checkout of epi13/mncs-language at
`f06513c35583ab74258b360ca4a903d9b487f14f`. The Rust workspace was retired
from Language main. In Git Bash, from that checkout with the compiler
checkout alongside it, run

```bash
set -eu
git apply --cached ../compiler/bootstrap/gen10/windows-publication.patch
git apply --cached ../compiler/bootstrap/gen10/owned-admission.patch
for file in crates/mncs-model/src/structured.rs crates/mncs-cli/src/main.rs crates/mncs-embed/src/lib.rs crates/mncs-embed/tests/embedding.rs; do
    git show ":$file" > "$file"
done
cargo test --locked -p mncs-embed --test embedding owned_and_frozen_admission_agree -- --exact
cargo test --locked -p mncs-model --lib structured::tests
cargo build --locked -p mncs-cli
```

Applying against the index avoids machine-dependent CRLF conversion.
The compiled executable is target/debug/mncs.exe on Windows. See the
[Windows job](../../.github/workflows/windows-publication.yml) for the exact
Lineage and library revisions and the real destination regression.

The writer syncs and closes a unique temporary file in the destination
directory. Windows commits the same-volume rename with
[MoveFileExW](https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-movefileexw)
using REPLACE_EXISTING and WRITE_THROUGH. No copy/delete fallback is
permitted. Other systems retain the rename, parent sync and grant root
sync. Failed barriers propagate to the caller. Storage hardware and the
filesystem must honor flush requests. The tests exercise the API and
on-disk contents without simulating power loss.

## Linux literal process arguments

The archived Linux process provider passes an explicit argument vector
through systemd-run. Its default expansion can remove an argument such
as `$*` and substitute manager values for `${HOME}` before env -i runs.
The Linux patch disables expansion for the whole command, including
environment entries. It requires systemd-run with --expand-environment=no.
There is no retry with expansion enabled.

Use a fresh disposable checkout of the archive pinned above, separate
from the clean VM oracle. From that checkout on Linux with a user bus,
cgroup v2, Python 3 and jq, run

```bash
git apply ../compiler/bootstrap/gen10/windows-publication.patch
git apply ../compiler/bootstrap/gen10/linux-literal-process.patch
git apply ../compiler/bootstrap/gen10/owned-admission.patch
../compiler/bootstrap/gen10/check-linux.sh ../mncs-stdlib/library
```

The script runs both live provider regressions and uses the rebuilt
debug CLI for the MNCS probe. Only /usr/bin/printf is granted to MNCS.
The probe requires Exited, containment, exact bytes, a successful exit
code, launcher reap and cleanup. Installed runners require a rebuild.

The Linux service first runs /usr/bin/cat on a fresh 0600 FIFO under
the operator's private /run/user/UID directory. The provider waits for
the matching loaded unit in start-pre and its cgroup.events file, then
opens and closes the FIFO writer to release the reader. The target
inherits the original streams. A nonblocking writer cannot release a
missing reader. The provider stops trying at the earlier of the request
deadline or two seconds. TimeoutStartSec bounds a stalled reader even
if the provider exits. The gate is unlinked on scope exit. A hard crash
can leave a stale FIFO until the runtime directory is retired. Names
are unique per unit and creation refuses collisions. As with the user
bus itself, other processes running as the operator must be trusted.
No late unit lookup alone establishes readiness.

## Owned backend admission

The pinned bootstrap previously serialized each freshly compiled backend
as JSON and immediately deserialized it for admission. The CLI now releases
the frontend and unused compiler emissions before moving the backend into
the same validator used by frozen JSON. Both paths check callable uniqueness,
artifact identity and legacy normalization. The compilation request and
cache wire format are unchanged. This patch affects bootstrap memory use.
It still requires the reference compiler.
