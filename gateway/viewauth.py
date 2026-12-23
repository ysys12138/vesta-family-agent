"""Short-lived read-only codes issued exclusively to the authenticated phone."""

import hmac
import secrets
import threading
import time


class Access:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = None
        self.sessions = {}

    def issue(self):
        with self.lock:
            code = f"{secrets.randbelow(100_000_000):08d}"
            self.pending = (code, time.monotonic() + 120, 5)
            return code

    def allow(self, op, key):
        now = time.monotonic()
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            if (
                not isinstance(key, str)
                or not key.isascii()
                or not key
                or len(key) > 80
            ):
                return False
            if op == "login":
                if not self.pending:
                    return False
                code, expiry, n = self.pending
                if now >= expiry:
                    self.pending = None
                    return False
                if not hmac.compare_digest(code, key):
                    self.pending = (code, expiry, n - 1) if n > 1 else None
                    return False
                self.pending = None
                secret = secrets.token_urlsafe(32)
                if len(self.sessions) >= 4:
                    self.sessions.pop(next(iter(self.sessions)))
                self.sessions[secret] = now + 900
                return secret
            if key not in self.sessions:
                return False
            if op == "logout":
                self.sessions.pop(key)
            return op in ("read", "logout")

    def revoke(self):
        with self.lock:
            self.pending = None
            self.sessions.clear()
