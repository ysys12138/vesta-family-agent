"""Identity is validated at ingress. No model or client-supplied role selects a privilege."""

import hashlib, hmac, os, re, socket, time, threading
from pathlib import Path


def mobile(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"vesta-iphone-v1\.[a-zA-Z0-9_-]{43}", value
    ):
        return False
    try:
        expected = (
            (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "owner-digest")
            .read_text()
            .strip()
        )
    except (OSError, KeyError):
        return False
    return hmac.compare_digest(hashlib.sha256(value.encode()).hexdigest(), expected)


def secret(t):
    return isinstance(t, str) and any(
        x in t.lower() for x in ("vesta-admin-v1.", "vesta-iphone-v1.")
    )


def norm(text):
    t = text.strip(" 。?!？！").lower()
    return re.sub(r"^主智能体[，,:： ]+", "", t).strip()


EXACT = {
    "查看用量",
    "查询用量",
    "用量报告",
    "主机诊断",
    "管理员身份",
    "服务诊断",
    "本机诊断",
    "本机资源",
    "服务器诊断",
    "检查缓存命中率",
    "查看缓存命中率",
    "管理员权限",
    "重新检测代理",
}


def reserved(text):
    return isinstance(text, str) and norm(text) in EXACT


def report(channel):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(11)
            s.connect("/run/vesta-owner-" + channel + ".sock")
            return s.makefile("rb").read(8192).decode().strip() or "未收到服务结果。"
    except (ValueError, OSError):
        return "统计服务未就绪。"


def computer(router):
    from offload import exchange

    with router.cv:
        if not router.online("pc"):
            return "本机离线。"
        docker = router.local_python
    if not getattr(router, "can_probe", False):
        if not docker:
            return "本机在线，Docker 未就绪，旧版工作进程暂不提供 Windows 指标。"
        from offload import submit

        statement = """from pathlib import Path
p=Path('/sys/fs/cgroup')
print((p/'cpu.max').read_text().strip(),(p/'memory.max').read_text().strip())"""
        receipt = submit(router, statement)
        m = re.search(
            r"(?m)^(\d{1,12}) (\d{1,12}) (\d{1,14})$", receipt.get("output", "")
        )
        if m and int(m[2]):
            return f"本机在线，Docker 诊断成功。本次容器限额 {int(m[1]) / int(m[2]):g} 核、{int(m[3]) // 1048576} MiB。Windows 指标将在新版工作进程启动后提供。"
        return "本机在线，Docker 已连接，本次未确认容器限额。"
    d = exchange(router, dict(owner_probe="resources_v1"), None)

    def val(k):
        x = d.get(k)
        return str(x) if type(x) is int and 0 <= x <= 10**9 else "未知"

    if "logical" not in d:
        return "本机繁忙或未返回资源，未重试。"
    text = (
        f"本机 CPU {val('logical')} 线程，利用率 {val('cpu')}%，内存可用/总量 {val('available')}/{val('ram')} MiB，用户盘可用 {val('disk')} GiB，Docker "
        + ("就绪" if docker else "未就绪")
    )
    if "gpu_total" in d:
        text += f"，首张 GPU 显存可用/总量 {val('gpu_free')}/{val('gpu_total')} MiB"
    return text


def direct(text, origin, router):
    t = norm(text)
    exact = t in EXACT
    prefix = "【管理操作】"
    if origin not in ("web", "iphone"):
        if exact:
            return prefix + "需要管理员网页或独立的 iPhone 管理员访问码。", ""
        return "", ""
    if t in ("管理员身份", "管理员权限"):
        name = "网页管理员" if origin == "web" else "iPhone 独立管理员"
        return (
            prefix
            + name
            + "，主机诊断、查看用量、本机诊断、重新检测代理免逐次确认。通用主机命令需桌面批准。",
            "",
        )
    if t == "重新检测代理":
        print("owner-action", origin, "refresh", flush=True)
        return prefix + report("refresh"), ""
    if not exact and not any(
        x in t
        for x in (
            "用量",
            "缓存命中",
            "token消耗",
            "token 消耗",
            "消耗了多少token",
            "主机诊断",
            "服务诊断",
            "运行日志",
            "资源占用",
            "本机资源",
            "本机内存",
            "电脑内存",
            "显存",
            "cpu负载",
            "电脑配置",
            "服务器内存",
        )
    ):
        return "", ""
    pc = t in ("主机诊断", "本机诊断", "本机资源") or any(
        x in t for x in ("本机", "电脑", "显存", "windows", "gpu", "两台", "双端")
    )
    print("owner-action", origin, "diagnose", "both" if pc else "cloud", flush=True)
    summary = []
    if t not in ("本机资源", "本机诊断"):
        summary.append(report("metrics"))
    if pc:
        summary.append(computer(router))
    data = "\n".join(summary)
    return (prefix + data, "") if exact else ("", data)
