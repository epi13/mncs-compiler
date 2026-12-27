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
