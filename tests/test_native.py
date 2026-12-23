"""Check the tool surface of the actual installed binary without a network model."""

import time, unittest, threading, json
from unittest.mock import patch
from http.server import HTTPServer
from test_isolation import FakeProvider
import codex_bridge as bridge
import skills_vesta as sv
import engines


class Native(unittest.TestCase):
    @unittest.skipUnless(bridge.executable(), "requires Codex CLI")
    def test_native_wire(self):
        with HTTPServer(("127.0.0.1", 0), FakeProvider) as srv:
            thread = threading.Thread(target=srv.serve_forever, daemon=True)
            thread.start()
            config = bridge.CONFIG.replace(
                "https://api.openai.com/v1", f"http://127.0.0.1:{srv.server_port}/v1"
            )
            try:
                with (
                    patch.object(bridge, "CONFIG", config),
                    self.assertRaises(bridge.BridgeError),
                ):
                    with bridge.server(
                        "test-key-only", time.monotonic() + 15, True
                    ) as transport:
                        t = bridge.CodexThread(
                            transport,
                            engines.BASE,
                            "test",
                            [sv.spec("cloud_status", "status")],
                            native=True,
                        )
                        t.turn(
                            [dict(type="text", text="test")],
                            "low",
                            lambda *a: self.fail(),
                        )
            finally:
                srv.shutdown()
                thread.join()
            body = srv.body
            catalog = json.dumps(body)
            self.assertIn("spawn_agent", catalog)
            self.assertIn("cloud_status", catalog)
            for blocked in [
                "view_image",
                "declare const tools: { exec_command(",
                "request_host",
                "backend_code",
                "web_search",
            ]:
                self.assertNotIn(blocked, catalog)
            self.assertEqual(body["model"], engines.BASE)
            self.assertNotIn(body.get("service_tier"), ("fast", "priority"))
            self.assertFalse(body["store"])

    def test_unrequested_capabilities_refused(self):
        sent = []
        seq = iter(
            [
                {"id": 1, "result": {}},
                {"id": 2, "result": {"thread": {"id": "m"}, "model": engines.BASE}},
                {"id": 3, "result": {"turn": {"id": "t"}}},
                {
                    "id": 54,
                    "method": "item/commandExecution/requestApproval",
                    "params": {"threadId": "m", "turnId": "t"},
                },
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": "m",
                        "turnId": "t",
                        "item": {
                            "type": "agentMessage",
                            "phase": "final_answer",
                            "text": "ok",
                        },
                    },
                },
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "m",
                        "turn": {"id": "t", "status": "completed"},
                    },
                },
            ]
        )
        t = bridge.CodexThread(
            (lambda **a: sent.append(a), lambda: next(seq), "/tmp"),
            engines.BASE,
            "test",
            [],
            native=True,
        )
        self.assertEqual(
            t.turn([dict(type="text", text="x")], "low", lambda *a: self.fail()), "ok"
        )
        self.assertEqual(sent[-1]["error"]["code"], -32601)
        opts = sent[2]["params"]
        self.assertEqual(opts["environments"], [])
        self.assertEqual(opts["sandbox"], "read-only")
