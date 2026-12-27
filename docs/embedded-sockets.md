# Embedded socket provider v1

The Linux C11 target can run a native MNCS frame state machine and an optional
MNCS request handler. It uses the existing trusted embedded entry ABI. The
compiler and tests use Python at build time. The resulting executables require
Linux, libc and OpenSSL 3 at runtime. No interpreter, external command, VM or
TLS proxy runs in the request path. Ordinary profile 0.19 HostCall admission
rules are unchanged.

## Build and verify

From the compiler checkout with Gen-10 stage3, the VM admission tool, a C11
compiler, OpenSSL development files and adjacent Platform and Fabric checkouts:

```sh
python3 tools/build_socket.py --vm ../mncs-vm/target/release/mncs-vm \
  --target mncs:0.2:function:mncs.fabric.socket.v1::socket_step \
  --check --output /tmp/mncs-request \
  ../mncs-platform/src/platform/net_transport.mncs ../mncs-fabric/src/fabric/socket.mncs
```

Use a new output path. To build a responder, also pass
`--handler mncs:0.2:function:mncs.socket.test.v1::handle --handler-source tools/socket_runtime/handler.mncs`.
Replace the test module with your application. Pass dependencies first using
repeated handler-source arguments. Both targets go through Gen-10 and canonical
VM admission before C11 emission. Check mode generates disposable certificates
and exercises real loopback TCP and Unix sockets in a private temporary directory.

## Grant and call interface

The invoking host is trusted. It selects the executable, maximum lifetime,
endpoint, key files and current expected peer pin. Keep pins and paths outside
request data. Use a supervisor to bound memory, CPU, open connections and wall
time, including handler computation, local file access and standard I/O.
Only compile trusted modules. The native process has the authority of its OS
account. The application receives byte views, never descriptors or keys.

| Executable | Arguments |
| --- | --- |
| Request, Unix | ABSOLUTE_PATH MS |
| Request, TCP | NUMERIC_IP MS PORT CA_FILE CERT_FILE KEY_FILE PEER_SHA256_HEX |
| Responder, Unix | MS FRAMES |
| Responder, TCP | MS CA_FILE CERT_FILE KEY_FILE PEER_SHA256_HEX FRAMES |

The client takes one raw payload on stdin through EOF and returns one raw reply
on stdout. Require exit zero before consuming it. On failure discard all output.
The responder takes a connected stream on fd 0, for example via socket
activation with Accept=yes and StandardInput=socket. Send stdout and stderr
to a private journal. The supervisor owns the listener and socket path. Pass
the exact number of exchanges (1–1024). Each connection has isolated state.
Application replies travel only over fd 0. No endpoint is opened by default.

Unix streams require a matching effective UID from SO_PEERCRED. Protect the socket
directory and enforce operation-specific authorization independently. TCP uses
mutual TLS 1.2 or later, a configured trust root and the exact SHA-256 hash
of the DER leaf certificate (64 lowercase hexadecimal digits) in both directions.
No plaintext downgrade, DNS selection, system trust fallback or anonymous peer.
The host must check enrollment and revocation and terminate sessions on trust
changes. A pin alone does not confer application authority.

## Embedded ABI

The transport entry takes five u64 values (channel, intent, phase, size,
remaining milliseconds) and returns a u64 command. See Platform
`next_socket_effect`. The provider checks the expected command and capacity
before every transfer. The four-byte length prefix is big endian. A single
monotonic deadline covers connect or accept, authentication and the first
exchange. Each subsequent exchange has a fresh deadline. The Fabric policy
allows 1–120000 ms. Interruptions and partial reads never reset it. On a
partial failure close the stream. Never infer whether a job ran from socket
success or failure. The library also provides deadline-bound nonblocking
accept and a 32-stream poll set with TLS-buffer awareness.

A handler takes two bounded 4096-byte views and a u64 event. It returns a record
with the fields and types in `tools/socket_runtime/handler.mncs`. Event 1 is an
intermediate page, 2 the final page and 3 an empty continuation to drain output.
The initial state is empty. Returned state is copied across pages and frames.
Output is buffered until the whole frame succeeds. Set ok false to refuse.
Set more only on the final page or a drain event. Continuing drains must make
progress. An empty final reply is refused. Each frame has at most 2048 steps.
The adapter copies borrowed spans and releases the temporary arena after each
call. No C pointer or per-call allocation survives as handler state.
