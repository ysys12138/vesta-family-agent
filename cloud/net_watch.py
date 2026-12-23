"""Direct, credential-free OpenAI health check shared by the timer and workers."""

import http.client
import os
from pathlib import Path
import tempfile
import threading
import time

STATE = Path("/run/vesta-route/provider")
MAX_AGE = 45
INTERVAL = 15
_lock = threading.Lock()
_local = None


def reachable():
    """Check the actual TLS endpoint, without credentials, prompts or redirects."""
    conn = http.client.HTTPSConnection("api.openai.com", timeout=3)
    try:
        conn.request("GET", "/v1/models", headers={"Connection": "close"})
        with conn.getresponse() as response:
            # Anonymous 401 is expected. A rate limit isn't a network outage.
            return response.status in (200, 401, 429)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def probe():
    # Avoid moving a conversation to another provider on a single dropped probe.
    return "openai" if reachable() or reachable() else "aliyun"


def current():
    """Read the last complete sample or probe locally when the timer is absent."""
    global _local
    try:
        with STATE.open(encoding="ascii") as file:
            age = time.time() - os.fstat(file.fileno()).st_mtime
            provider = file.read(16).strip()
        if 0 <= age <= MAX_AGE and provider in ("openai", "aliyun"):
            return provider
    except (OSError, UnicodeError):
        pass
    with _lock:
        if _local is None or time.monotonic() >= _local[0]:
            provider = probe()
            _local = time.monotonic() + INTERVAL, provider
        return _local[1]


def refresh():
    provider = probe()
    # The systemd unit owns this directory. Readers never see a partial write.
    with tempfile.NamedTemporaryFile(dir=STATE.parent, delete=False) as tmp:
        tmp.write((provider + "\n").encode("ascii"))
        os.fchmod(tmp.fileno(), 0o644)
    try:
        os.replace(tmp.name, STATE)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return provider


if __name__ == "__main__":
    print("vesta-network", refresh(), flush=True)
