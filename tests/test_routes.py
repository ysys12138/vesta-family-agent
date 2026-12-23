import json, tempfile, time, unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch, Mock
import worker, engines, supervision, tasks, team, observatory, fleet, mind
import vesta_mod_route as r, codex_bridge as b, vesta_mod_cache as cache


class FakeThread:
    backup = False
    tier = None
    model = engines.BASE

    def turn(self, content, effort, call, **kw):
        return "api"


class Account(FakeThread):
    tier = "account"

    def __init__(self, *a, **kw):
        self.node = kw.get("node", "cloud")
        self.tier = self.node + "-account"

    def turn(self, *a, **kw):
        assert r.ACTIVE.get()
        return "login"


class Routes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.server = Mock(side_effect=lambda *a: nullcontext([]))
        self.api = FakeThread()
        for obj, name, m in [
            (tasks, "DB", path / "state"),
            (r, "QUOTA", path / "flag"),
            (r, "available", lambda: True),
            (r, "pressure", lambda: ""),
            (r, "cloud_state", lambda: "offline"),
            (b, "offline", lambda: False),
            (r, "Remote", Account),
            (b, "server", self.server),
            (b, "CodexThread", lambda *a, **kw: self.api),
        ]:
            ctx = patch.object(obj, name, m)
            ctx.start()
            self.addCleanup(ctx.stop)
        tasks.setup()
        team.setup()
        observatory.setup()

    def ask(self, effort="low", invoke=None):
        return r.run(
            "dummy", time.monotonic() + 10, engines.BASE, "", [], [], effort, invoke
        )

    def test_auto(self):
        with patch.object(r, "cloud_state", lambda: "connected"):
            for effort in ("low", "medium", "high", "xhigh", "max"):
                for web in (True, False):
                    with r.policy(web):
                        self.assertEqual(self.ask(effort)[1], "cloud-account")
        self.server.assert_not_called()

    def test_resources(self):
        with patch.object(r, "cloud_state", lambda: "connected"):
            for reason in ("memory", "storage", "cpu"):
                with patch.object(r, "pressure", lambda: reason):
                    self.assertEqual(self.ask()[1], "pc-account")
                    self.assertEqual(r.choices("cloud"), ["cloud"])
                    with patch.object(r, "available", lambda: False):
                        self.assertEqual(self.ask()[1], "cloud-account")
            self.assertEqual(r.choices("pc"), ["pc", "cloud"])

    def test_rejected(self):
        class Invalid(Account):
            def __init__(self,*a,**kw):raise r.Rejected("login","cloud")
        with (
            patch.object(r, "cloud_state", lambda: "connected"),
            patch.object(r,"Remote",Invalid),
        ):
            self.assertEqual(self.ask()[0], "api")

    def test_no_classifier(self):
        with patch.object(worker, "infer", side_effect=AssertionError):
            self.assertEqual(mind.choose(engines.BASE, "", {"用户原话": "ok"}), "low")

    def test_cloud_down(self):
        with (
            patch.object(r, "cloud_state", lambda: "connected"),
            patch.object(b, "offline", lambda: True),
        ):
            self.api.backup = True
            self.assertEqual(self.ask()[1], "aliyun")

    def test_pc_not_on_quota(self):
        with patch.object(r, "cloud_state", lambda: "limit"):
            self.assertEqual(self.ask("max")[0], "api")

    def test_never_repeat_started_account(self):
        class Lost(Account):
            def turn(self, content, effort, call, **kwargs):
                call("compute", {})
                raise b.BridgeError("lost", "account")

        with (
            r.policy(True),
            patch.object(r, "cloud_state", lambda: "connected"),
            patch.object(r, "Remote", Lost),
        ):
            op = Mock()
            with self.assertRaises(b.BridgeError):
                self.ask(invoke=op)
            op.assert_called_once()
            self.server.assert_not_called()

    def test_online_again(self):
        with (
            r.policy(True),
            patch.object(r, "cloud_state", side_effect=["login", "connected"]),
        ):
            self.assertEqual(self.ask()[0], "api")
            self.assertEqual(self.ask()[0], "login")
        self.server.assert_called_once()

    def test_offline_web_search_and_summary(self):
        with (
            r.policy(True),
            patch.object(r, "available", return_value=False),
            patch.object(b, "offline", return_value=False),
            patch.object(worker, "keyfile") as key,
            patch.object(worker.u, "build_opener") as op,
        ):
            key.read_text.return_value = "test"
            for data in [
                dict(vesta_summary_web=True, instructions="sum"),
                dict(tools=[dict(type="web_search")]),
            ]:
                worker.api(dict(input="test", model=engines.BASE, **data))
            self.assertEqual(op.call_count, 2)

    def test_offline_web_background(self):
        import background

        with tasks.db() as c:
            c.execute(
                "insert into jobs(goal,state,agent,due,priority,account_only) values('job','待安排','执行',0,1,1)"
            )
        with patch.object(r, "available", return_value=False):
            self.assertEqual(background.claim()["account_only"], 1)

    def test_quota(self):
        self.api.turn = Mock(side_effect=b.BridgeError("x", "credit"))
        with self.assertRaises(b.BridgeError):
            self.ask()
        self.assertTrue(r.exhausted())
        with self.assertRaises(b.BridgeError):
            self.ask()
        self.server.assert_called_once()

    def test_no_replay(self):
        def after(content, e, call, **kw):
            call("compute", {})
            raise b.BridgeError("x", "credit")

        self.api.turn = after
        invoke = Mock()
        with self.assertRaises(b.BridgeError):
            self.ask(invoke=invoke)
        invoke.assert_called_once()
        self.assertTrue(r.exhausted())

    def test_no_switch_on_rate_limit_or_auth(self):
        for signal in ("429", "401 unauthorized"):
            self.api.turn = lambda *a, **kw: b.fail(signal)
            with self.assertRaises(b.BridgeError):
                self.ask()
            self.assertFalse(r.exhausted())

    def test_web(self):
        p = supervision.handle(dict(event="prepare", web=True, text="hello"), None)
        self.assertTrue(p["dialogue"]["account_only"])
        self.assertFalse(
            supervision.handle(dict(event="prepare", text="hello"), None)["dialogue"][
                "account_only"
            ]
        )
        with patch.object(r, "available", lambda: False):
            result = supervision.handle(
                dict(event="prepare", web=True, text="hello"), None
            )
            self.assertTrue(result["dialogue"]["account_only"])
            with r.policy(True):
                self.assertEqual(self.ask()[0], "api")
        with patch.object(
            supervision,
            "supervise",
            side_effect=lambda *a: "web" if r.PREFER.get() else "phone",
        ):
            self.assertEqual(
                supervision.handle(
                    dict(event="prepare", web=True, text="主智能体，hi"), None
                )["reply"],
                "web",
            )

    def test_key(self):
        def body(t, role="foo"):
            return cache.prepare(
                dict(
                    service_tier="fast",
                    model=engines.BASE,
                    input=[
                        dict(
                            role="developer",
                            id=t,
                            content=[dict(type="input_text", text=role)],
                        ),
                        dict(role="user", content=[dict(type="input_text", text=t)]),
                    ],
                )
            )

        a = body("A")
        self.assertNotIn("service_tier", a)
        self.assertEqual(a["prompt_cache_key"], body("B")["prompt_cache_key"])
        self.assertNotEqual(a["prompt_cache_key"], body("A", "bar")["prompt_cache_key"])
        self.assertIn("prompt_cache_breakpoint", a["input"][0]["content"][0])
        self.assertNotIn("prompt_cache_breakpoint", a["input"][1]["content"][0])

    def test_parallel(self):
        with (
            r.policy(True),
            patch.object(fleet, "run", side_effect=lambda *a: r.PREFER.get()),
        ):
            self.assertEqual(
                fleet.batch(
                    [dict(name="执行", mission="q", model="", effort="")],
                    {},
                    time.monotonic() + 2,
                ),
                [True],
            )


Original = r.Remote
