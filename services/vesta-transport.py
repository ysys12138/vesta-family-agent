"""Restricted Vesta transport. Only import VLESS Reality peers, never subscription rules."""

import os, json, ipaddress, re, copy, subprocess, tempfile, time, sys, urllib.request as u
from pathlib import Path
import concurrent.futures as cf
import yaml

sys.path.insert(0, "/opt/vesta-cloud")
import net_watch as net

base = Path("/etc/vesta-net")
poolfile = base / "profiles.json"
state = Path("/var/lib/vesta-route")
now = time.time()


def put(p, b, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as f:
        os.fchmod(f.fileno(), mode)
        f.write(b)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, p)


def route(s):
    put(state / "provider", s.encode(), 0o644)


def recent(p, sec):
    return p.exists() and 0 <= now - p.stat().st_mtime < sec


def host(h):
    if not isinstance(h, str) or not re.fullmatch("[a-zA-Z0-9.-]{3,240}", h):
        raise ValueError
    return h


def refresh():
    link = (base / "clash.url").read_text().strip()
    from urllib.parse import urlsplit
    # Subscription endpoints are deployment settings. Never follow redirects with a secret URL.
    origin = urlsplit(link)
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.password:
        raise ValueError("HTTPS subscription URL required")

    class NoRedirect(u.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None

    with u.build_opener(u.ProxyHandler({}), NoRedirect()).open(
        u.Request(link, headers={"User-Agent": "clash.meta"}), timeout=9
    ) as resp:
        raw = resp.read(524289)
    if len(raw) > 524288:
        raise ValueError
    nodes = yaml.safe_load(raw)["proxies"]
    profiles = []
    for p in nodes[:60]:
        if (
            p.get("type") != "vless"
            or not p.get("tls")
            or not p.get("reality-opts")
            or p.get("flow") != "xtls-rprx-vision"
        ):
            continue
        if not 0 < int(p["port"]) <= 65535:
            continue
        q = p["reality-opts"]
        if not re.fullmatch("[0-9a-fA-F-]{36}", p["uuid"]) or not re.fullmatch(
            "[a-zA-Z0-9_-]{43}", q["public-key"]
        ):
            continue
        if not re.fullmatch("[0-9a-fA-F]{0,16}", str(q["short-id"])):
            continue
        peer = dict(
            address=host(p["server"]),
            port=int(p["port"]),
            users=[dict(id=p["uuid"], flow=p["flow"], encryption="none")],
        )
        opts = dict(
            serverName=host(p["servername"]),
            fingerprint=p["client-fingerprint"],
            password=q["public-key"],
            shortId=str(q["short-id"]),
        )
        profiles.append(
            dict(
                protocol="vless",
                tag="api",
                settings=dict(vnext=[peer]),
                streamSettings=dict(
                    network="tcp", security="reality", realitySettings=opts
                ),
            )
        )
    if not profiles:
        raise ValueError
    put(poolfile, json.dumps(profiles).encode())
    print("Updated profiles", len(profiles), flush=True)


def healthy(port, active=False):
    r = subprocess.run(
        [
            "curl",
            "-qs",
            "--noproxy",
            "",
            "--connect-timeout",
            "3",
            "--max-time",
            "4",
            "-x",
            f"http://127.0.0.1:{port}",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            net.url,
        ],
        capture_output=True,
        timeout=6,
    )
    if active and r.stdout == b"403":
        print("Selected subscription route denied (403)", flush=True)
    return r.returncode == 0 and r.stdout in (b"200", b"401")


# Optional deployment-specific port preference. Zero disables it.
CLIENT_PORT = int(os.getenv("VESTA_PREFERRED_PORT", "0"))


def candidates(cfg):
    profiles = json.loads(poolfile.read_text())
    old = cfg["outbounds"][1]
    cur = old["settings"]["vnext"][0]

    def rank(p):
        port = p["settings"]["vnext"][0]["port"]
        return (port != CLIENT_PORT, port == cur["port"])

    profiles.sort(key=rank)
    resolved = {}
    for p in profiles:
        server = p["settings"]["vnext"][0]["address"]
        if server not in resolved:
            if len(resolved) >= 4:
                continue
            resolved[server] = net.addresses(server)[:4]
        for ip in resolved[server]:
            if not ipaddress.IPv4Address(ip).is_global:
                continue
            peer = copy.deepcopy(p)
            peer["settings"]["vnext"][0]["address"] = ip
            if peer == old:
                continue
            c = copy.deepcopy(cfg)
            c["outbounds"][1] = peer
            yield c


def probe(pair):
    i, c = pair
    test = copy.deepcopy(c)
    port = test["inbounds"][0]["port"] = 19200 + i
    p = subprocess.Popen(
        ["/usr/local/bin/vesta-xray", "run", "-c", "stdin:"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        p.stdin.write(json.dumps(test).encode())
        p.stdin.close()
        time.sleep(0.45)
        return p.poll() is None and healthy(port) and healthy(port) and p.poll() is None
    finally:
        if p.poll() is None:
            p.terminate()
        p.wait(timeout=4)


def main():
    if "--refresh" in sys.argv:
        refresh()
        return
    raw = net.current.read_bytes()
    cfg = json.loads(raw)
    if len(cfg["inbounds"]) != 1 or cfg["inbounds"][0]["listen"] != "127.0.0.1": raise ValueError("loopback only")
    if cfg["outbounds"][0]["protocol"] != "blackhole": raise ValueError("default deny required")
    if cfg["routing"]["rules"] != [
        dict(
            type="field", domain=["full:api.openai.com","full:auth.openai.com","full:chatgpt.com"], port="443", outboundTag="api"
        )
    ]: raise ValueError("unexpected routing rules")
    port = cfg["inbounds"][0]["port"]
    up = healthy(port, active=True)
    previous = (state / "provider").read_text() if (state / "provider").exists() else ""
    if up and previous == "aliyun":
        up = healthy(port)
    elif not up and previous != "aliyun":
        up = healthy(port)
    route("openai" if up else "aliyun")
    if not recent(poolfile, 1800) and not recent(state / "attempt", 180):
        (state / "attempt").touch()
        try:
            refresh()
        except Exception as e:
            print("Subscription retained", type(e).__name__)
    if up or recent(state / "scan", 180) or not poolfile.exists():
        return
    (state / "scan").touch()
    peers = list(candidates(cfg))[:32]
    # Test any preferred port separately before any secondary group.
    split = sum(
        c["outbounds"][1]["settings"]["vnext"][0]["port"] == CLIENT_PORT for c in peers
    )
    groups = [peers[:split]] if split else []
    groups.extend(peers[n : n + 4] for n in range(split, len(peers), 4))
    for group in groups:
        if healthy(port) and healthy(port):
            route("openai")
            return
        route("aliyun")
        with cf.ThreadPoolExecutor(4) as pool:
            passed = list(pool.map(probe, enumerate(group)))
        for candidate, ok in zip(group, passed):
            if not ok:
                continue
            if net.current.read_bytes() != raw:
                return
            put(base / "previous.json", raw)
            try:
                net.apply(json.dumps(candidate).encode())
                if not healthy(port) or not healthy(port):
                    raise ValueError
                route("openai")
                print(
                    "Validated new subscription route",
                    "preferred"
                    if candidate["outbounds"][1]["settings"]["vnext"][0]["port"]
                    == CLIENT_PORT
                    else "alternative",
                    flush=True,
                )
                return
            except Exception:
                net.apply(raw)
                return
    print("No healthy peer. Using domestic fallback.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("watch error", type(exc).__name__)
        sys.exit(1)
