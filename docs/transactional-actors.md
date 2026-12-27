# Linux transactional actor provider

The offline build_actor.py entry point checks the Gen-10 socket policy and
six-word event reducer with the canonical VM and emits C11 objects. The
trusted schema supplies the input and output tables and transition triggers.
It runs under a single writer with full WAL synchronization. Input contains
event kind, pinned peer, connection generation and canonical JSON. Output
contains a frame and a wait flag. Event numbers are boot (0), local (1),
admin (2), TLS open/message/disconnect (3–5), outbound poll/reply/failure
(6–8) and local ticket poll (9). No peer supplies SQL or filesystem paths.

This experimental Linux provider uses OpenSSL, json-c 0.17 and SQLite 3.45+
with development headers, POSIX threads and a C11 compiler. Endpoint names
and the grant layout currently follow the Fabric deployment. This is an OS
and storage provider with compiled MNCS policy, not a self-hosting claim.
The integration fixture lives in Fabric's maintenance checkout. It exercises
mutual TLS, replay, authorization, transfer and restart against the ELF.

The actor also requires GLib 2.68+ for timezone conversion. On Fedora install
glib2-devel. The random_token scalar uses OpenSSL's cryptographic RNG and is
never marked deterministic. The public_key scalar admits canonical public
SubjectPublicKeyInfo only. Event 10 looks up a CA-verified peer public key
when no static leaf pin matches. It must return one authorized name before
application data may be read. The basic socket adapters still require their
configured pin. Dynamic authorization is opt-in for the actor listener.
