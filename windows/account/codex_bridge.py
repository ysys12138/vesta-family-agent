"""Task-local Codex App Server transport for Vesta dialogue, supervisor and workers."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from functools import lru_cache


class BridgeError(RuntimeError):
    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


def fail(error):
    # Never forward raw RPC errors, request bodies or user audio to the gateway.
    info = str(error).lower()
    if any(
        x in info
        for x in (
            "insufficient_quota",
            "credit_balance_exhausted",
            "exceeded your current quota",
        )
    ):
        raise BridgeError("额度不足。", "credit")
    if any(
        x in info
        for x in (
            "invalid_api_key",
            "401 unauthorized",
            "invalidapikey",
            "unauthorized",
        )
    ):
        raise BridgeError("认证失败。", "invalid")
    if (
        "usagelimitexceeded" in info
        or "usage_limit_reached" in info
        or "usage limit" in info
    ):
        raise BridgeError("账号达到用量限制。", "limit")
    if "429" in info or "rate_limit" in info:
        raise BridgeError("请求受限，请稍后重试。")
    raise BridgeError("Codex 暂未完成请求，请稍后重试。")


@lru_cache(maxsize=1)
def executable():
    if os.name == "nt":
        # A login startup task need not inherit the Codex desktop PATH.
        ps = (
            Path(os.environ["SYSTEMROOT"])
            / "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        try:
            r = subprocess.run(
                [
                    str(ps),
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation",
                ],
                capture_output=True,
                timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            folder = os.fsdecode(r.stdout.strip())
            exe = Path(folder) / "app/resources/codex.exe"
            if exe.is_absolute() and exe.is_file():
                return str(exe)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return shutil.which("codex.exe" if os.name == "nt" else "vesta-codex")


class CodexThread:
    """Vesta owns access to its tools. Codex owns the agent loop, context and forks."""

    def __init__(
        self, transport, model, instructions, tools, *, native=False, on_event=None
    ):
        self.send, self.recv, cwd = transport
        self.model = model
        self.names = {t["name"] for t in tools}
        self.on_event = on_event
        self.seq = 2
        self.rpc(
            1,
            "initialize",
            clientInfo=dict(name="vesta", title="Vesta", version="0.5.0"),
            capabilities=dict(experimentalApi=True),
        )
        self.send(method="initialized")
        if getattr(self.send, "login", False) is True:
            auth = self.rpc(90, "account/read", refreshToken=False).get("account") or {}
            if auth.get("type") != "chatgpt":
                raise BridgeError("请登录 ChatGPT", "invalid")
        start = self.rpc(
            2,
            "thread/start",
            model=model,
            serviceTier=None,
            cwd=cwd,
            ephemeral=True,
            sandbox="read-only",
            approvalPolicy="never",
            isolatedDynamicTools=not native
            and getattr(self.send, "search", False) is not True,
            environments=[],
            dynamicTools=[
                dict(
                    type="function",
                    name=s["name"],
                    description=s["description"],
                    inputSchema=s["parameters"],
                )
                for s in tools
            ],
            baseInstructions=instructions,
            developerInstructions=(
                "仅使用 Vesta 开放的工具。独立分析可用原生 collaboration，按任务委派，fork_turns 选 none，只给必要信息，等待结论。原生子代理只做推理，无 Vesta 工具权限。指定角色和设备用 dispatch。不得使用 apply_patch 或尝试访问运行环境。使用本轮指定的输出结构。"
                if native
                else "只可使用 web_search，绝不运行代码、读取本机内容或访问其他工具。"
                if getattr(self.send, "search", False) is True
                else "仅允许使用列出的 Vesta 工具，默认使用中文。"
            ),
        )
        self.id = start["thread"]["id"]
        self.tier = start.get("serviceTier")
        if start["model"] != model:
            raise BridgeError("Codex 模型与设定不符")

    def rpc(self, i, method, **params):
        self.send(id=i, method=method, params=params)
        while True:
            x = self.recv()
            if x.get("id") == i and "result" in x:
                return x["result"]
            if "id" in x:
                self.reject(x)

    def reject(self, x):
        self.send(
            id=x["id"],
            error=dict(code=-32601, message="Unsupported Vesta client request"),
        )

    def turn(self, content, effort, invoke, *, schema=None, limit=32):
        self.seq += 1
        turn = self.rpc(
            self.seq,
            "turn/start",
            threadId=self.id,
            input=content,
            effort=effort,
            **({"outputSchema": schema} if schema else {}),
        )
        tid = turn["turn"]["id"]
        answer = ""
        count = 0
        while True:
            x = self.recv()
            method = x.get("method")
            args = x.get("params", {})
            root = args.get("threadId") == self.id
            if method == "item/tool/call":
                name = args.get("tool")
                # The server supplies thread/turn IDs; never trust names in the model output for authority.
                allowed = (
                    root
                    and args.get("turnId") == tid
                    and not args.get("namespace")
                    and name in self.names
                )
                if not allowed:
                    val = {"error": "当前线程无此工具权限。"}
                else:
                    count += 1
                    if count > limit + 2:
                        raise BridgeError("已超出工具调用预算。")
                    if count > limit:
                        val = {"error": "工具预算已用尽，请基于已有回执结束。"}
                    else:
                        val = invoke(name, args.get("arguments"))
                success = not (
                    isinstance(val, dict)
                    and ("error" in val or val.get("exit_code", 0) != 0)
                )
                self.send(
                    id=x["id"],
                    result=dict(
                        success=success,
                        contentItems=[
                            dict(
                                type="inputText",
                                text=json.dumps(val, ensure_ascii=False),
                            )
                        ],
                    ),
                )
            elif "id" in x:
                self.reject(x)
            elif not root:
                continue
            elif (
                method == "error"
                and not args.get("willRetry")
                and args.get("turnId") == tid
            ):
                fail(args.get("error"))
            elif method == "item/completed" and args.get("turnId") == tid:
                item = args["item"]
                if (
                    item["type"] == "webSearch"
                    and item.get("status", "completed") == "completed"
                ):
                    self.searched = True
                if item["type"] == "agentMessage" and item.get("phase") != "commentary":
                    answer = item["text"]
                elif self.on_event and item["type"] in (
                    "subAgentActivity",
                    "collabAgentToolCall",
                ):
                    self.on_event(item)
            elif method == "turn/completed" and args["turn"]["id"] == tid:
                if args["turn"]["status"] != "completed" or not answer.strip():
                    fail(args["turn"].get("error"))
                return answer
