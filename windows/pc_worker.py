"""Vesta computer worker v7. No model API credential is needed for this process."""

import os, json, time, urllib.request as u
from pathlib import Path
import pc_compute
import pc_approval

base = Path(os.environ["LOCALAPPDATA"]) / "Vesta"
origin = os.getenv("VESTA_ORIGIN", "https://vesta.example.invalid").rstrip("/")
if not origin.startswith("https://"):
    raise ValueError("VESTA_ORIGIN requires HTTPS")
url = origin + "/vesta-api/v1/ask"


def probe():
    # Only resource counts. No paths, process names, device IDs or user files.
    import shutil, platform

    result = {
        "logical": os.cpu_count() or 0,
        "disk": round(shutil.disk_usage(Path.home()).free / 2**30),
    }
    try:
        import psutil

        m = psutil.virtual_memory()
        result.update(
            ram=m.total // 1048576,
            available=m.available // 1048576,
            cpu=round(psutil.cpu_percent(interval=0.2)),
        )
    except Exception:
        pass
    try:
        import subprocess

        exe = Path(os.environ["SystemRoot"]) / "System32" / "nvidia-smi.exe"
        if exe.is_file():
            stats = subprocess.check_output(
                [
                    str(exe),
                    "--query-gpu=memory.free,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                timeout=3,
                creationflags=subprocess.CREATE_NO_WINDOW,
                text=True,
            )
            free, total = map(int, stats.splitlines()[0].split(","))
            result.update(gpu_free=free, gpu_total=total)
    except Exception:
        pass
    return result


def handle(job):
    if job.get("owner_probe") == "resources_v1":
        return json.dumps(probe())
    if "review_v1" in job:
        result = pc_approval.review(job["review_v1"])
        return json.dumps(result, ensure_ascii=False)
    code = job.get("docker_python")
    if isinstance(code, str) and 0 < len(code) < 3000:
        return pc_compute.run(code, time.monotonic() + 30)
    return "不支持此任务，未执行。"


def main():
    import msvcrt

    guard = open(base / "agent6.lock", "a+b")
    try:
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        return
    token = (base / "pc-token.txt").read_text().strip()
    data = {}
    first = True
    seen = set()
    while True:
        try:
            payload = dict(
                version=7,
                resource_probe=1,
                sandbox=pc_compute.ready(),
                wait=not (first or data),
                worker=token,
                **data,
            )
            req = u.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode(),
                headers={"Content-Type": "application/json"},
            )
            with u.build_opener(u.ProxyHandler({})).open(req, timeout=20) as f:
                job = json.load(f)
            data = {}
            first = False
            if not job:
                continue
            ident = job["id"]
            if ident in seen:
                continue
            seen.add(ident)
            try:
                msg = handle(job)
            except Exception as exc:
                msg = json.dumps(
                    {"error": "本机操作结果未确认，勿自动重试。" + type(exc).__name__},
                    ensure_ascii=False,
                )
            data = dict(id=ident, answer=msg)
        except Exception:
            first = True
            time.sleep(5)


if __name__ == "__main__":
    main()
