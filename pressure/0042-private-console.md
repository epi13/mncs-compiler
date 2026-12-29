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
