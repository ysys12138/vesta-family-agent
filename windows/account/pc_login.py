"""Local only. Cloud callers supply model tasks, never Codex RPC, paths, CLI flags or credentials."""

import re
import time, os, threading, queue, subprocess, tempfile, json, shutil, contextlib, tomllib
from pathlib import Path
import codex_bridge as b, engines

HOST = os.environ.get("VESTA_SSH_HOST", "vesta-cloud")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", HOST):
    raise ValueError("VESTA_SSH_HOST must be an SSH config alias")
TOOLS = set(
    "clock cloud_status vesta_status public_search list_items mark_item add_items propose_python recall dialogue_memory main_memory memory_policy memory_summary backend_code request_host dispatch host_file compute delegate".split()
)
SLOTS = threading.BoundedSemaphore(5)
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(event):
    path = Path(__file__).with_name("connection.log")
    try:
        with path.open(
            "w" if path.exists() and path.stat().st_size > 100000 else "a",
            encoding="utf8",
        ) as f:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), event, file=f)
    except OSError:
        pass


@contextlib.contextmanager
def local(deadline, search=False):
    exe = b.executable()
    if not exe:
        raise RuntimeError("codex missing")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in (
            "SYSTEMROOT",
            "WINDIR",
            "PROGRAMFILES",
            "PROGRAMDATA",
            "PATH",
            "PATHEXT",
            "COMSPEC",
            "SYSTEMDRIVE",
            "APPDATA",
            "LOCALAPPDATA",
            "USERPROFILE",
            "HTTPS_PROXY",
            "HTTP_PROXY",
            "NO_PROXY",
            "TEMP",
            "TMP",
            "ALL_PROXY",
        )
    }
    home = Path.home() / ".codex"
    env.update(HOME=str(Path.home()), CODEX_HOME=str(home))
    config = (
        tomllib.loads((home / "config.toml").read_text(encoding="utf-8-sig"))
        if (home / "config.toml").exists()
        else {}
    )
    flags = [
        'model_provider="openai"',
        'service_tier="default"',
        'sandbox_mode="read-only"',
        'approval_policy="never"',
        'history.persistence="none"',
        'web_search="live"' if search else 'web_search="disabled"',
        "project_doc_max_bytes=0",
        "notify=[]",
    ]
    flags += [
        "features." + k + "=false"
        for k in "shell_tool plugins hooks computer_use apps memories view_image image_generation shell_snapshot multi_agent_v2 fast_mode".split()
    ]
    flags += [
        "mcp_servers." + k + ".enabled=false" for k in config.get("mcp_servers", {})
    ]
    args = [exe, "app-server", "--listen", "stdio://"]
    for flag in flags:
        args.extend(["-c", flag])
    with tempfile.TemporaryDirectory(
        prefix="vesta-empty-", ignore_cleanup_errors=True
    ) as tmp:
        proc = subprocess.Popen(
            args,
            env=env,
            cwd=tmp,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE,
        )
        events = queue.Queue()

        def lines():
            try:
                for line in proc.stdout:
                    events.put(json.loads(line))
            finally:
                events.put(None)

        threading.Thread(target=lines, daemon=True).start()

        def send(**data):
            proc.stdin.write(json.dumps(data, ensure_ascii=False).encode() + b"\n")
            proc.stdin.flush()

        def recv():
            while time.monotonic() < deadline:
                try:
                    item = events.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    raise RuntimeError("stopped")
                if "error" in item:
                    b.fail(item["error"])
                return item
            raise TimeoutError

        send.login = True
        send.search = search
        try:
            yield send, recv, tmp
        finally:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()


def serve(q, emit):
    if not SLOTS.acquire(blocking=False):
        emit(dict(op="error", code="busy"))
        return
    try:
        req = q.get(timeout=12)
        if not req or req["op"] != "start":
            return
        model = engines.engine(req["model"], "low")[0]
        tools = req["tools"]
        if any(x["name"] not in TOOLS for x in tools):
            raise ValueError("unknown tool")
        search = req.get("search") is True
        deadline = time.monotonic() + min(940, max(5, int(req["seconds"])))

        def receive():
            item = q.get(timeout=max(0.1, deadline - time.monotonic()))
            if item is None:
                raise EOFError
            return item

        def invoke(name, args):
            emit(dict(op="tool", name=name, args=args))
            reply = receive()
            if reply["op"] != "result":
                raise ValueError
            return reply["result"]

        rules = (
            "仅检索给定的公开问题，必须实际联网，简短列出来源链接及日期。不要执行其他任务。"
            if search
            else req["rules"]
            + "\n你通过个人电脑上已登录的 Codex 处理这项任务。只能使用本轮列出的 Vesta 工具。需要分工时使用 dispatch，不可调用本机原生工具，不可直接读写本机。"
        )
        with local(deadline, search) as conn:
            thread = b.CodexThread(conn, model, rules, [] if search else tools)
            emit(dict(op="ready"))
            for _ in range(3):
                task = receive()
                if task["op"] != "turn":
                    raise ValueError
                content = task["content"]
                if any(
                    x.get("type") != "text" or not isinstance(x.get("text"), str)
                    for x in content
                ):
                    raise ValueError
                effort = engines.engine(model, task["effort"])[1]
                text = thread.turn(
                    [dict(type="text", text=x["text"]) for x in content],
                    effort,
                    invoke,
                    schema=task.get("schema"),
                    limit=min(32, max(0, int(task["limit"]))),
                )
                emit(
                    dict(
                        op="answer",
                        text=text,
                        searched=bool(getattr(thread, "searched", False)),
                    )
                )
                log("completed " + model + " " + effort)
    except EOFError:
        pass
    except Exception as e:
        code = {"invalid": "login", "credit": "limit", "limit": "limit"}.get(
            getattr(e, "reason", ""), "failed"
        )
        log("error " + type(e).__name__ + " " + code)
        emit(dict(op="error", code=code))
    finally:
        SLOTS.release()


def connect():
    cmd = [
        "ssh.exe",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=3",
        "-T",
        HOST,
        "sudo -n -u vesta-link /usr/bin/python3 -IB /usr/local/lib/vesta-link.py",
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE,
    )
    queues = {}
    lock = threading.Lock()

    def start(i, q):
        def emit(obj):
            with lock:
                if proc.poll() is None and queues.get(i) is q:
                    proc.stdin.write(
                        i + b" " + json.dumps(obj, ensure_ascii=False).encode() + b"\n"
                    )
                    proc.stdin.flush()

        threading.Thread(target=serve, args=(q, emit), daemon=True).start()

    def heartbeat():
        while proc.poll() is None:
            try:
                with lock:
                    proc.stdin.write(b"0 ping\n")
                    proc.stdin.flush()
            except (ValueError, OSError):
                return
            time.sleep(7)

    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        for line in proc.stdout:
            i, data = line.split(b" ", 1)
            msg = json.loads(data)
            if msg is None:
                q = queues.pop(i, None)
                if q:
                    q.put(None)
            elif i.isdigit() and i not in queues and msg.get("op") == "start":
                q = queues[i] = queue.Queue()
                q.put(msg)
                start(i, q)
            elif i in queues:
                queues[i].put(msg)
    finally:
        for q in queues.values():
            q.put(None)
        if proc.poll() is None:
            proc.kill()
        proc.wait()


if __name__ == "__main__":
    import msvcrt

    guard = open(Path(__file__).with_name("account.lock"), "a+b")
    try:
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        raise SystemExit(0)
    while True:
        try:
            connect()
        except Exception as e:
            log(type(e).__name__)
        time.sleep(6)
