# Gen-10 structured publication

Use a fresh Stage-0 checkout of epi13/mncs-language at
`f06513c35583ab74258b360ca4a903d9b487f14f`. The Rust workspace was retired
from Language main. In Git Bash, from that checkout with the compiler
checkout alongside it, run

```bash
set -eu
git apply --cached ../compiler/bootstrap/gen10/windows-publication.patch
git show :crates/mncs-model/src/structured.rs > crates/mncs-model/src/structured.rs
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
../compiler/bootstrap/gen10/check-linux.sh ../mncs-stdlib/library
```

The script runs the explicitly selected live provider regression and
uses the rebuilt debug CLI for the MNCS probe. Only /usr/bin/printf
is granted to the probe. The probe checks exact captured bytes, exit
code and cleanup. A fast exit can still have Unknown lifecycle status
when the service ended before cgroup observation. This check does not
certify that readiness was observed. Existing installed runners require
a rebuild to receive the fix.
