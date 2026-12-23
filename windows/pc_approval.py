"""The only dispatch path to Windows or SSH. Authorization is local and one-shot."""

import base64, hashlib, json, os, re, subprocess, threading, time, unicodedata
from pathlib import Path

BASE = Path(os.environ["LOCALAPPDATA"]) / "Vesta"
HOST = os.environ.get("VESTA_SSH_HOST", "vesta-cloud")
if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}", HOST):
    raise ValueError("VESTA_SSH_HOST must be an SSH config alias")
TARGETS = {
    "pc": "这台电脑  ·  Windows PowerShell 5.1  ·  当前用户",
    "cloud": f"云服务器  ·  {HOST}  ·  Bash",
    "web": "Vesta 网站  ·  正式环境  ·  /vesta",
}
SECRET = re.compile(
    r"vesta-admin-v1\.[\w/+=-]+|\bsk-[a-z0-9_-]{10,}|-----BEGIN [^-\n]*PRIVATE KEY-----[\s\S]*|(?:Bearer\s+|[?&](?:code|key|token|auth)=)[^\s&，。]+|(?:password|token|secret|api[_ -]?key|密钥|密码)\s*[:=：]\s*\S+|[a-z0-9_/-]{40,}",
    re.I,
)


def normal(text):
    return isinstance(text, str) and all(
        ch == "\n"
        or (ch.isprintable() and unicodedata.category(ch) not in ("Cf", "Cs"))
        for ch in text
    )


def audit(digest, target, state):
    try:
        with (BASE / "approval-events.jsonl").open("a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    dict(at=int(time.time()), target=target, sha256=digest, state=state)
                )
                + "\n"
            )
    except OSError:
        pass


def prompt(target, why, command, deadline, digest):
    import tkinter as tk
    from tkinter.scrolledtext import ScrolledText

    win = tk.Tk()
    win.title("Vesta  |  逐次授权")
    win.geometry("820x590")
    win.minsize(610, 440)
    win.configure(bg="#f4f6f8")
    try:
        result = []

        def label(text, sz, ink="#15314a"):
            tk.Label(
                win,
                text=text,
                font=("Microsoft YaHei UI", sz, "bold" if sz > 11 else "normal"),
                bg="#f4f6f8",
                fg=ink,
                anchor="w",
                wraplength=770,
                justify="left",
            ).pack(fill="x", padx=22, pady=(10, 0))

        label("Vesta 请求执行一次沙箱外操作", 16)
        label(TARGETS[target], 12, "#914008")
        label("申请理由（由主智能体提供）  " + why, 10)
        label("请逐行核对以下全部内容。仅在你发起并理解本次操作时允许。", 10)
        footer = tk.Frame(win, bg="#f4f6f8")
        footer.pack(side="bottom", fill="x", padx=22, pady=16)
        option = tk.BooleanVar(value=True)
        if target != "web":
            tk.Checkbutton(
                win,
                text="把执行输出的前 1200 字返回给云端 Vesta，可能进入模型上下文及历史记录",
                bg="#f4f6f8",
                variable=option,
                anchor="w",
            ).pack(side="bottom", fill="x", padx=22)
        else:
            tk.Label(
                win,
                text="允许后，云端将执行上面这一项网站文件操作并接收结果。",
                bg="#f4f6f8",
            ).pack(side="bottom")
        box = ScrolledText(
            win, height=10, font=("Consolas", 11), wrap="char", padx=10, pady=10
        )
        box.pack(fill="both", expand=True, padx=22, pady=12)
        box.insert("1.0", command)
        box.configure(state="disabled")
        began = time.monotonic()

        def allow():
            if (
                time.time() < deadline
                and time.monotonic() - began > 1
                and box.yview()[1] >= 0.999
            ):
                result.append(bool(option.get()))
                win.quit()

        approve = tk.Button(
            footer,
            text="仅允许这一次",
            state="disabled",
            command=allow,
            padx=10,
            pady=6,
        )
        approve.pack(side="right")
        reject = tk.Button(footer, text="拒绝", command=win.quit, padx=14, pady=6)
        reject.pack(side="right", padx=12)
        reject.focus_set()
        timer = tk.Label(footer, bg="#f4f6f8", fg="#53677b")
        timer.pack(side="left")
        win.protocol("WM_DELETE_WINDOW", win.quit)
        win.bind("<Escape>", lambda e: win.quit())

        def tick():
            left = deadline - time.time()
            if left <= 0:
                win.quit()
                return
            read = box.yview()[1] >= 0.999
            approve.configure(
                state="normal" if read and time.monotonic() - began > 1 else "disabled"
            )
            timer.configure(
                text=digest[:10]
                + "   ·   "
                + str(int(left))
                + " 秒后拒绝"
                + ("" if read else "   ·   请滚动到底部")
            )
            win.after(250, tick)

        win.after(100, tick)
        win.lift()
        win.mainloop()
        return result[0] if result else None
    finally:
        win.destroy()


def run(target, command, send_output):
    root = Path(os.environ["SystemRoot"]) / "System32"
    if target == "cloud":
        args = [
            str(root / "OpenSSH/ssh.exe"),
            "-T",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ForwardAgent=no",
            "-o",
            "ConnectTimeout=8",
            HOST,
            "/bin/bash -eu -s",
        ]
        payload = (command + "\n").encode()
    elif target == "pc":
        src = (
            "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);\n"
            + command
        )
        args = [
            str(root / "WindowsPowerShell/v1.0/powershell.exe"),
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(src.encode("utf-16-le")).decode(),
        ]
        payload = b""
    else:
        raise ValueError
    p = subprocess.Popen(
        args,
        cwd=Path.home(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    buf = bytearray()

    def drain():
        for chunk in iter(lambda: p.stdout.read(4096), b""):
            if send_output and len(buf) < 8192:
                buf.extend(chunk)

    t = threading.Thread(target=drain, daemon=True)
    t.start()
    try:
        p.stdin.write(payload)
        p.stdin.close()
    except BrokenPipeError:
        pass
    try:
        rc = p.wait(timeout=60)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        return dict(error="已超时，实际效果需核实，不得自动重试。")
    t.join(1)
    out = SECRET.sub("〔已隐藏〕", buf.decode("utf-8", errors="replace")).strip()
    return dict(
        exit_code=rc,
        output=out[:1200] if send_output else "用户未分享输出",
        truncated=len(out) > 1200,
    )


def review(data):
    if set(data) != {"target", "purpose", "command", "until", "nonce"}:
        return dict(error="请求无效，未执行。")
    target, why, cmd, end, nonce = [
        data[k] for k in ("target", "purpose", "command", "until", "nonce")
    ]
    if (
        target not in TARGETS
        or not normal(why)
        or "\n" in why
        or not 1 <= len(why) <= 160
        or not normal(cmd)
        or not 1 <= len(cmd) <= (65536 if target == "web" else 8000)
        or not re.fullmatch("[a-f0-9]{32}", nonce)
        or not 0 < end - time.time() <= 100
    ):
        return dict(error="请求过期或不支持，未执行。")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    audit(digest, target, "asked")
    decision = prompt(target, why, cmd, end, digest)
    if decision is None or time.time() >= end:
        audit(digest, target, "denied")
        return dict(error="用户未允许或确认超时，未执行，请勿自动重试。")
    audit(digest, target, "allowed_once")
    if target == "web":
        return dict(approved=nonce)
    result = run(target, cmd, decision)
    audit(digest, target, str(result.get("exit_code", "unknown")))
    return result
