import os, time, threading, queue, secrets, json
from pathlib import Path
import cloud_actions as cloud


class Router:
    def __init__(self):
        self.cv = threading.Condition()
        self.seen = {}
        self.jobs = {}
        self.history = []
        self.last = "尚无"
        self.local_python = False
        self.note = ""
        self.expires = ""

    def online(self, node):
        return node in self.seen and (
            time.monotonic() - self.seen[node] < 18
            or any(j["owner"] == node and not j["done"] for j in self.jobs.values())
        )

    def busy(self):
        mem = (
            int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
            // 1024
        )
        return mem < 280 or os.getloadavg()[0] >= 1.6

    def poll(self, node, data):
        if node == "pc" and data.get("version") != 7:
            return 200, json.dumps(dict(retire=True))
        with self.cv:
            self.seen[node] = time.monotonic()
            if node == "pc":
                self.local_python = bool(data.get("sandbox"))
            else:
                self.note = data.get("note", "")[:200]
                self.expires = data.get("expires", "")
            j = self.jobs.get(data.get("id"))
            if (
                j
                and j["owner"] == node
                and isinstance(data.get("answer"), str)
                and not j["done"]
            ):
                j["done"] = True
                j["briefing"] = data.get("briefing")
                j["q"].put(
                    (data["proposal"],)
                    if "proposal" in data
                    else data["answer"][:12000]
                )
                self.last = "本机" if node == "pc" else "云端"
            until = time.monotonic() + (10 if data.get("wait") else 0)
            while True:
                now = time.monotonic()
                self.seen[node] = now
                for ident, j in self.jobs.items():
                    if not j["owner"] and j["target"] == node and now - j["start"] < 7:
                        j["owner"] = node
                        return 200, json.dumps(
                            dict(id=ident, cloud_status=cloud.status(), **j["request"])
                        )
                if now >= until:
                    return 200, "{}"
                self.cv.wait(until - now)

    def submit(self, text, audio, remind, dialogue=None, meta=None):
        with self.cv:
            now = time.monotonic()
            key = text.strip("。？！?! ")
            online = [n for n in ("cloud", "pc") if self.online(n)]
            if key in ("节点状态", "查看节点", "查看引擎"):
                return 200, (
                    "云端"
                    + ("在线" if "cloud" in online else "离线")
                    + "，本机"
                    + ("在线" if "pc" in online else "离线")
                    + "，本机计算沙箱"
                    + ("可用" if self.local_python and "pc" in online else "不可用")
                    + "。上次任务由"
                    + self.last
                    + "处理。"
                )
            if not online:
                return 200, "推理节点暂时离线。"
            if key in ("服务状态", "检查密钥", "检查额度"):
                return 200, "推理端在线。" + (
                    remind() or "近期未检测到异常，未查询账单余额。"
                )
            self.history[:] = [x for x in self.history if now - x < 60]
            if len(self.history) >= 8:
                return 200, "请稍后再试。"
            used = {j["target"] for j in self.jobs.values()}
            # All phone dialogue stays on cloud, even under load. Only the
            # supervisor's explicit compute RPC can queue work for pc.
            if "cloud" not in online or "cloud" in used:
                return 200, "云端节点忙或离线，未转发请求。"
            target = "cloud"
            ident = secrets.token_hex(12)
            j = dict(
                target=target,
                owner=None,
                done=False,
                q=queue.Queue(),
                start=now,
                request={"audio": audio} if audio else {"text": text},
            )
            if dialogue:
                j["request"]["dialogue"] = dialogue
            self.jobs[ident] = j
            self.history.append(now)
            self.cv.notify_all()
        try:
            result = j["q"].get(timeout=92)
            if isinstance(result, tuple):
                result = cloud.propose(
                    result[0],
                    any(
                        x in text
                        for x in ("先确认", "先审批", "先让我看", "确认后", "批准后")
                    ),
                )
            if meta is not None and j.get("briefing"):
                meta.update(j["briefing"])
            n = "" if (dialogue or {}).get("account_only") else remind()
            return 200, result + (" " + n if n and n not in result else "")
        except queue.Empty:
            return 200, "推理超时，未重复派发，请核实执行结果。"
        finally:
            with self.cv:
                self.jobs.pop(ident, None)
