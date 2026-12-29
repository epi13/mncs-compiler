# CP-0042 — Private Windows console supervision

Profile 0.19. Open runtime and worker integration pressure.

The foreground terminal grant operates on a console attached by the
launcher. A worker that captures stdin and stdout through pipes cannot
supply that grant by adding a descriptor field alone. The editor needs
only its own foreground terminal and a scoped filesystem grant. The
worker must own allocation, child lifetime and independent observations.

## Reproduction and scope

The [Windows probe](../bootstrap/gen10/windows_terminal.mncs) acquires
the console, echoes U+00E9, then either releases or deliberately traps.
Compiler 0f51671 passed both paths in the private console step of
[Windows CI 52454079254](https://github.com/epi13/mncs-compiler/actions/runs/52454079254).
That CI driver uses host APIs. It establishes the guest contract only.

A bounded Fabric diagnostic against the installed build-652de54 reached
the launcher and returned exit 2 for unknown option `--grant-terminal`.
The worker reported execution and the diagnostic itself exited 1. No
editor was launched. The compiler installer at caa1b3d prepares compiler
0cb8363 with the terminal provider. Its two Windows preparations produced
the same patched source tree. This does not establish worker deployment.

## Acceptance

Use the MNCS-only worker path with a manifest-bound compiler, descriptor,
libraries and scratch directory. Bind the process tree and private console
to one expiring lease. Reject unsupported grants before execution. Never
inject input into a desktop or another session.

Follow Fabric 87d88ed (`development-pressure/gen10-private-console.md`)
and Write a07101b (`tests/fixtures/foreground.json`). Require fresh
sequenced frames and delivery counts, independent saved bytes, normal
exit and restoration of both modes. Exercise timeout, partial delivery,
stale observations and abnormal exit. Preserve uncertainty after lost
acknowledgement and never replay an edit to manufacture evidence.

## Pinned private console qualification, 2026-12-28

Fabric [7369f3d](https://github.com/epi13/mncs-fabric/commit/7369f3d76c07170af2c0f7ae73368bfbf84d0672)
preserves the failed save and successful edit observations. The successful
Collamore02 run used Write a07101b, Platform eafda05 and compiler d4e700e
with Windows runtime SHA-256
`ee564e7285bb297c327ea6b1075753daf2d967c95fac0982847371aceb9d4c64`.
The compiler requested write access when opening the existing file for
`fs_sync_at`. Both file barriers remained enabled. Windows directory sync
still reports unsupported when unavailable.

The first frame showed 0/11 Saved. Ctrl+E, ! and Ctrl+S gave 12/12 Saved.
Ctrl+Q exited normally. Both processes exited zero and the input/output
modes went from 503/3 through 424/7 back to 503/3. The independent file
read produced exactly `Hello world!` without a newline, matching Linux.
The initial and saved history entries contained 11 and 12 bytes respectively.

Replay Fabric 13b310e's `apps/check-console.json` with the two records in
`tests/fixtures/win-console` from 7369f3d, using the command in Fabric's
`docs/native-worker.md`. The saved observation SHA-256 is
`67ccd40c3b28df8f249da0e430a88961044d599e50fbfe0d11c585fd4b3f9b98`.

Compiler f042c50 replayed both observations. The checker accepted the
saved record with exit 0 and rejected the failed sync with exit 1.

This isolated SSH qualification has no Fabric dispatch ID. The installed
worker and compiler were unchanged. Authenticated dispatch, lease failure
handling and adversarial console cases remain open.
