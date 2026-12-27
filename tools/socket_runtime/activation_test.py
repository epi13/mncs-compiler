"""Cross-process test of connected socket activation and compiled MNCS payload I/O."""
from pathlib import Path
import hashlib
import socket
import ssl
import subprocess


def pin(name):
    der = ssl.PEM_cert_to_DER_cert(Path(name + ".crt").read_text())
    return hashlib.sha256(der).hexdigest()


def check(tls, message, expected):
    with socket.socket(socket.AF_INET if tls else socket.AF_UNIX) as listener:
        endpoint = ("127.0.0.1", 0) if tls else str(Path.cwd()/"test.sock")
        listener.bind(endpoint)
        listener.listen(1)
        listener.settimeout(4)
        host, port = listener.getsockname() if tls else (endpoint, None)
        client = ["./request", host, "3000"]
        server = ["./serve-test", "3000"]
        if tls:
            client.extend([str(port), "ca.crt", "client.crt", "client.key", pin("server")])
            server.extend(["ca.crt", "server.crt", "server.key", pin("client")])
        server.append("1")
        with subprocess.Popen(client, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            child.stdin.write(message)
            child.stdin.close()
            with listener.accept()[0] as stream:
                result = subprocess.run(server, stdin=stream, timeout=5)
            reply = child.stdout.read()
            child.wait(timeout=5)
            if reply != expected or result.returncode != (0 if expected else 6):
                raise RuntimeError("unexpected handler response")
            if (child.returncode == 0) != bool(expected):
                raise RuntimeError("unexpected client status")
        if not tls:
            Path(endpoint).unlink()


for mutual_tls in (False, True):
    check(mutual_tls, b"ping", b"pong")
    check(mutual_tls, b"invalid", b"")
print("PASS compiled MNCS request handler on Unix and mutual TLS")

for tls in (False, True):
    for size in (131073, 2097152 if tls else 4194304):
        check(tls, b"A"*size, b"A"*size)

caller, accepted = socket.socketpair()
with caller, accepted:
    caller.settimeout(3)
    with subprocess.Popen(["./serve-test","2000","2"], stdin=accepted) as service:
        accepted.close()
        for msg, reply in [(b"ping",b"pong"),(b"?",b"\x01")]:
            for b in len(msg).to_bytes(4,"big")+msg:
                caller.sendall(bytes([b]))
            expected=len(reply).to_bytes(4,"big")+reply
            # A timeout puts the fd in nonblocking mode. Even MSG_WAITALL
            # can return just the length prefix before the body is written.
            received = bytearray()
            while len(received) < len(expected):
                part = caller.recv(len(expected) - len(received))
                if not part:
                    raise RuntimeError("truncated persistent response")
                received.extend(part)
            if received != expected:
                raise RuntimeError("bad persistent response")
        if service.wait(timeout=4):
            raise RuntimeError("service failed")
print("PASS paged transfer, byte fragmentation and two-frame state continuity")

# A raw TCP connection cannot claim to be a peer-credential Unix socket.
with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    with socket.create_connection(listener.getsockname(),timeout=2) as raw:
        with listener.accept()[0] as inbound:
            result = subprocess.run(["./serve-test", "500", "1"], stdin=inbound, timeout=3)
            if result.returncode != 4:
                raise RuntimeError("plaintext TCP downgrade was not refused")
print("PASS full channel limits and plaintext TCP refusal")
