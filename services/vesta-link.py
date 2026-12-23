"""One SSH stdio session, private Linux socket. No credentials and no command interface."""

import fcntl, os, socketserver, threading, sys, itertools, time
from pathlib import Path

DIR = Path("/run/vesta-login")
os.umask(0o007)
lock = open(DIR / "lock", "a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
path = DIR / "worker.sock"
path.unlink(missing_ok=True)
write = threading.Lock()
seq = itertools.count(1)
peers = {}
MAX = 20 * 1024 * 1024


def forward(i, line):
    with write:
        sys.stdout.buffer.write(str(i).encode() + b" " + line)
        sys.stdout.buffer.flush()


class Channel(socketserver.StreamRequestHandler):
    def handle(self):
        i = next(seq)
        self.connection.settimeout(1000)
        peers[i] = self.connection
        try:
            for line in iter(lambda: self.rfile.readline(MAX), b""):
                if not line.endswith(b"\n"):
                    break
                forward(i, line)
        except OSError:
            pass
        finally:
            peers.pop(i, None)
            forward(i, b"null\n")


with socketserver.ThreadingUnixStreamServer(str(path), Channel) as server:
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    last = time.monotonic()

    def timeout():
        while True:
            time.sleep(4)
            if time.monotonic() - last > 27:
                path.unlink(missing_ok=True)
                os._exit(1)

    threading.Thread(target=timeout, daemon=True).start()
    try:
        for line in sys.stdin.buffer:
            last = time.monotonic()
            i, body = line.split(b" ", 1)
            s = peers.get(int(i))
            if s:
                try:
                    s.sendall(body)
                except OSError:
                    pass
    finally:
        path.unlink(missing_ok=True)
