import subprocess, os, ctypes, time, shutil
from pathlib import Path
from functools import lru_cache

image = "python@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc"
docker = str(
    Path(os.environ["LOCALAPPDATA"]) / "Programs/DockerDesktop/resources/bin/docker.exe"
)


def call(args, seconds, data=b""):
    return subprocess.run(
        [docker, *args],
        input=data,
        capture_output=True,
        timeout=seconds,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def ram():
    import struct

    b = ctypes.create_string_buffer(64)
    struct.pack_into("I", b, 0, 64)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(b):
        return 256
    return min(6144, max(256, struct.unpack_from("Q", b, 16)[0] // 1048576 - 1024))


@lru_cache(1)
def check(period):
    try:
        return (
            call(["image", "inspect", "--format", "{{.Id}}", image], 3).returncode == 0
        )
    except (OSError, subprocess.TimeoutExpired):
        return False


def ready():
    return check(int(time.time() / 60))


def run(code, deadline):
    left = int(deadline - time.monotonic()) - 2
    if left < 4 or not ready():
        return "本机沙箱不可用或剩余时间不足，未执行。"
    mb = str(ram()) + "m"
    args = [
        "run",
        "--rm",
        "--pull=never",
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=48",
        "--memory=" + mb,
        "--memory-swap=" + mb,
        "--cpus=4",
        "--log-driver=none",
        "--user=65534:65534",
        "--tmpfs=/tmp:rw,noexec,nosuid,size=128m",
        "-w",
        "/tmp",
        image,
        "timeout",
        "-s",
        "KILL",
        str(min(20, left - 2)),
        "sh",
        "-c",
        "python -ISu - 2>&1 | head -c 3600",
    ]
    try:
        p = call(args, left, code.encode())
        out = p.stdout.decode(errors="replace")[:1100]
        return (
            ("本机沙箱输出（可能截断）\n" + out)
            if out
            else "本机沙箱无输出，请检查程序或资源限制。"
        )
    except (OSError, subprocess.TimeoutExpired):
        return "本机执行超时或失败，未重试。"
