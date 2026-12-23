import os, secrets, socket, threading, time, re
from pathlib import Path

guard = threading.Lock()
pending = {}


def status():
    mem = (
        int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
        // 1024
    )
    disk = os.statvfs("/")
    return f"云服务器可用内存 {mem} MB，磁盘剩余 {disk.f_bavail * disk.f_frsize / 2**30:.1f} GB，一分钟平均负载 {os.getloadavg()[0]:.2f}。"


def propose(code, confirm=False):
    if (
        not isinstance(code, str)
        or not 0 < len(code) <= 3000
        or any(not c.isprintable() and c != "\n" for c in code)
    ):
        return "代码过长或格式不支持，未执行。"
    if not confirm:
        return execute(code)
    if len(code) > 700:
        return "需确认的代码超过700字，请缩短。"
    with guard:
        if pending and pending["until"] > time.monotonic():
            return "已有待确认任务，请先取消执行。"
        pin = str(secrets.randbelow(900000) + 100000)
        pending.update(code=code, pin=pin, until=time.monotonic() + 120, attempts=0)
    return f"申请在云端离线沙箱运行以下 Python，限时十二秒。\n{code}\n两分钟内回复「确认执行{pin}」，或说「取消执行」。"


def execute(code):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            if (
                int(
                    Path("/proc/meminfo")
                    .read_text()
                    .split("MemAvailable:")[1]
                    .split()[0]
                )
                < 240 * 1024
            ):
                return "服务器可用内存低于240 MB，暂缓执行。"
            s.settimeout(14)
            s.connect("/run/vesta-run.sock")
            s.sendall(('print("开始计算")\n' + code + '\nprint("计算结束")\n').encode())
            s.shutdown(socket.SHUT_WR)
            out = s.makefile("rb").read(3600).decode(errors="replace")
            return "云端输出（可能截断）\n" + out if out else "无输出，可能超时。"
    except OSError:
        return "执行未确认，可能超时或超出资源限制。"


def command(text):
    x = re.sub(r"[\s。！？?!，,]", "", text)
    if x in ("服务器状态", "云服务器状态", "云端状态"):
        return status()
    if x == "取消执行":
        with guard:
            pending.clear()
        return "已取消待审批任务。"
    if not x.startswith("确认执行"):
        return None
    with guard:
        if not pending or pending["until"] <= time.monotonic():
            pending.clear()
            return "没有有效申请，未执行。"
        if x != "确认执行" + pending["pin"]:
            pending["attempts"] += 1
            if pending["attempts"] >= 3:
                pending.clear()
            return "确认码错误，未执行。"
        code = pending["code"]
        pending.clear()
    return execute(code)
