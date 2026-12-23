"""Return numeric Vesta host metrics only. No shell, arbitrary parameters or raw journal text."""

import datetime, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

UNITS = ("vesta-account", "vesta-mind", "vesta-cloud", "vesta-net", "vesta-echo")


def tally(lines):
    stats = {}
    routes = {}
    fallback = 0
    for line in lines:
        m = re.fullmatch(
            r"(account-usage|api-cache) input/hit/write (\d{1,14}) (\d{1,14}|-) (\d{1,14}|-)(?: (\d{1,14}))?",
            line.strip(),
        )
        if m:
            s = stats.setdefault(
                m[1], dict(samples=0, input=0, cached=0, known=0, write=0, output=0)
            )
            s["samples"] += 1
            s["input"] += int(m[2])
            if m[3] != "-":
                s["known"] += int(m[2])
                s["cached"] += int(m[3])
            if m[4] != "-":
                s["write"] += int(m[4])
            if m[5]:
                s["output"] += int(m[5])
        m = re.match(r"vesta-route (cloud-account|pc-account|api|aliyun) ", line)
        if m:
            routes[m[1]] = routes.get(m[1], 0) + 1
        if line.startswith("vesta-fallback "):
            fallback += 1
    return stats, routes, fallback


def read():
    data = subprocess.check_output(
        [
            "/usr/bin/journalctl",
            "--no-pager",
            "-o",
            "cat",
            "--since",
            "24 hours ago",
            "-n",
            "12000",
            "-u",
            "vesta-account",
            "-u",
            "vesta-cloud",
            "-u",
            "vesta-mind",
            "--grep=^(account-usage |api-cache |vesta-route |vesta-fallback )",
        ],
        timeout=6,
        text=True,
        errors="replace",
        stderr=subprocess.DEVNULL,
    )
    stats, routes, fb = tally(data.splitlines())
    lines = ["云端近24小时记录（最多12000条，订阅用量从启用采集时起，非账单）"]
    for k, title in (("account-usage", "云端 Codex"), ("api-cache", "API 缓存")):
        s = stats.get(k)
        if not s:
            lines.append(title + " 暂无采样")
            continue
        hit = f"{s['cached'] * 100 / s['known']:.1f}%" if s["known"] else "未知"
        lines.append(
            f"{title} {s['samples']} 条，输入 {s['input']}，缓存命中 {s['cached']}（{hit}）"
            + (f"，输出 {s['output']}" if k == "account-usage" else "")
        )
    lines.append("会话路由 " + str(routes) + "，回退事件 " + str(fb))
    services = subprocess.check_output(
        [
            "/usr/bin/systemctl",
            "show",
            "-p",
            "Id,ActiveState,MemoryCurrent,NRestarts",
            *(x + ".service" for x in UNITS),
        ],
        text=True,
        timeout=3,
    )
    states = []
    for block in services.strip().split("\n\n"):
        d = dict(x.split("=", 1) for x in block.splitlines() if "=" in x)
        key = d.get("Id", "").split(".")[0]
        if key not in UNITS:
            continue
        state = d.get("ActiveState")
        if state not in (
            "active",
            "inactive",
            "failed",
            "reloading",
            "activating",
            "deactivating",
        ):
            state = "unknown"
        mem = d.get("MemoryCurrent", "")
        states.append(
            f"{key} {state} "
            + (
                str(int(mem) // 1048576) + "MiB"
                if mem.isdecimal() and int(mem) < 2**50
                else "-"
            )
            + f" 自动重启{int(d.get('NRestarts', 0))}次"
        )
    mem = (
        int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
        // 1024
    )
    lines.append(
        f"云端可用内存 {mem}MiB，磁盘可用 {shutil.disk_usage('/var').free / 2**30:.1f}GiB，1分钟负载 {os.getloadavg()[0]:.2f}"
    )
    lines += states
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        print(read(), flush=True)
    except Exception as e:
        print("统计暂不可用 " + type(e).__name__, flush=True)
