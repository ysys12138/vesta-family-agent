"""Select a transport once per decision. No replay after a tool request."""

import contextvars, socket, json, time, os
from contextlib import contextmanager, ExitStack
from pathlib import Path
import codex_bridge as b
import engines

SOCKET = "/run/vesta-login/worker.sock"
# The legacy web preference stays in queued records, but is no longer a PC override.
CLOUD = Path("/run/vesta-cloud-login")


def cloud_state():
    try:
        if not (CLOUD / "worker.sock").is_socket():
            return "offline"
        marker = CLOUD / "state"
        label = marker.read_text().strip()
        if label in ("limit", "login") and time.time() - marker.stat().st_mtime > 120:
            return "pending"
        return (
            label if label in ("connected", "pending", "login", "limit") else "offline"
        )
    except OSError:
        return "offline"


def pressure():
    import shutil

    try:
        mem = (
            int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
            // 1024
        )
        if mem < 310:
            return "memory"
        if shutil.disk_usage("/var").free < 1024**3:
            return "storage"
        if os.getloadavg()[0] > max(1.7, 0.95 * (os.cpu_count() or 2)):
            return "cpu"
        usage = Path("/sys/fs/cgroup/system.slice/vesta-account.service/memory.current")
        if usage.exists() and int(usage.read_text()) > 405 * 1024**2:
            return "worker-memory"
    except (OSError, ValueError, IndexError):
        pass
    return ""


def choices(hint="auto"):
    # Only resource pressure or the supervisor's explicit resource placement can offload.
    if b.offline():
        return []
    order = []
    if (hint == "pc" or (hint != "cloud" and pressure())) and available():
        order.append("pc")
    if cloud_state() in ("connected", "pending"):
        order.append("cloud")
    return order


PREFER = contextvars.ContextVar("prefer_account", default=False)
ACTIVE = contextvars.ContextVar("account_active", default=False)
HARD = {"high", "xhigh", "max"}
DOWN = "常开电脑上的 Codex 未连接，请检查电脑和登录状态。"
ERRORS = {
    "login": "本机 Codex 需要重新登录 ChatGPT。",
    "limit": "本机 Codex 账号已达到用量限制。",
    "busy": "本机 Codex 正忙，请稍后再试。",
    "failed": "本机 Codex 会话未完成，请核对执行记录。",
    "offline": DOWN,
}


def available():
    try:
        return Path(SOCKET).is_socket()
    except OSError:
        return False


@contextmanager
def policy(value):
    token = PREFER.set(bool(value))
    try:
        yield
    finally:
        PREFER.reset(token)


# Both services share a quota signal. Never place user content or credentials here.
QUOTA = Path("/run/vesta-quota/exhausted")


def exhausted():
    try:
        return 0 <= time.time() - QUOTA.stat().st_mtime < 900
    except OSError:
        return False


def quota():
    try:
        fd = os.open(QUOTA, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o660)
        try:
            if os.fstat(fd).st_uid == os.geteuid():
                os.fchmod(fd, 0o660)
            os.utime(fd, None)
        finally:
            os.close(fd)
    except OSError:
        pass


class Disconnected(b.BridgeError):
    """Transport unavailable before any turn was sent. Safe to select the API."""


class Rejected(b.BridgeError):
    """Worker explicitly reported a failure, distinct from losing the reply."""

    def __init__(self, code, node):
        self.code = code
        super().__init__(
            ERRORS.get(code, ERRORS["failed"]).replace(
                "本机", "云端" if node == "cloud" else "本机"
            ),
            "account",
        )


class Remote:
    backup = False
    tier = "account"

    def __init__(
        self, stack, deadline, model, rules, tools, native, search=False, node="cloud"
    ):
        self.node = node
        self.tier = node + "-account"
        self.model = model
        self.deadline = deadline
        self.names = {t["name"] for t in tools}
        self.sock = stack.enter_context(socket.socket(socket.AF_UNIX))
        try:
            self.sock.settimeout(3)
            self.sock.connect(str(CLOUD / "worker.sock") if node == "cloud" else SOCKET)
            self.reader = stack.enter_context(self.sock.makefile("rb"))
            self.send(
                dict(
                    op="start",
                    model=model,
                    rules=rules,
                    tools=tools,
                    native=native,
                    search=search,
                    seconds=max(1, int(deadline - time.monotonic())),
                )
            )
            if self.recv(starting=True).get("op") != "ready":
                raise ValueError
        except (ValueError, OSError):
            raise Disconnected("Codex 账号接单进程暂不可达。", "account") from None

    def send(self, obj):
        self.sock.sendall(
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        )

    def recv(self, starting=False):
        remaining = max(0.1, self.deadline - time.monotonic())
        self.sock.settimeout(min(12, remaining) if starting else remaining)
        obj = json.loads(self.reader.readline(20 * 1024 * 1024))
        if obj.get("op") == "error":
            code = obj.get("code")
            raise Rejected(code, self.node)
        return obj

    def turn(self, content, effort, invoke, *, schema=None, limit=32):
        try:
            self.send(
                dict(
                    op="turn",
                    content=content,
                    effort=effort,
                    schema=schema,
                    limit=limit,
                )
            )
            for _ in range(limit + 1):
                msg = self.recv()
                if msg.get("op") == "answer" and isinstance(msg.get("text"), str):
                    self.searched = msg.get("searched") is True
                    return msg["text"]
                if msg.get("op") != "tool" or msg.get("name") not in self.names:
                    break
                result = invoke(msg["name"], msg["args"])
                self.send(dict(op="result", result=result))
        except (OSError, ValueError, KeyError):
            pass
        raise b.BridgeError(
            "Codex 账号连接中断，未重复派发，请核对已执行操作。", "account"
        )


def run(
    key,
    deadline,
    model,
    rules,
    tools,
    content,
    effort,
    invoke,
    *,
    schema=None,
    limit=32,
    native=False,
    session=None,
    trace=None,
    hard=False,
    placement="auto",
):
    used = False

    def call(*a):
        nonlocal used
        used = True
        return invoke(*a)

    existing = session and session.thread is not None
    text_only = all(x.get("type") == "text" for x in content)
    with ExitStack() as tmp:
        stack = session.resources if session else tmp

        def start(account):
            if account:
                t = Remote(stack, deadline, model, rules, tools, native, node=account)
            else:
                api_key = key
                if api_key is None:
                    import worker

                    api_key = worker.keyfile.read_text(encoding="utf-8-sig").strip()
                conn = stack.enter_context(b.server(api_key, deadline, native))
                t = b.CodexThread(
                    conn, model, rules, tools, native=native, on_event=trace
                )
            route = account + "-account" if account else "aliyun" if t.backup else "api"
            print(
                "vesta-route",
                route,
                t.model,
                effort,
                flush=True,
                file=__import__("sys").stderr,
            )
            if session:
                import vesta_mod_recovery as rec

                session.thread = t
                rec.note(
                    session.scope,
                    "codex",
                    "会话已建立",
                    t.model + " " + ("max" if t.backup else effort) + " " + route,
                )
            return t

        def turn(t):
            token = ACTIVE.set(t.node if isinstance(t, Remote) else None)
            try:
                return t.turn(content, effort, call, schema=schema, limit=limit), (
                    "aliyun" if t.backup else t.tier
                )
            finally:
                ACTIVE.reset(token)

        if existing:
            try:
                return turn(session.thread)
            except b.BridgeError as e:
                if (
                    e.reason == "credit"
                    and not session.thread.backup
                    and not isinstance(session.thread, Remote)
                ):
                    quota()
                raise
        if text_only or all(x.get("type") in ("text", "audio") for x in content):
            candidates = (
                choices(placement)
                if text_only
                else [x for x in choices("cloud") if x == "cloud"]
            )
            for node in candidates:
                try:
                    t = start(node)
                    return turn(t)
                except (Disconnected, Rejected) as exc:
                    if used or time.monotonic() >= deadline - 3:
                        raise
                    print(
                        "vesta-fallback",
                        node,
                        getattr(exc, "code", "offline"),
                        file=__import__("sys").stderr,
                        flush=True,
                    )
                    if session:
                        session.thread = None
                    if (
                        isinstance(exc, Rejected)
                        and text_only
                        and exc.code == "busy"
                        and node == "cloud"
                        and "pc" not in candidates
                        and available()
                    ):
                        candidates.append("pc")
        if exhausted() and not b.offline():
            raise b.BridgeError("云端账号暂不可用，API 额度不足。", "credit")
        t = None
        try:
            t = start(False)
            return turn(t)
        except b.BridgeError as e:
            if e.reason == "credit" and not (t and t.backup):
                quota()
            raise


def auxiliary(body, timeout):
    # Companion tools and background summaries follow the active account.
    if b.offline():
        return None
    nodes = [ACTIVE.get()] if ACTIVE.get() else choices()
    if not nodes:
        return None
    if body.get("tools") == [{"type": "web_search"}]:
        return search(body["input"], timeout, nodes[0])
    if "vesta_summary_web" in body:
        return summarize(body, timeout, nodes[0])
    return None


def search(query, timeout, node="cloud"):
    try:
        with ExitStack() as stack:
            t = Remote(
                stack,
                time.monotonic() + timeout,
                engines.BASE,
                "",
                [],
                False,
                search=True,
                node=node,
            )
            text = t.turn([dict(type="text", text=query)], "low", None, limit=0)
            if not t.searched:
                return "未确认联网搜索成功。"
            return dict(
                output=[
                    dict(type="web_search_call", status="completed"),
                    dict(type="message", content=[dict(type="output_text", text=text)]),
                ]
            )
    except (Disconnected, Rejected):
        return None
    except b.BridgeError as e:
        return str(e)


def summarize(body, timeout, node="cloud"):
    try:
        with ExitStack() as stack:
            t = Remote(
                stack,
                time.monotonic() + timeout,
                body["model"],
                body["instructions"],
                [],
                False,
                node=node,
            )
            text = t.turn([dict(type="text", text=body["input"])], "low", None, limit=0)
            return dict(
                output=[
                    dict(type="message", content=[dict(type="output_text", text=text)])
                ]
            )
    except (Disconnected, Rejected):
        return None
    except b.BridgeError as e:
        return str(e)
