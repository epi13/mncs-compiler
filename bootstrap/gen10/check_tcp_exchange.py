"""Drive two real MNCS applications over an ephemeral IPv4 loopback endpoint."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import selectors
import socket
import subprocess
import sys
import tempfile

cli, web, stdlib = (Path(p).resolve(strict=True) for p in sys.argv[1:])
expected = (b'HTTP/1.1 200 OK\r\nContent-Length: 15\r\nContent-Type: application/json\r\n'
            b'Connection: close\r\n\r\n{"status":"ok"}')
listen = "--grant-tcp-listen"
connect = "--grant-tcp-connect"


def command(name, *args):
    return [cli, "run-app", web / "examples/tcp" / (name + ".json"),
            "--library", web / "src", "--library", stdlib / "library",
            "--step-budget", "32000000", *args]


@contextmanager
def server(name="server"):
    process = subprocess.Popen(command(name, listen, "127.0.0.1:0"),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, bufsize=0)
    try:
        with selectors.DefaultSelector() as events:
            events.register(process.stderr, selectors.EVENT_READ)
            assert events.select(300), "listener admission timed out"
            ready = process.stderr.readline()
        prefix = b"mncs tcp_listen ready 127.0.0.1:"
        assert ready.startswith(prefix), ready[:500]
        port = int(ready[len(prefix):])
        assert 0 < port <= 65535
        yield process, port
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


with tempfile.TemporaryDirectory() as cache:
    os.environ["MNCS_NATIVE_APPLICATION_CACHE_DIR"] = cache
    for flags in [[], [connect, "127.0.0.1:1"], [listen, "0.0.0.0:0"],
                  [listen, "localhost:0"], [listen, "127.0.0.1:0", connect, "127.0.0.1:1"],
                  [listen, "127.0.0.1:0", "--grant-fs", "files=" + cache]]:
        r = subprocess.run(command("server", *flags), input=b"", capture_output=True, timeout=15)
        assert r.returncode == 2 and not r.stdout and b"tcp_listen ready" not in r.stderr, r.stderr
    with server() as (proc, port):
        r = subprocess.run(command("client", connect, f"127.0.0.1:{port}"),
                           input=b"", capture_output=True, timeout=90)
        assert r.returncode == 0 and r.stdout == expected, (r.stderr[:500], r.stdout[:200])
        assert proc.communicate(timeout=30) == (b"", b"") and proc.returncode == 0
        print("Two MNCS applications exchanged all 105 expected HTTP response bytes", flush=True)

    user = (b'HTTP/1.1 200 OK\r\nContent-Length: 11\r\nContent-Type: application/json\r\n'
            b'Connection: close\r\n\r\n{"id":"42"}')
    miss = (b'HTTP/1.1 404 Not Found\r\nContent-Length: 13\r\nContent-Type: application/json\r\n'
            b'Connection: close\r\n\r\n{"error":404}')
    for payload, answer in [(b"GET /users/42 HTTP/1.1\r\n\r\n", user),
                            (b"GET /nope HTTP/1.1\r\n\r\n", miss),
                            (bytes(1025), None)]:
        with server() as (proc, port):
            with socket.create_connection(("127.0.0.1", port), timeout=60) as peer:
                peer.sendall(payload[:3])
                peer.sendall(payload[3:])
                peer.shutdown(socket.SHUT_WR)
                with peer.makefile("rb") as stream:
                    response = stream.read(4097)
            out, err = proc.communicate(timeout=60)
            assert not out
            if answer is None:
                assert not response and proc.returncode == 3 and b"exceeds byte limit" in err
            else:
                assert response == answer and proc.returncode == 0, err[:500]
    print("Verified split writes, oversize refusal and six grant controls")

    # Reuse the unmodified Web applications. Only the receive contract changes.
    def framed(name, end, **changes):
        base = web / "examples/tcp"
        spec = json.loads((base / (name + ".json")).read_bytes())
        source = base / spec["source"]
        (Path(cache) / source.name).write_bytes(source.read_bytes())
        spec.update(tcp_frame_end=list(end), **changes)
        stem = Path(cache) / ("framed-" + name)
        stem.with_suffix(".json").write_text(json.dumps(spec))
        return str(stem)

    end = b"\r\n\r\n"
    request = b"GET /health HTTP/1.1\r\nHost: h" + end
    for marker, changes in [(b"", {}), (bytes(33), {}), (end, {"stdin_limit": 3}),
                             (end, {"tcp_exchange": None})]:
        bad = framed("server", marker, **changes)
        r = subprocess.run(command(bad, listen, "127.0.0.1:0"), input=b"",
                           capture_output=True, timeout=15)
        assert r.returncode == 2 and b"tcp_listen ready" not in r.stderr, r.stderr

    name = framed("server", end, stdin_limit=len(request))
    for payload, error in [(request, None), (request[:-1], b"incomplete TCP frame"),
                           (b"x" * len(request), b"exceeds byte limit")]:
        with server(name) as (proc, port):
            with socket.create_connection(("127.0.0.1", port), timeout=60) as peer:
                peer.sendall(payload[:-2])
                peer.sendall(payload[-2:])
                if error == b"incomplete TCP frame":
                    peer.shutdown(socket.SHUT_WR)
                # Success must not depend on EOF, even at the exact byte cap.
                with peer.makefile("rb") as stream:
                    response = stream.read(4097)
            out, err = proc.communicate(timeout=60)
            assert not out
            if error:
                assert not response and proc.returncode == 3 and error in err, err
            else:
                assert proc.returncode == 0 and response == expected, (err, response)

    # The connector also finishes before peer EOF. Include a binary marker
    # with overlapping prefixes and verify only the first frame is delivered.
    client = framed("client", b"\x00a\x00a")
    with socket.create_server(("127.0.0.1", 0)) as listener:
        listener.settimeout(120)
        endpoint = "127.0.0.1:" + str(listener.getsockname()[1])
        with subprocess.Popen(command(client, connect, endpoint), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                with listener.accept()[0] as peer:
                    peer.settimeout(60)
                    with peer.makefile("rb") as stream:
                        assert stream.read(4097) == request
                    peer.sendall(b"reply\x00a\x00a\x00a")
                    out, err = proc.communicate(timeout=15)
                    assert proc.returncode == 0 and out == b"reply\x00a\x00a", (out, err)
            finally:
                if proc.poll() is None:
                    proc.kill()
    print("Verified both framing directions, exact cap, truncation, overflow and descriptor refusals")
