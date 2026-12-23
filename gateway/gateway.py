"""Authenticated stateless phone gateway. In-memory queue, one in-flight request."""

import base64, re
import json, time, os, threading, hmac, socket, datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from echo import reply
import cloud_actions as cloud

auth = json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"]) / "auth").read_text())


def valid(x, k):
    return isinstance(x, str) and x.isascii() and hmac.compare_digest(x, auth[k])


from router import Router
from viewauth import Access
import webadmin
import owner_access

admin = webadmin.Admin()

access = Access()

router = Router()
requests = []
auth["pc"] = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "pc").read_text().strip()


def remind():
    state = vars(router)
    note = state["note"]
    if state["expires"]:
        left = (dt.date.fromisoformat(state["expires"]) - dt.date.today()).days
        if left <= 7:
            note += (
                f" 密钥预计还剩{left}天，请核实到期日并及时轮换。"
                if left > 0
                else " 密钥已到预计轮换日期，请核实有效期。"
            )
    return note


def handle(data, audio=None):
    if valid(data.get("worker"), "pc"):
        router.can_probe = data.get("resource_probe") == 1
        return router.poll("pc", data)
    if valid(data.get("worker"), "worker"):
        if data.get("version") != 5:
            return 200, json.dumps(dict(retire=True))
        return router.poll("cloud", data)
    phone_admin = owner_access.mobile(data.get("token"))
    if not phone_admin and not valid(data.get("token"), "phone"):
        return 403, "访问码无效，请检查快捷指令。"
    text = data.get("text", "")
    if isinstance(text, str) and owner_access.secret(text):
        return 400, "不要通过聊天发送管理员密钥。"
    if audio is None and (
        not isinstance(text, str) or not text.strip() or len(text) > 32768
    ):
        return 400, "请提供32768字以内的文字。"
    if text.strip(" 。?!？！") in ("观测码", "获取观测码", "网页登录码"):
        return (
            200,
            "观测码 " + access.issue() + "，两分钟内有效，仅用于 Vesta 观测页登录。",
        )
    if text.strip(" 。?!？！") == "退出所有观测":
        access.revoke()
        admin.revoke()
        return 200, "已撤销所有浏览器登录，管理员密钥仍有效。"
    code, answer = converse(text, audio, phone_admin=phone_admin)
    match = re.match(r"^主智能体正在处理，编号(\d+)。", answer)
    if code == 200 and match:
        stop = time.monotonic() + 630
        while time.monotonic() < stop:
            time.sleep(1.5)
            try:
                out = mind_call(dict(event="result", ticket=int(match[1])), 5)
            except (ValueError, OSError):
                continue
            if "answer" in out:
                return code, out["answer"]
    return code, answer


def converse(text, audio=None, *, web=False, phone_admin=False):
    origin = "web" if web else ("iphone" if phone_admin and audio is None else "")
    if owner_access.secret(text):
        return 400, "请勿通过对话提交访问码。"
    reply, diagnosis = owner_access.direct(text, origin, router)
    if reply:
        return 200, reply
    if text.strip(" 。？！?!") in ("查看引擎", "查看线路"):
        try:
            info = mind_call(dict(event="health"), 3)["models"]
            acct = info.get("cloud_account")
            state = {
                "connected": "已登录",
                "limit": "用量受限",
                "login": "需要登录",
                "pending": "待验证",
            }.get(acct, "未连接")
            pc = "已连接" if info.get("account") == "connected" else "未连接"
            fallback = (
                "OpenAI API 可用"
                if info.get("astra") == "online"
                else "OpenAI API 待确认"
            )
            if info.get("deepseek"):
                fallback = (
                    "当前使用阿里云 DeepSeek 备用线路"
                    if info["deepseek"] == "online"
                    else "OpenAI 网络中断，DeepSeek 备用线路待确认"
                )
            return (
                200,
                f"云端 Codex 账号{state}，{fallback}。本机{pc}，用于高算力或资源紧张任务。",
            )
        except Exception:
            return 200, "暂时无法确认引擎状态。"
    direct = cloud.command(text)
    if direct is not None:
        return 200, direct
    if text.strip(" 。？！?!") in (
        "节点状态",
        "查看节点",
        "查看引擎",
        "服务状态",
        "检查密钥",
        "检查额度",
        "测试连接",
    ):
        return router.submit(text, audio, remind)
    with router.cv:
        now = time.monotonic()
        requests[:] = [v for v in requests if now - v < 60]
        if len(requests) >= 16:
            return 200, "请求过于频繁，请稍后再试。"
        requests.append(now)
    try:
        plan = mind_call(
            dict(event="prepare", text=text, web=web, operator_report=diagnosis)
        )
    except Exception:
        return 200, "暂时连接不到主智能体的配置服务。"
    if "reply" in plan:
        return 200, plan["reply"]
    started = time.monotonic()
    p = plan["dialogue"]
    meta = {}
    code, answer = router.submit(text, audio, remind, p, meta)
    if not meta:
        return code, answer
    n = plan.get("notice")
    route = meta.get("route")
    try:
        r = mind_call(
            dict(
                event="finish",
                web=web,
                text=text,
                briefing=meta,
                name=p["name"],
                version=p["version"],
                notice=n if route == "done" else 0,
            ),
            26 if route == "consult" else 2,
        )
        if "reply" in r:
            answer = r["reply"]
        elif n:
            answer += f" 另有{n}号报告可查看。"
    except Exception:
        if route != "done":
            return 200, "上报尚未确认，请先查看上报进度和任务列表。"
    if audio and code == 200 and meta.get("summary"):
        try:
            mind_call(
                dict(
                    event="record",
                    text="〔语音摘要〕" + meta["summary"],
                    reply=answer,
                    source="audio",
                ),
                2,
            )
        except Exception:
            print("audio memory unavailable", flush=True)
    return code, answer


def mind_call(msg, timeout=26):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(timeout)
        sock.connect("/run/vesta-mind.sock")
        sock.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
        return json.loads(
            sock.makefile("rb").readline(
                16777216 if msg["event"] == "view" else 1048576
            )
        )


cachelock = threading.Lock()
cache = {}


def public_status():
    with cachelock:
        now = time.time()
        if cache.get("at", 0) + 3 > now:
            return cache.copy()
        cache.clear()
        try:
            report = mind_call(dict(event="health"), 1)
            cache.update(
                {
                    k: int(report[k])
                    for k in ("agents", "running", "waiting", "attention", "complete")
                }
            )
            cache["mind"] = True
            cache["model_api"] = report.get("model_api", "unknown")
            cache["models"] = report.get("models", {})
        except Exception:
            cache["mind"] = False
            cache["model_api"] = "unknown"
            cache["models"] = {}
        with router.cv:
            for node in ("cloud", "pc"):
                busy = any(
                    j["owner"] == node and not j["done"] for j in router.jobs.values()
                )
                cache[node] = (
                    "busy" if busy else "online" if router.online(node) else "offline"
                )
            cache["docker"] = bool(router.local_python and router.online("pc"))
        cache["at"] = int(now)
        return cache.copy()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] != "/vesta/show/status":
            return self.send_error(404)
        body = json.dumps(public_status(), allow_nan=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass

    def private(self, n):
        if (
            self.headers.get("Origin") != webadmin.ORIGIN
            or self.headers.get("X-Vesta-View") != "1"
            or not 0 < n <= 512
        ):
            return self.send_error(403)
        request = json.loads(self.rfile.read(n))
        op = request.get("op", "read")
        accepted = access.allow(op, request.get("key", ""))
        if not accepted:
            data, status = {"error": "unauthorized"}, 401
        elif op == "login":
            data, status = {"session": accepted}, 200
        elif op == "logout":
            data, status = {"ok": True}, 200
        else:
            try:
                data = mind_call(dict(event="view"), 3)
                if "people" not in data:
                    raise ValueError
                status = 200
            except Exception:
                data, status = {"error": "unavailable"}, 503
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            if self.path == webadmin.ENDPOINT:
                return admin.serve(
                    self, n, mind_call, lambda text: converse(text, web=True)
                )
            if self.path == "/vesta/show/private":
                return self.private(n)
            if self.path == "/vesta-api/v1/audio":
                token = self.headers.get("X-Vesta-Token", "").strip()
                if not valid(token, "phone") and not owner_access.mobile(token):
                    return self.send_error(403)
                if not 20 <= n <= 1048576:
                    return self.send_error(413)
                raw = self.rfile.read(n)
                if raw[4:8] == b"ftyp":
                    fmt = "mp4"
                elif raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
                    fmt = "wav"
                elif raw.startswith(b"ID3") or raw[:2] in (b"\xff\xfb", b"\xff\xf3"):
                    fmt = "mpeg"
                else:
                    return self.send_error(415)
                data = (
                    "data:audio/"
                    + fmt
                    + ";base64,"
                    + base64.b64encode(raw).decode("ascii")
                )
                code, msg = handle({"token": token}, data)
            else:
                if not 0 < n <= (262144 if self.path == "/vesta-api/v1/ask" else 8192):
                    return self.send_error(400)
                raw = self.rfile.read(n)
                if self.path == "/vesta-api/v1/voice":
                    code, msg = reply(raw)
                elif self.path == "/vesta-api/v1/ask":
                    data = json.loads(raw)
                    code, msg = handle(data)
                    if (
                        code == 200
                        and not data.get("worker")
                        and (
                            valid(data.get("token"), "phone")
                            or owner_access.mobile(data.get("token"))
                        )
                        and not owner_access.reserved(data.get("text", ""))
                        and data.get("text", "").strip(" 。?!？！")
                        not in ("退出所有观测", "网页登录码", "获取观测码", "观测码")
                    ):
                        try:
                            mind_call(
                                dict(event="record", text=data["text"], reply=msg),
                                1.5,
                            )
                        except Exception:
                            pass
                else:
                    return self.send_error(404)
            body = msg.encode()
        except Exception:
            return self.send_error(400)
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Server(ThreadingHTTPServer):
    address_family = socket.AF_UNIX

    def get_request(self):
        c, _ = self.socket.accept()
        c.settimeout(6)
        return c, ("local", 0)


if __name__ == "__main__":
    import offload

    offload.start(router)
    with Server("/run/vesta-echo.sock", Handler, bind_and_activate=False) as srv:
        srv.socket.close()
        srv.socket = socket.socket(fileno=3)
        srv.serve_forever()
