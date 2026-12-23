"""Watch the current Vesta upstream. Resolve the same subscribed endpoint on failure only."""

import copy
import ipaddress
import json
import os
from pathlib import Path
import random
import subprocess as sp
import sys
import time
import tempfile

base = Path("/etc/vesta-net")
current = base / "config.json"
source = base / "endpoint.json"
url = "https://api.openai.com/v1/models"


def healthy(port):
    # TLS validation is enabled. No API key is sent for these transport health checks.
    try:
        r = sp.run(
            [
                "/usr/bin/curl",
                "-q",
                "--silent",
                "--noproxy",
                "",
                "--connect-timeout",
                "4",
                "--max-time",
                "6",
                "-x",
                f"http://127.0.0.1:{port}",
                "-o",
                "/dev/null",
                "-w",
                "%{http_code}",
                url,
            ],
            capture_output=True,
            timeout=8,
        )
        return r.returncode == 0 and r.stdout in (b"401", b"200", b"429")
    except sp.TimeoutExpired:
        return False


def addresses(name):
    answers = []
    for resolver in ("", "223.5.5.5", "119.29.29.29", "1.1.1.1", "8.8.8.8"):
        try:
            r = sp.run(
                ["/usr/bin/dig", "+time=2", "+tries=1", "+short"]
                + (["@" + resolver] if resolver else [])
                + [name, "A"],
                capture_output=True,
                timeout=4,
            )
        except sp.TimeoutExpired:
            continue
        for ip in r.stdout.decode().splitlines():
            try:
                if ipaddress.IPv4Address(ip).is_global and ip not in answers:
                    answers.append(ip)
            except ValueError:
                pass
    return answers[:8]


def verify(candidate):
    cfg = copy.deepcopy(candidate)
    listener = cfg["inbounds"][0]
    assert listener["listen"] == "127.0.0.1" and len(cfg["inbounds"]) == 1
    assert cfg["routing"]["rules"] == [
        dict(
            type="field", domain=["full:api.openai.com"], port="443", outboundTag="api"
        )
    ]
    port = listener["port"] = 18764
    proc = sp.Popen(
        ["/usr/local/bin/vesta-xray", "run", "-c", "stdin:"],
        stdin=sp.PIPE,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
    )
    try:
        proc.stdin.write(json.dumps(cfg).encode())
        proc.stdin.close()
        time.sleep(0.8)
        return (
            proc.poll() is None
            and healthy(port)
            and healthy(port)
            and proc.poll() is None
        )
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=4)


def apply(raw):
    with tempfile.NamedTemporaryFile(dir=base, delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, current)
    sp.run(["systemctl", "restart", "vesta-net.service"], check=True, timeout=16)
    time.sleep(1)


def candidates(active, source_data):
    route = active["outbounds"][1]
    old = route["settings"]["vnext"][0]["address"]
    variants = [route]
    for variant in source_data.get("profiles", []):
        if variant["tag"] != route["tag"] or variant["protocol"] != route["protocol"]:
            continue
        v = copy.deepcopy(variant)
        v["settings"]["vnext"][0]["address"] = old
        if v not in variants:
            variants.append(v)
    for alternate in variants[1:]:
        c = copy.deepcopy(active)
        c["outbounds"][1] = alternate
        yield c
    ips = addresses(source_data["domain"])
    random.shuffle(ips)
    for ip in ips[:4]:
        if ip == old:
            continue
        for variant in variants:
            c = copy.deepcopy(active)
            c["outbounds"][1] = copy.deepcopy(variant)
            c["outbounds"][1]["settings"]["vnext"][0]["address"] = ip
            yield c


def main(dry=False):
    original = current.read_bytes()
    cfg = json.loads(original)
    port = cfg["inbounds"][0]["port"]
    if not dry and (healthy(port) or healthy(port)):
        return
    settings = json.loads(source.read_text())
    if dry:
        print("isolated test", verify(cfg))
        print("standby test", verify(next(candidates(cfg, settings))))
        return
    for candidate in candidates(cfg, settings):
        if not verify(candidate):
            continue
        if current.read_bytes() != original or healthy(port):
            return
        try:
            apply(json.dumps(candidate).encode())
            if not (healthy(port) or healthy(port)):
                raise RuntimeError("health check")
        except Exception:
            apply(original)
            raise
        print("Switched to a validated route for the same subscribed endpoint.")
        return
    raise SystemExit("No healthy alternate address found. Current config retained.")


if __name__ == "__main__":
    main("--test" in sys.argv)
