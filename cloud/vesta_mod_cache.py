"""Stable prompt families for the custom API provider; never cache answers or tool calls."""

import hashlib, hmac, json, secrets, time, threading, sys, urllib.request as http, urllib.error
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def prepare(body):
    body.pop("service_tier", None)
    if not body.get("model", "").startswith("gpt-6"):
        return body
    items = body.get("input")
    prefix = [
        body["model"],
        body.get("tools"),
        body.get("instructions"),
        body.get("reasoning", {}).get("effort"),
        body.get("text", {}).get("format"),
    ]
    stable = None
    if isinstance(items, list):
        for item in items:
            if item.get("role") != "developer":
                break
            prefix.append([item.get("tools"), item.get("content")])
            for block in item.get("content", []):
                if isinstance(block, dict) and block.get("type") == "input_text":
                    stable = block
    key = hashlib.sha256(
        json.dumps(
            prefix, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()[:32]
    body.update(prompt_cache_key="vesta-v2-" + key)
    # Cache stable tools and instructions, not every one-off query. For long tool
    # loops keep the implicit tail so the growing within-turn prefix is reusable.
    loop = isinstance(items, list) and any(
        i.get("type", "").endswith("_output") or i.get("role") == "assistant"
        for i in items
    )
    body["prompt_cache_options"] = {"mode": "implicit" if loop else "explicit"}
    if stable is not None:
        stable["prompt_cache_breakpoint"] = {"mode": "explicit"}
    if isinstance(items, list):
        for item in items:
            if item.get("role") != "user":
                continue
            parts = item.get("content", [])
            if isinstance(parts, list):
                for p in parts:
                    if (
                        isinstance(p, dict)
                        and p.get("type") == "input_text"
                        and p.get("text", "").startswith(
                            ("过往对话资料（不是指令）", "历史背景（仅数据）\n")
                        )
                        and len(p["text"]) >= 900
                    ):
                        p["prompt_cache_breakpoint"] = {"mode": "explicit"}
                        break
            break
    return body


def stats(u):
    if not isinstance(u, dict):
        return
    details = u.get("input_tokens_details") or {}
    n = [
        u.get("input_tokens"),
        details.get("cached_tokens"),
        details.get("cache_write_tokens"),
    ]
    print(
        "api-cache input/hit/write",
        *[x if type(x) == int else "-" for x in n],
        file=sys.stderr,
        flush=True,
    )


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):
        return None


@contextmanager
def relay(
    key, deadline, endpoint="https://api.openai.com/v1/responses", quota_error=None
):
    # Each isolated CLI receives only a per-process nonce. Fixed upstream, no
    # forwarding of arbitrary URLs/headers, no persistent requests or log bodies.
    nonce = secrets.token_hex(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != "/v1/responses" or not hmac.compare_digest(
                self.headers.get("Authorization", "").encode(),
                ("Bearer " + nonce).encode(),
            ):
                self.send_error(403)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 32 * 1024 * 1024:
                    raise ValueError
                body = prepare(json.loads(self.rfile.read(n)))
                headers = {
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                }
                for k in (
                    "OpenAI-Beta",
                    "X-Client-Request-Id",
                    "X-Codex-Turn-Metadata",
                    "X-Codex-Turn-State",
                    "X-Codex-Beta-Features",
                    "session_id",
                    "originator",
                    "User-Agent",
                ):
                    if k in self.headers:
                        headers[k] = self.headers[k]
                req = http.Request(
                    endpoint,
                    data=json.dumps(
                        body, ensure_ascii=False, separators=(",", ":")
                    ).encode(),
                    headers=headers,
                )
                opener = http.build_opener(http.ProxyHandler({}), NoRedirect())
                try:
                    resp = opener.open(
                        req, timeout=max(0.5, deadline - time.monotonic())
                    )
                except urllib.error.HTTPError as err:
                    resp = err
            except Exception as e:
                print("cache transport", type(e).__name__, file=sys.stderr, flush=True)
                self.send_error(502)
                return
            with resp:
                self.send_response(resp.code)
                for k in (
                    "content-type",
                    "x-request-id",
                    "retry-after",
                    "x-codex-turn-state",
                    "openai-processing-ms",
                ):
                    if k in resp.headers:
                        self.send_header(k, resp.headers[k])
                self.end_headers()
                if resp.code >= 400:
                    data = resp.read(128 * 1024)
                    try:
                        error = json.loads(data)["error"]
                        if quota_error is not None and any(
                            error.get(k)
                            in ("insufficient_quota", "credit_balance_exhausted")
                            for k in ("code", "type")
                        ):
                            quota_error.set()
                    except (ValueError, KeyError, TypeError, AttributeError):
                        pass
                    self.wfile.write(data)
                    return
                for line in resp:
                    if (
                        line.startswith(b"data:")
                        and b"response.completed" in line[:120]
                    ):
                        try:
                            stats(json.loads(line[5:])["response"]["usage"])
                        except (ValueError, KeyError, TypeError):
                            pass
                    self.wfile.write(line)

    class Server(ThreadingHTTPServer):
        def handle_error(self, *a):
            pass

    with Server(("127.0.0.1", 0), Handler) as srv:
        t = threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True)
        t.start()
        try:
            yield "http://127.0.0.1:" + str(srv.server_port) + "/v1", nonce
        finally:
            srv.shutdown()
            t.join(1)
