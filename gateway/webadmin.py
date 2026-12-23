"""Administrator login with a local signing key, revocable opaque browser sessions."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from http.cookies import SimpleCookie

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

ORIGIN = os.getenv("VESTA_ORIGIN", "https://vesta.example.invalid").rstrip("/")
ENDPOINT = "/vesta/show/admin"
COOKIE = "__Secure-vesta-admin"
YEAR = 365 * 86400
SESSION = 12 * 3600


class Admin:
    def __init__(self, pubfile=None, db=None):
        self.db = db or "/var/lib/vesta-web/sessions.sqlite"
        pem = Path(
            pubfile or Path(os.environ["CREDENTIALS_DIRECTORY"]) / "admin-public"
        ).read_bytes()
        self.key = serialization.load_pem_public_key(pem)
        self.identity = hashlib.sha256(pem).hexdigest()
        self.lock = threading.Lock()
        self.challenges = {}
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute(
                "create table if not exists sessions(id text primary key, owner text, expiry integer, remember integer)"
            )
            c.execute(
                "delete from sessions where expiry<=? or owner!=?",
                (time.time(), self.identity),
            )

    def issue(self):
        with self.lock:
            now = time.monotonic()
            self.challenges = {k: v for k, v in self.challenges.items() if v > now}
            if len(self.challenges) >= 256:
                self.challenges.pop(next(iter(self.challenges)))
            token = secrets.token_urlsafe(32)
            self.challenges[token] = now + 90
            return token

    def login(self, data):
        nonce = data.get("challenge")
        sig = data.get("signature")
        keep = data.get("remember") is True
        if not isinstance(nonce, str) or not isinstance(sig, str):
            return None
        with self.lock:
            if self.challenges.pop(nonce, 0) <= time.monotonic():
                return None
            try:
                raw = base64.b64decode(sig, validate=True)
                if len(raw) != 64:
                    return None
                der = utils.encode_dss_signature(
                    int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
                )
                proof = f"VESTA-ADMIN-V1\n{ORIGIN}\n{nonce}\n{int(keep)}".encode()
                self.key.verify(der, proof, ec.ECDSA(hashes.SHA256()))
            except (ValueError, InvalidSignature):
                return None
            token = secrets.token_urlsafe(32)
            with closing(sqlite3.connect(self.db, timeout=3)) as c, c:
                c.execute("delete from sessions where expiry<=?", (time.time(),))
                c.execute(
                    "delete from sessions where id in (select id from sessions order by expiry desc limit -1 offset 15)"
                )
                c.execute(
                    "insert into sessions values(?,?,?,?)",
                    (
                        self.digest(token),
                        self.identity,
                        int(time.time()) + (YEAR if keep else SESSION),
                        int(keep),
                    ),
                )
            return token, keep

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def check(self, token, op):
        if not re.fullmatch("[a-zA-Z0-9_-]{43}", token):
            return None
        sid = self.digest(token)
        with self.lock, closing(sqlite3.connect(self.db, timeout=3)) as c, c:
            row = c.execute(
                "select remember,expiry from sessions where id=? and owner=? and expiry>?",
                (sid, self.identity, time.time()),
            ).fetchone()
            if not row:
                return None
            if op == "logout":
                c.execute("delete from sessions where id=?", (sid,))
            elif op == "logout_all":
                c.execute("delete from sessions")
                self.challenges.clear()
            elif row[0] and op == "resume":
                c.execute(
                    "update sessions set expiry=? where id=?",
                    (int(time.time()) + YEAR, sid),
                )
            return bool(row[0])

    def revoke(self):
        with self.lock, closing(sqlite3.connect(self.db)) as c, c:
            self.challenges.clear()
            c.execute("delete from sessions")

    @staticmethod
    def cookie(token, remember=False):
        age = "; Max-Age=0" if not token else f"; Max-Age={YEAR}" if remember else ""
        return (
            f"{COOKIE}={token}; Path={ENDPOINT}; Secure; HttpOnly; SameSite=Strict{age}"
        )

    def dispatch(self, headers, data, view, talk):
        if not isinstance(data, dict):
            return 400, {}, None
        op = data.get("op")
        if op == "challenge":
            return 200, {"challenge": self.issue()}, None
        if op == "login":
            login = self.login(data)
            if not login:
                return 401, {}, None
            return 200, {"ok": True}, self.cookie(*login)
        jar = SimpleCookie()
        jar.load(headers.get("Cookie", ""))
        token = jar[COOKIE].value if COOKIE in jar else ""
        keep = self.check(token, op)
        if keep is None:
            if op == "resume":
                return 200, {"ok": False}, None
            return 401, {}, None
        if op in ("logout", "logout_all"):
            return 200, {"ok": True}, self.cookie("")
        if op == "resume":
            return 200, {"ok": True}, self.cookie(token, keep) if keep else None
        if op == "read":
            snapshot = view(dict(event="view", admin=True), 3)
            if "people" not in snapshot:
                return 503, {}, None
            return 200, snapshot, None
        if op == "result":
            ticket = data.get("ticket")
            if type(ticket) != int or not 0 < ticket < 2**53:
                return 400, {}, None
            return 200, view(dict(event="result", ticket=ticket), 4), None
        if op != "chat":
            return 400, {}, None
        text = data.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 32768:
            return 400, {}, None
        text = text.strip()
        if re.search(
            r"vesta-iphone-v1\.|vesta-admin-v1\.|-----BEGIN [A-Z ]*PRIVATE KEY|sk-[a-zA-Z0-9_-]{16,}",
            text,
            re.I,
        ):
            return 400, {"error": "private_key"}, None
        if text.strip(" 。?!？！") in (
            "观测码",
            "获取观测码",
            "网页登录码",
            "退出所有观测",
        ):
            return 400, {"error": "phone_only"}, None
        code, reply = talk(text)
        # Exact host reports should not enter shared dialogue memory.
        if code == 200 and reply.startswith("【管理操作】"):
            return 200, {"answer": reply}, None
        if code == 200:
            try:
                view(
                    dict(event="record", text=text, reply=reply, source="web"),
                    1.5,
                )
            except Exception:
                pass
        m = re.match(r"^主智能体正在处理，编号(\d+)。", reply)
        if m and code == 200:
            return code, {"ticket": int(m[1])}, None
        return code, {"answer": reply}, None

    def serve(self, handler, n, view, talk):
        if (
            handler.headers.get("Origin") != ORIGIN
            or handler.headers.get("X-Vesta-View") != "1"
            or handler.headers.get_content_type() != "application/json"
            or not 0 < n <= 262144
        ):
            return handler.send_error(403)
        try:
            data = json.loads(handler.rfile.read(n))
            code, response, cookie = self.dispatch(handler.headers, data, view, talk)
        except Exception:
            code, response, cookie = 503, {}, None
        body = json.dumps(response, ensure_ascii=False).encode()
        handler.send_response(code)
        if cookie:
            handler.send_header("Set-Cookie", cookie)
        handler.send_header("Cache-Control", "private, no-store, max-age=0")
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
