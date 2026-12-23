"""Private channel from the supervisor to the existing authenticated PC poller."""

import grp
import json
import os
import queue
import secrets
import socketserver
import threading
import time

PATH = "/run/vesta-offload/compute.sock"


def submit(router, code):
    if (
        not isinstance(code, str)
        or not 0 < len(code) <= 2700
        or any(not x.isprintable() and x != "\n" for x in code)
    ):
        return {"error": "电脑任务限 2700 字符，含不可打印字符或长度不合适。"}
    token = secrets.randbelow(10**8) + 10**8
    program = code + f"\nprint('VESTA_END', {token}*31)"
    request = dict(docker_python=program)
    return exchange(router, request, token)


def exchange(router, request, token):
    with router.cv:
        if not router.online("pc") or (token is not None and not router.local_python):
            return {"error": "电脑 Docker 未就绪，未下发。"}
        if any(j["target"] == "pc" for j in router.jobs.values()):
            return {"error": "电脑正在处理其他任务，未下发。"}
        ident = secrets.token_hex(12)
        job = dict(
            target="pc",
            owner=None,
            done=False,
            q=queue.Queue(),
            start=time.monotonic(),
            request=request,
        )
        router.jobs[ident] = job
        router.cv.notify_all()
    try:
        answer = job["q"].get(timeout=157 if token is None else 38)
        if token is None:
            receipt=json.loads(answer)
            return receipt if isinstance(receipt,dict) else {"error":"回执格式错误，请勿重复执行。"}
        prefix = "本机沙箱输出"
        end = f"VESTA_END {token * 31}"
        if (
            isinstance(answer, str)
            and answer.startswith(prefix)
            and answer.rstrip().endswith(end)
        ):
            return dict(
                node="pc",
                output=answer.split("\n", 1)[-1].rstrip()[: -len(end)].rstrip(),
            )
    except (ValueError,TypeError,queue.Empty):
        pass
    finally:
        with router.cv:
            router.jobs.pop(ident, None)
    if token is None:
        return {"error":"接收授权回执超时或中断，请核实操作状态，不要重试。"}
    return {
        "error": "未收到完整的本机 Docker 回执，可能超时、输出截断或执行失败，未重派。"
    }


def start(router):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            req = json.loads(self.rfile.readline(98304))
            result = (
                submit(router, req["code"])
                if set(req) == {"code"}
                else exchange(router,req,None) if set(req)=={"review_v1"}
                else {"error": "请求格式错误。"}
            )
            self.wfile.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")

    try:
        os.unlink(PATH)
    except FileNotFoundError:
        pass
    srv = socketserver.ThreadingUnixStreamServer(PATH, Handler)
    os.chown(PATH, -1, grp.getgrnam("vesta-run").gr_gid)
    os.chmod(PATH, 0o660)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
