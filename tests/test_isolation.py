"""Run with a fake API key and loopback provider, no external model calls."""

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import codex_bridge as bridge
import skills_vesta as skills


class FakeProvider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.body = body
        self.send_response(401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(
            b'{"error":{"code":"invalid_api_key","message":"invalid_api_key"}}'
        )


class Isolation(unittest.TestCase):
    @unittest.skipUnless(bridge.executable(), "requires Codex CLI")
    def test_payload(self):
        with HTTPServer(("127.0.0.1", 0), FakeProvider) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            config = bridge.CONFIG.replace(
                "https://api.openai.com/v1", f"http://127.0.0.1:{server.server_port}/v1"
            )
            try:
                with (
                    patch.object(bridge, "CONFIG", config),
                    self.assertRaises(bridge.BridgeError),
                ):
                    bridge.agent(
                        {"text": "测试"},
                        "dummy-test-value",
                        "medium",
                        lambda *_: self.fail("unexpected dispatch"),
                        time.monotonic() + 12,
                    )
            finally:
                server.shutdown()
                thread.join()
            body = server.body
            tools = list(body.get("tools", []))
            for item in body["input"]:
                tools.extend(item.get("tools", []))
            flattened = []
            for tool in tools:
                if tool["type"] == "namespace":
                    flattened.extend(tool["tools"])
                else:
                    flattened.append(tool)
            self.assertIn(
                skills.SYSTEM,
                [
                    part.get("text")
                    for i in body["input"]
                    if i.get("role") == "developer"
                    for part in i.get("content", [])
                ],
            )
            self.assertEqual(body["model"], "gpt-6.3-astra")
            self.assertEqual(body["reasoning"]["effort"], "medium")
            self.assertNotIn(body.get("service_tier"), ("fast", "priority"))
            self.assertIs(body["store"], False)
            self.assertCountEqual(
                [t["name"] for t in flattened], [s["name"] for s in skills.TOOLS]
            )
            self.assertTrue(all(t["type"] == "function" for t in flattened))


if __name__ == "__main__":
    unittest.main()
