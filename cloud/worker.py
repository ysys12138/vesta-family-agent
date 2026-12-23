import datetime as dt
import http.client
import json
import os
import time
import urllib.error as err
import urllib.request as u
from collections import deque
import vesta_mod_route as route
import vesta_mod_cache as cache
from pathlib import Path

cred = Path(os.environ["CREDENTIALS_DIRECTORY"])
keyfile = cred / "api"
base = Path("/var/lib/vesta-cloud")
origin = os.getenv("VESTA_ORIGIN", "https://vesta.example.invalid").rstrip("/")
if not origin.startswith("https://"):
    raise ValueError("VESTA_ORIGIN requires HTTPS")
url = origin + "/vesta-api/v1/ask"
model = "gpt-6.3-astra"
credit = "OpenAI 组织可用额度已耗尽，请查看 API 账单。"
invalid = "密钥认证失败，可能已到期或撤销，请核实并更换。"
CONNECT_FAILED = "模型连接建立失败。"


class ConnectFailed(OSError):
    pass


def effort(s):
    if (
        any(
            i in s for i in ["深入分析", "深度思考", "复杂推理", "数学证明", "系统架构"]
        )
        or len(s) > 260
    ):
        return "high"
    if (
        any(i in s for i in ["分析", "对比", "比较", "规划", "设计", "诊断", "为什么"])
        or len(s) > 80
    ):
        return "medium"
    return "low"


class ModelConnection(http.client.HTTPSConnection):
    """Only retry TLS setup. No model request has been transmitted at this point."""

    def connect(self):
        end = time.monotonic() + self.timeout
        for attempt in range(2):
            left = end - time.monotonic()
            if left <= 0:
                raise TimeoutError
            self.timeout = min(6, left / (2 - attempt))
            try:
                super().connect()
            except (TimeoutError, ConnectionResetError):
                if self.sock is not None:
                    self.sock.close()
                    self.sock = None
                if attempt:
                    raise ConnectFailed from None
                continue
            self.sock.settimeout(max(0.1, end - time.monotonic()))
            return


class ModelTransport(u.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(ModelConnection, req, context=self._context)


def api(body=None, timeout=26, *, check_model=model):
    if body:
        account_result = route.auxiliary(body, timeout)
        if account_result is not None:
            return account_result
        if route.exhausted() and not codex_bridge.offline():
            return credit
        body = cache.prepare(dict(body))
        body.pop("vesta_summary_web", None)
    backup = codex_bridge.offline()
    if backup and not body:
        return CONNECT_FAILED
    if backup:
        body = dict(body, model=codex_bridge.BACKUP, reasoning={"effort": "max"})
        for k in ("service_tier", "prompt_cache_key", "prompt_cache_options"):
            body.pop(k, None)
        if body.get("tools"):
            return "主线路离线，联网搜索暂不可用。"
    key = (
        ((cred / "aliyun") if backup else keyfile)
        .read_text(encoding="utf-8-sig")
        .strip()
    )
    req = u.Request(
        (codex_bridge.BASE_CN + "/" if backup else "https://api.openai.com/v1/")
        + ("responses" if body else "models/" + check_model),
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with u.build_opener(
            *([u.ProxyHandler({})] if backup else []), ModelTransport()
        ).open(req, timeout=timeout if body else 8) as f:
            r = json.load(f)
    except err.HTTPError as ex:
        try:
            code = json.load(ex)["error"]["code"]
        except Exception:
            code = ""
        if code in ["credit_balance_exhausted", "insufficient_quota"]:
            if not backup:
                route.quota()
            return credit
        if ex.code == 401:
            return invalid
        return {
            403: "当前项目无权访问或服务地区不支持。",
            429: "请求受限，请稍后重试。",
            400: "请求参数被拒绝，请检查模型与加速配置。",
        }.get(ex.code, "模型服务暂不可用。")
    except err.URLError as exc:
        if isinstance(exc.reason, ConnectFailed):
            return CONNECT_FAILED
        return "连接 OpenAI 超时或网络异常。"
    except Exception:
        return "连接 OpenAI 超时或网络异常。"
    if not body:
        return "" if r.get("id") == check_model else "未确认模型权限。"
    if r.get("status") != "completed":
        return "本次回答未完成，请简化问题。"
    if not backup:
        cache.stats(r.get("usage"))
    return r


def infer(body, timeout):
    return api(body, timeout)


import codex_bridge
import dialogue
import skills_vesta


def answer(job, expires, trace=None, folder=base):
    with route.policy(job.get("dialogue", {}).get("account_only")):
        return _answer(job, expires, trace, folder)


def _answer(job, expires, trace, folder):
    def respond(args, deadline):
        left = deadline - time.monotonic()
        if left < 1:
            return "请求超时。"
        return api(
            dict(
                model=model,
                reasoning={"effort": effort(job.get("text", ""))},
                store=False,
                max_output_tokens=1400,
                **args,
            ),
            min(25, left),
        )

    deadline = time.monotonic() + 85
    tools = skills_vesta.HouseholdTools(folder, expires, respond, deadline, trace)
    try:
        tools.cloud_status = job.get("cloud_status", tools.cloud_status)
        result = dialogue.run(
            job,
            None,
            effort(job.get("text", "")),
            tools,
            deadline,
            pc=False,
        )
    except (codex_bridge.BridgeError, OSError) as exc:
        if tools.receipt:
            return tools.receipt, None
        if isinstance(exc, codex_bridge.BridgeError):
            if exc.reason == "account":
                return str(exc), "account"
            if exc.reason == "credit":
                return str(exc)
            if exc.reason == "invalid":
                return invalid
            return str(exc)
        return "本地 Codex 连接失败，请检查安装。"
    finally:
        if tools.receipt and job.get("briefing"):
            job["briefing"].update(
                route="done",
                reason="",
                summary="本轮清单或计算已交执行端，不能重复操作。",
            )
        if tools.proposal:
            job["proposal"] = tools.proposal
    return tools.receipt or result[0], result[1]


def main():
    statefile = base / "last-failure.txt"
    if not statefile.exists():
        statefile.write_text("", encoding="utf8")
    token = (cred / "worker").read_text().strip()
    nextcheck = 0
    cooldown = 0
    note = statefile.read_text(encoding="utf8")
    last = None
    data = {}
    calls = deque()
    first = True
    while True:
        try:
            stamp = int(os.environ.get("VESTA_KEY_ISSUED_AT", "0"))
            if last != stamp or time.time() > nextcheck:
                if last and last != stamp:
                    note = ""
                    cooldown = 0
                last = stamp
                failure = "" if codex_bridge.offline() else api()
                if failure:
                    note = failure
                elif note != credit:
                    note = ""
                nextcheck = time.time() + (
                    60 if failure == CONNECT_FAILED else 3600 if failure else 21600
                )
            expires = (
                dt.datetime.fromtimestamp(stamp).date() + dt.timedelta(days=30)
            ).isoformat() if stamp else ""

            payload = dict(
                version=5,
                wait=bool(data == {} and not first),
                worker=token,
                note=note,
                expires=expires,
                **data,
            )
            with u.build_opener(u.ProxyHandler({})).open(
                u.Request(
                    url,
                    data=json.dumps(payload, ensure_ascii=False).encode(),
                    headers={"Content-Type": "application/json"},
                ),
                timeout=21,
            ) as f:
                job = json.load(f)
            data = {}
            first = False
            if job.get("retire"):
                return
            if not job:
                continue
            s = job.get("text", "")
            now = time.time()
            while calls and now - calls[0] > 86400:
                calls.popleft()
            if s.strip("。？！?! ") == "测试连接":
                msg = "手机、网关和本地推理端已连通。"
            elif s.strip("。？！?! ") == "查看引擎":
                msg = (
                    "代理故障，使用百炼北京直连 DeepSeek V4.1 Flash 1214 最高思考档。"
                    if codex_bridge.offline()
                    else "维斯塔云端使用 Codex app-server，已接入云端沙箱和八项工具。"
                )
            elif (
                now < cooldown
                and route.cloud_state() not in ("connected", "pending")
                and not codex_bridge.offline()
            ):
                msg = note
            elif len(calls) >= 60 and not job.get("dialogue", {}).get("account_only"):
                msg = "本次运行的二十四小时请求上限已到。"
            else:
                if not job.get("dialogue", {}).get("account_only"):
                    calls.append(now)
                try:
                    r = answer(job, expires)
                except Exception:
                    r = "工具暂时不可用，请稍后重试。"
                finally:
                    job.pop("audio", None)
                if isinstance(r, tuple):
                    msg, tier = r
                    note = ""
                else:
                    msg = note = r
                    cooldown = now + (300 if r in (credit, invalid) else 12)
            statefile.write_text(note, encoding="utf8")
            data = dict(id=job["id"], answer=msg[:12000])
            if job.get("briefing"):
                data["briefing"] = job["briefing"]
            if job.get("proposal"):
                data["proposal"] = job["proposal"]
        except Exception:
            first = True
            time.sleep(8)


if __name__ == "__main__":
    main()
