"""Socket-activated Vesta deployment. No importing, evaluating or running submitted code here."""

import fcntl, hashlib, json, os, re, secrets, socket, stat, struct, subprocess, sys, tempfile, time
from pathlib import Path

CLOUD = Path("/opt/vesta-cloud")
ECHO = Path("/opt/vesta-echo")
STATE = Path("/var/lib/vesta-releases")
CLOUD_FILES = set(
    "mind supervision supervisor_tools team fleet background dialogue worker skills_vesta codex_bridge tasks observatory engines recall layered".split()
)
ECHO_FILES = {"echo", "router"}
WORKER = {"engines", "worker", "skills_vesta", "codex_bridge", "dialogue"}
MIND = "vesta-mind.service"
GATEWAY = "vesta-echo.service"
WORK = "vesta-cloud.service"
LIMIT = 65536


def check(b, msg="参数不正确"):
    if not b:
        raise ValueError(msg)


def target(path):
    check(isinstance(path, str))
    prefix, sep, name = path.rpartition("/")
    check(sep and name.endswith(".py"))
    stem = name[:-3]
    extra = bool(re.fullmatch("vesta_mod_[a-z0-9_]{1,40}", stem))
    if prefix == str(CLOUD) and (stem in CLOUD_FILES or extra):
        return CLOUD / name
    if prefix == str(ECHO) and (stem in ECHO_FILES or extra):
        return ECHO / name
    raise ValueError("超出自动发布目录或属于受保护组件，请先 list。")


def read(p):
    try:
        info = p.lstat()
    except FileNotFoundError:
        return None
    check(
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= LIMIT,
        "文件类型或大小不符",
    )
    return p.read_bytes().decode("utf8")


def revision(body):
    return "" if body is None else hashlib.sha256(body.encode()).hexdigest()


def write(p, text, mode=0o644):
    if text is None:
        p.unlink(missing_ok=True)
        return
    fd, tmp = tempfile.mkstemp(prefix=".release-", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode())
            os.fchmod(f.fileno(), mode)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


def plan(changes):
    check(type(changes) is list and 1 <= len(changes) <= 10, "每批提交 1 至 10 项。")
    items = {}
    for a in changes:
        p = target(a["path"])
        key = str(p)
        if key not in items:
            old = read(p)
            items[key] = dict(old=old, new=old)
        item = items[key]
        body = item["new"]
        check(revision(item["old"]) == a["revision"], "原文件已改变，请重新读取版本。")
        op = a["action"]
        if op == "delete":
            check(
                p.stem.startswith("vesta_mod_") and body is not None,
                "只允许删除扩展模块。",
            )
            body = None
        elif op == "write":
            check(
                body is not None or p.stem.startswith("vesta_mod_"),
                "请用 vesta_mod_ 前缀创建扩展。",
            )
            body = a["text"]
            check(type(body) is str and body.strip(), "请提供完整代码。")
        else:
            check(
                op == "patch"
                and body is not None
                and a["find"]
                and body.count(a["find"]) == 1,
                "patch 原文必须唯一。",
            )
            body = body.replace(a["find"], a["text"], 1)
        check(body is None or len(body.encode()) <= LIMIT, "单个源文件最多 64 KiB。")
        item["new"] = body
    for k, item in items.items():
        if item["new"] is not None:
            compile(item["new"], k, "exec", dont_inherit=True)
    check(any(v["new"] != v["old"] for v in items.values()), "代码没有变化。")
    return items


def ctl(*args):
    return (
        subprocess.run(
            ["/usr/bin/systemctl", *args],
            timeout=25,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def services(items):
    result = set()
    for k in items:
        p = target(k)
        if p.parent == ECHO:
            result.add(GATEWAY)
        else:
            result.add(MIND)
            if p.stem in WORKER or p.stem.startswith("vesta_mod_"):
                result.add(WORK)
    return sorted(result)


def probe():
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2)
        s.connect("/run/vesta-mind.sock")
        s.sendall(b'{"event":"health"}\n')
        state = json.loads(s.makefile("rb").readline(8192))
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3)
        s.connect("/run/vesta-echo.sock")
        s.sendall(b"GET /vesta/show/status HTTP/1.0\r\nHost: localhost\r\n\r\n")
        response = s.makefile("rb").read(8192).split(b"\r\n\r\n", 1)
        check(len(response) == 2 and b" 200 " in response[0])
        gate = json.loads(response[1])
    check(gate.get("mind") and "agents" in state)
    return state, gate


def idle():
    for _ in range(85):
        m, g = probe()
        if not (
            m["running"]
            or m.get("handling", 0)
            or g["cloud"] == "busy"
            or g["pc"] == "busy"
        ):
            time.sleep(1.6)
            m, g = probe()
            if not (
                m["running"]
                or m.get("handling", 0)
                or g["cloud"] == "busy"
                or g["pc"] == "busy"
            ):
                return
        time.sleep(2)
    raise ValueError("服务繁忙，未发布。")


def activate(units):
    check(ctl("restart", *units))
    successes = 0
    for _ in range(12):
        time.sleep(1)
        try:
            _, g = probe()
            check(all(ctl("is-active", "--quiet", unit) for unit in units))
            check(WORK not in units or g["cloud"] == "online")
            successes += 1
            if successes >= 3:
                return
        except Exception:
            successes = 0
    raise RuntimeError("startup failure")


def save(job):
    write(STATE / (job["id"] + ".json"), json.dumps(job, ensure_ascii=False), 0o600)


def status(job):
    return dict(
        id=job["id"], state=job["state"], time=job["time"], paths=list(job["items"])
    )


def load(jobid):
    check(
        isinstance(jobid, str) and re.fullmatch("[0-9a-f]{16}", jobid), "发布编号无效。"
    )
    return json.loads((STATE / (jobid + ".json")).read_bytes())


def restore(items):
    for k, v in items.items():
        p = target(k)
        check(read(p) in (v["old"], v["new"]), "检测到并发修改，停止覆盖。")
    for k, v in items.items():
        write(target(k), v["old"])
    units = services(items)
    ctl("reset-failed", *units)
    activate(units)


def publish(job):
    items = job["items"]
    try:
        idle()
        check(all(read(target(k)) == v["old"] for k, v in items.items()))
    except Exception:
        job["state"] = "服务忙或版本变化，未发布"
        save(job)
        return
    job["state"] = "发布中"
    save(job)
    try:
        for k, v in items.items():
            write(target(k), v["new"])
        activate(services(items))
        job["state"] = "已生效"
    except Exception:
        try:
            restore(items)
            job["state"] = "启动检查失败，已回滚"
        except Exception:
            job["state"] = "回滚待检查"
    save(job)


def handle(req, reply):
    op = req["op"]
    if op == "list":
        files = [
            str(d / (name + ".py"))
            for d, names in ((CLOUD, CLOUD_FILES), (ECHO, ECHO_FILES))
            for name in names
        ]
        for d in [CLOUD, ECHO]:
            files.extend(str(p) for p in d.glob("vesta_mod_*.py") if p.is_file())
        return reply(dict(files=sorted(files)))
    if op == "read":
        p = target(req["path"])
        src = read(p)
        check(src is not None, "文件不存在。")
        start = req.get("offset", 0)
        check(type(start) is int and start >= 0)
        return reply(
            dict(
                path=str(p),
                revision=revision(src),
                text=src[start : start + 12000],
                next_offset=start + 12000 if start + 12000 < len(src) else 0,
            )
        )
    if op == "status":
        if req.get("id"):
            return reply(status(load(req["id"])))
        return reply(
            dict(
                recent=[
                    status(load(p.stem))
                    for p in sorted(
                        STATE.glob("*.json"), key=lambda f: -f.stat().st_mtime
                    )[:5]
                ]
            )
        )
    check(op in ("apply", "rollback"))
    with (STATE / "lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if op == "rollback":
            prev = load(req["id"])
            check(prev["state"] == "已生效")
            items = {}
            for k, v in prev["items"].items():
                check(read(target(k)) == v["new"], "已有更新，停止回滚。")
                items[k] = dict(old=v["new"], new=v["old"])
        else:
            items = plan(req["changes"])
        job = dict(
            id=secrets.token_hex(8),
            state="排队中，待当前请求结束",
            time=int(time.time()),
            items=items,
        )
        save(job)
        reply(status(job))
        publish(job)
        print("Release", job["id"], job["state"], file=sys.stderr, flush=True)
        for p in sorted(STATE.glob("*.json"), key=lambda f: -f.stat().st_mtime)[40:]:
            p.unlink()


def main():
    import pwd

    with socket.socket(fileno=0) as sock:
        sock.settimeout(6)
        pid, uid, _ = struct.unpack(
            "3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        if uid != pwd.getpwnam("vesta-mind").pw_uid or not any(
            x.endswith("/vesta-mind.service")
            for x in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
        ):
            return
        sent = False

        def reply(data):
            nonlocal sent
            if not sent:
                sock.sendall(json.dumps(data, ensure_ascii=False).encode() + b"\n")
                sent = True

        try:
            data = json.loads(sock.makefile("rb").readline(220000))
            check(type(data) is dict)
            handle(data, reply)
        except BlockingIOError:
            reply(dict(error="正在发布，稍后再试。"))
        except SyntaxError as ex:
            reply(dict(error=f"语法检查失败，行 {ex.lineno}：{ex.msg}"))
        except ValueError as ex:
            reply(dict(error=str(ex)[:120]))
        except Exception as ex:
            print(type(ex).__name__, file=sys.stderr, flush=True)
            reply(dict(error="未确认，请用 status 核实。"))


if __name__ == "__main__":
    main()
