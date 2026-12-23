"""No external calls: probe decisions, credential boundaries and provider recovery."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import codex_bridge as bridge
import engines
import net_watch as net
import vesta_mod_route as route
import worker


class Network(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (
            patch.object(net, "STATE", self.root / "provider"),
            patch.object(net, "_local", None),
            patch.dict(os.environ, CREDENTIALS_DIRECTORY=tmp.name),
            patch.object(worker, "cred", self.root),
            patch.object(route, "QUOTA", self.root / "quota"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_tls_without_login_or_redirect(self):
        for code in (200, 401, 429, 302, 403, 500, 503):
            with (
                self.subTest(code=code),
                patch.object(net.http.client, "HTTPSConnection") as dial,
            ):
                conn = dial.return_value
                conn.getresponse.return_value.__enter__.return_value.status = code
                self.assertEqual(net.reachable(), code in (200, 401, 429))
                dial.assert_called_once_with("api.openai.com", timeout=3)
                conn.request.assert_called_once_with(
                    "GET", "/v1/models", headers={"Connection": "close"}
                )
                conn.close.assert_called_once()

    def test_transport_failure(self):
        for failure in (
            TimeoutError(),
            OSError(),
            net.http.client.BadStatusLine("invalid"),
        ):
            with patch.object(net.http.client, "HTTPSConnection") as dial:
                dial.return_value.request.side_effect = failure
                self.assertEqual(net.probe(), "aliyun")
                self.assertEqual(dial.call_count, 2)

    def test_single_failure_does_not_switch(self):
        with patch.object(net, "reachable", side_effect=[False, True]):
            self.assertEqual(net.refresh(), "openai")
            self.assertEqual(net.current(), "openai")

    def test_failover_and_recovery(self):
        (self.root / "aliyun").write_text("mock-only")
        with (
            patch.object(net, "reachable", side_effect=[False, False, True]),
            patch.object(route, "cloud_state", return_value="connected"),
            patch.object(route, "pressure", return_value=""),
        ):
            self.assertEqual(net.refresh(), "aliyun")
            self.assertEqual(route.choices("pc"), [])
            self.assertTrue(bridge.offline())
            self.assertEqual(net.refresh(), "openai")
            self.assertEqual(route.choices(), ["cloud"])
            self.assertFalse(bridge.offline())

    def test_missing_and_empty_secondary_credentials(self):
        net.STATE.write_text("aliyun")
        self.assertFalse(bridge.offline())
        (self.root / "aliyun").write_text(" \n")
        self.assertFalse(bridge.offline())

    def test_stale_malformed_and_missing_state(self):
        for state in ("stale", "invalid", "missing"):
            with (
                self.subTest(state=state),
                patch.object(net, "_local", None),
                patch.object(net, "probe", return_value="openai") as probe,
            ):
                net.STATE.write_text("aliyun" if state == "stale" else "?")
                if state == "stale":
                    os.utime(net.STATE, (1, 1))
                if state == "missing":
                    net.STATE.unlink()
                self.assertEqual(net.current(), "openai")
                self.assertEqual(net.current(), "openai")
                probe.assert_called_once()
                net.STATE.write_text("aliyun")
                self.assertEqual(net.current(), "aliyun")

    def test_secondary_request_uses_separate_key_and_max_effort(self):
        net.STATE.write_text("aliyun")
        (self.root / "aliyun").write_text("mock-secondary")
        body = dict(model=engines.BASE, input="hello", reasoning={"effort": "low"})
        with (
            patch.object(worker.u, "build_opener") as opener,
            patch.object(worker, "keyfile") as key,
        ):
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"status":"completed"}'
            self.assertEqual(worker.api(body)["status"], "completed")
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, bridge.BASE_CN + "/responses")
            self.assertEqual(req.get_header("Authorization"), "Bearer mock-secondary")
            wire = json.loads(req.data)
            self.assertEqual(wire["model"], bridge.BACKUP)
            self.assertEqual(wire["reasoning"]["effort"], "max")
            self.assertNotIn("prompt_cache_key", wire)
            self.assertIn(
                "搜索暂不可用", worker.api(dict(body, tools=[{"type": "web_search"}]))
            )
            key.read_text.assert_not_called()
            opener.return_value.open.assert_called_once()

    def test_backup_app_server_receives_only_the_secondary_key(self):
        # No primary key file exists. The fallback must start without reading it.
        net.STATE.write_text("aliyun")
        (self.root / "aliyun").write_text("mock-secondary")
        with (
            patch.object(bridge, "executable", return_value="mock-cli"),
            patch.object(bridge.subprocess, "Popen") as launch,
            bridge.server(None, 10) as (send, _, _),
        ):
            env = launch.call_args.kwargs["env"]
            conf = (Path(env["CODEX_HOME"]) / "config.toml").read_text()
            self.assertTrue(send.backup)
            self.assertEqual(env["VESTA_OPENAI_KEY"], "mock-secondary")
            self.assertIn(bridge.BASE_CN, conf)
            self.assertNotIn("api.openai.com", conf)
            self.assertNotIn("mock-secondary", conf)

    def test_all_model_choices_become_backup_in_new_api_thread(self):
        for model in engines.MODELS:
            sent = []

            def send(**kw):
                sent.append(kw)

            send.backup = True
            replies = iter(
                [
                    {"id": 1, "result": {}},
                    {
                        "id": 2,
                        "result": {"thread": {"id": "test"}, "model": bridge.BACKUP},
                    },
                    {"id": 3, "result": {"turn": {"id": "t"}}},
                    {
                        "method": "item/completed",
                        "params": {
                            "threadId": "test",
                            "turnId": "t",
                            "item": {"type": "agentMessage", "text": "ok"},
                        },
                    },
                    {
                        "method": "turn/completed",
                        "params": {
                            "threadId": "test",
                            "turn": {"id": "t", "status": "completed"},
                        },
                    },
                ]
            )
            t = bridge.CodexThread((send, lambda: next(replies), "/tmp"), model, "", [])
            self.assertEqual(t.turn([], "low", None), "ok")
            self.assertEqual(sent[2]["params"]["model"], bridge.BACKUP)
            self.assertEqual(sent[3]["params"]["effort"], "max")

    def test_account_protocols_use_authenticated_model(self):
        root = Path(__file__).resolve().parents[1]
        for folder in ("account", "windows/account"):
            spec = importlib.util.spec_from_file_location(
                "account_bridge", root / folder / "codex_bridge.py"
            )
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sent = []

            def send(**kw):
                sent.append(kw)

            send.login = True
            seq = iter(
                [
                    {"id": 1, "result": {}},
                    {"id": 90, "result": {"account": {"type": "chatgpt"}}},
                    {"id": 2, "result": {"thread": {"id": "a"}, "model": engines.BASE}},
                ]
            )
            t = mod.CodexThread((send, lambda: next(seq), "/tmp"), engines.BASE, "", [])
            self.assertEqual(t.model, engines.BASE)
            self.assertEqual(sent[2]["method"], "account/read")
            self.assertEqual(sent[3]["params"]["sandbox"], "read-only")
