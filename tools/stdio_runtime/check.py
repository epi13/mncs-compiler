"""Pipe tests for the native responder built with echo.mncs."""
import os
import select
import subprocess
import sys
import tempfile

exe = os.path.abspath(sys.argv[1])
msg = b"Content-Length: 2\r\n\r\n{}"
assert subprocess.run([exe], close_fds=True).returncode == 3
for suffix, code in [(b"", 0), (msg[:10], 2), (b"!", 2)]:
    with tempfile.TemporaryFile() as source:
        source.write(b"workspace")
        source.flush()
        with subprocess.Popen(["sh", "-c", 'exec "$1" 3<&"$2"', "stdio", exe, str(source.fileno())],
                              stdin=-1, stdout=-1, pass_fds=(source.fileno(),)) as child:
            try:
                child.stdin.write(msg[:3])
                child.stdin.flush()
                assert not select.select([child.stdout], [], [], 0.1)[0]
                child.stdin.write(msg[3:] + msg * 63)
                child.stdin.flush()
                received = bytearray()
                while len(received) < len(msg) * 64:
                    assert select.select([child.stdout], [], [], 5)[0]
                    data = os.read(child.stdout.fileno(), 4096)
                    assert data
                    received.extend(data)
                assert received == msg * 64
                child.stdin.write(suffix)
                child.stdin.close()
                assert child.wait(5) == code
                assert not child.stdout.read()
            finally:
                if child.poll() is None:
                    child.kill()
print("192 replies, clean EOF, truncation, malformed header and missing descriptor passed")
