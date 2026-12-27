# Single-target Fedora process binding

The existing process provider owns the systemd unit, deadline and cleanup.
This replaceable Linux adapter handles startup ordering, exec status and
concurrent pipe transport. The MNCS owner in mncs-vm/src/vm/process_stream.mncs
validates the results and supplies the release signal. Targets need no changes.

Build one binding per operator-reviewed absolute executable path. For example

```sh
clang -std=c11 -Wall -Wextra -Werror -DMNCS_PROGRAM='"/usr/bin/cat"' \
  tools/process_runtime/bind.c -o bound-cat
python3 tools/process_runtime/check.py "$VM_REPO" "$LANGUAGE_LIBRARY"
```

Grant the binding by exact path. Keep the binding and target immutable
during use. Require trusted callers, arguments, environment and target.
The binding forwards argv and inherits stdin. It does not interpret a
target path from the request. Use a new empty 0700 cwd matching fs_root.
The adapter and target share credentials and the workspace. The directory
is not an isolation boundary against malicious code. Account for both
processes and provide an outer deadline. Remove the directory after use.

Once the supervisor confirms containment it creates go containing byte 1.
Before release, the adapter waits at most 500 polls of 10 ms each. It
creates out and err exclusively, polls both pipes until EOF, and continues
draining after each 4096-byte prefix fills. Only a successful exec and
wait with completed transport produce a four-byte receipt on stdout.
The bytes are version 1, signal flag, exit value or signal number and
two overflow bits (1 stdout, 2 stderr). A failed exec produces no receipt.
The target status is independent of the adapter's successful exit.

The Fedora integration test checks twelve cases, including five separate
fast exits, exact-cap binary data, and 65536 stdout plus 131072 stderr
bytes with both prefixes checked. By default the MNCS consumer retrieves pages
after reap. For a live first block build with -DMNCS_LIVE and call transact(req,true).

The live binding holds the first nonempty read (or EOF for empty streams)
stable behind ready until the owner creates ack. The owner consumes
64-byte pages before release and checks that the final streams extend
those exact prefixes. The acknowledgement wait is bounded. The integration
test uses this mode and checks the effect ordering. This is one barrier
per invocation. Additional data drains concurrently through EOF.
