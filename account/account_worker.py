"""Dedicated Codex account holder. No raw RPC, credentials, file or shell methods exposed."""

import sys, socketserver, time, os, threading, queue, subprocess, tempfile, json, contextlib
from pathlib import Path

sys.path.insert(0, "/usr/local/lib/vesta-account")
import codex_bridge as b, engines

ROOT = Path("/run/vesta-cloud-login")


def state(label):
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
        f.write(label.encode())
        os.fchmod(f.fileno(), 0o640)
    os.replace(f.name, ROOT / "state")


TOOLS = set(
    "clock cloud_status vesta_status public_search list_items mark_item add_items propose_python recall dialogue_memory main_memory memory_policy memory_summary backend_code request_host dispatch host_file compute delegate".split()
)
SLOTS = threading.BoundedSemaphore(3)
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def log(event):
    print(event, flush=True)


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
    config = {}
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

        seen_usage = {}

        def recv():
            while time.monotonic() < deadline:
                try:
                    item = events.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    raise RuntimeError("stopped")
                # One cumulative record per thread. Ignore repeats and never log model input/output.
                if item.get("method") == "thread/tokenUsage/updated":
                    p = item.get("params") or {}
                    values = (p.get("tokenUsage") or {}).get("total") or {}
                    row = [
                        values.get(k, 0)
                        for k in (
                            "inputTokens",
                            "cachedInputTokens",
                            "cacheWriteInputTokens",
                            "outputTokens",
                        )
                    ]
                    if all(type(v) is int and 0 <= v < 10**14 for v in row):
                        seen_usage[p.get("threadId")] = row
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
            for row in seen_usage.values():
                if any(row):
                    log("account-usage input/hit/write " + " ".join(map(str, row)))


def serve(q, emit):
    if not SLOTS.acquire(timeout=2):
        emit(dict(op="error", code="busy"))
        return
    try:
        req = q.get(timeout=12)
        if not req or req["op"] != "start":
            return
        if not (Path.home() / ".codex/auth.json").is_file():
            state("login")
            emit(dict(op="error", code="login"))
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
            + "\n你通过云服务器上已登录的 Codex 处理这项任务。只能使用本轮列出的 Vesta 工具。需要分工时使用 dispatch，不可调用本机原生工具，不可直接读写本机。"
        )
        with local(deadline, search) as conn:
            thread = b.CodexThread(conn, model, rules, [] if search else tools)
            state("connected")
            emit(dict(op="ready"))
            for _ in range(3):
                task = receive()
                if task["op"] != "turn":
                    raise ValueError
                content = task["content"]
                import base64

                safe = []
                for x in content:
                    if x.get("type") == "text" and isinstance(x.get("text"), str):
                        safe.append(dict(type="text", text=x["text"]))
                    elif x.get("type") == "audio" and not search and len(content) <= 2:
                        prefix, raw = x["url"].split(",", 1)
                        if (
                            prefix
                            not in (
                                "data:audio/mp4;base64",
                                "data:audio/wav;base64",
                                "data:audio/mpeg;base64",
                            )
                            or not 20
                            <= len(base64.b64decode(raw, validate=True))
                            <= 1048576
                        ):
                            raise ValueError
                        safe.append(dict(type="audio", url=x["url"]))
                    else:
                        raise ValueError
                effort = engines.engine(model, task["effort"])[1]
                text = thread.turn(
                    safe,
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
        if code in ("login", "limit"):
            state(code)
        log("error " + type(e).__name__ + " " + code)
        emit(dict(op="error", code=code))
    finally:
        SLOTS.release()


class Client(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(975)

        class Input:
            def get(_, timeout):
                self.connection.settimeout(max(0.1, timeout))
                line = self.rfile.readline(20 * 1024 * 1024)
                if not line:
                    return None
                return json.loads(line)

        def emit(obj):
            self.wfile.write(
                json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
                + b"\n"
            )

        serve(Input(), emit)


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def handle_error(self, *a):
        log("client disconnected")


if __name__ == "__main__":
    path = ROOT / "worker.sock"
    path.unlink(missing_ok=True)
    with Server(str(path), Client) as service:
        os.chmod(path, 0o660)
        state("pending" if (Path.home() / ".codex/auth.json").is_file() else "login")
        service.serve_forever()
