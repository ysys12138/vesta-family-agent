"""Credential-free, unprivileged host I/O. Run by systemd with connected stdio."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import sys
from contextlib import contextmanager
import fcntl

POLICY = Path(__file__).with_name("vesta-files.deny")
LIMIT = 65536
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
SENSITIVE = (
    ".key",
    ".pem",
    ".p12",
    ".pfx",
    ".env",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".kdbx",
    ".cred",
    ".jks",
)


def check(path, denied):
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or len(path) > 1024
        or any(not c.isprintable() for c in path)
    ):
        raise ValueError
    parts = path.split("/")[1:]
    if any(
        not p or p.startswith(".") or p.lower().endswith(SENSITIVE) for p in parts
    ) or any(path == d or path.startswith(d + "/") for d in denied):
        raise PermissionError
    return parts


@contextmanager
def directory(parts):
    fd = os.open("/", DIRECTORY)
    try:
        for part in parts:
            nxt = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = nxt
        yield fd
    finally:
        os.close(fd)


def regular(st):
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > LIMIT:
        raise PermissionError


def readfile(fd, name):
    regular(os.stat(name, dir_fd=fd, follow_symlinks=False))
    f = os.open(
        name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY, dir_fd=fd
    )
    with os.fdopen(f, "rb") as src:
        regular(os.fstat(f))
        data = src.read(LIMIT + 1)
    if len(data) > LIMIT or b"\0" in data:
        raise ValueError
    return dict(text=data.decode(), revision=hashlib.sha256(data).hexdigest())


def handle(a, *, web=False):
    denied = [
        r.strip()
        for r in POLICY.read_text().splitlines()
        if r.strip() and not r.startswith("#")
    ]
    if not denied or any(not r.startswith("/") or r.endswith("/") for r in denied):
        raise PermissionError
    path = a["path"]
    if web:
        if a["op"] == "list":
            path = path.rstrip("/")
        rel = check(path, [])
        if rel[0] != "vesta" or (len(rel)==1 and a["op"] != "list"):
            raise PermissionError
        parts = ["var", "lib", "vesta-public"] + rel
    else:
        parts = check(path, denied)
        if parts[:2]!=["srv","vesta-work"] or (len(parts)==2 and a["op"]!="list"):
            raise PermissionError
    op = a["op"]
    if op == "list":
        entries = []
        with directory(parts) as fd, os.scandir(fd) as scan:
            for e in scan:
                try:
                    check(path + "/" + e.name, denied)
                    folder = e.is_dir(follow_symlinks=False)
                    if not folder:
                        regular(e.stat(follow_symlinks=False))
                    entries.append(e.name + ("/" if folder else ""))
                    if len(entries) == 100:
                        break
                except (OSError, ValueError):
                    continue
        return dict(entries=sorted(entries), limited=len(entries) == 100)
    if len(parts) < 2:
        raise PermissionError
    name = parts[-1]
    with directory(parts[:-1]) as fd:
        if op == "mkdir":
            os.mkdir(name, mode=0o700, dir_fd=fd)
            if web:
                os.chmod(name, 0o2775, dir_fd=fd)
            return dict(created=path)
        if op == "read":
            return readfile(fd, name)
        if web and op in ("delete","patch"):
            fcntl.flock(fd, fcntl.LOCK_EX)
            if op=="delete" and stat.S_ISDIR(os.stat(name,dir_fd=fd,follow_symlinks=False).st_mode):
                os.rmdir(name,dir_fd=fd)
                return dict(deleted=path)
            old=readfile(fd,name)
            if old["revision"] != a.get("revision"):
                return dict(error="请先读取最新文件版本。")
            if op=="delete":
                os.unlink(name,dir_fd=fd)
                return dict(deleted=path)
            if not a["find"] or old["text"].count(a["find"])!=1:
                return dict(error="find 必须与原文中的唯一位置匹配。")
            a=dict(a,text=old["text"].replace(a["find"],a["text"],1))
            op="write"
        if op != "write" or not isinstance(a["text"], str) or "\0" in a["text"]:
            raise ValueError
        data = a["text"].encode()
        if len(data) > LIMIT:
            raise ValueError
        fcntl.flock(fd, fcntl.LOCK_EX)
        rev = a.get("revision", "")
        if rev and readfile(fd, name)["revision"] != rev:
            return dict(error="文件版本变化，请重新读取。")
        tmp = ".vesta-" + secrets.token_hex(12)
        out = os.open(
            tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd
        )
        try:
            with os.fdopen(out, "wb") as f:
                f.write(data)
                if web:
                    os.fchmod(f.fileno(), 0o644)
                f.flush()
                os.fsync(f.fileno())
            if rev:
                os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
                tmp = None
            else:
                os.link(tmp, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        finally:
            if tmp:
                os.unlink(tmp, dir_fd=fd)
        return dict(
            written=path, bytes=len(data), revision=hashlib.sha256(data).hexdigest()
        )


def respond(a, *, web=False):
    try:
        return handle(a, web=web)
    except FileExistsError:
        return dict(error="已存在，覆盖前请先读取版本。")
    except FileNotFoundError:
        return dict(error="目录或文件不存在。")
    except (OSError, ValueError, KeyError, TypeError):
        return dict(error="目录受限、文件类型或参数不支持。")


if __name__ == "__main__":
    print(
        json.dumps(
            respond(json.loads(sys.stdin.buffer.readline(160000))), ensure_ascii=False
        )
    )
