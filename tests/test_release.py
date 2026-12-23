from pathlib import Path
import tempfile, unittest
from unittest.mock import patch
import publisher as p
import supervisor_tools as st
import fleet


class Release(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for key in ("CLOUD", "ECHO", "STATE"):
            d = Path(t.name, key)
            d.mkdir()
            obj = patch.object(p, key, d)
            obj.start()
            self.addCleanup(obj.stop)
        self.src = p.CLOUD / "mind.py"
        self.src.write_text("version = 1\n")
        self.update = dict(
            path=str(self.src),
            action="patch",
            find="version = 1",
            text="version = 2",
            revision=p.revision(p.read(self.src)),
        )

    def test_paths_and_syntax(self):
        for file in [
            p.CLOUD / "hostfiles.py",
            p.CLOUD / "net_watch.py",
            p.ECHO / "viewauth.py",
            p.ECHO / "webadmin.py",
            p.ECHO / "offload.py",
            p.ECHO / "gateway.py",
            p.CLOUD / "../mind.py",
            Path("/etc/hosts"),
            p.CLOUD / "os.py",
        ]:
            with self.assertRaises(ValueError):
                p.target(str(file))
        with self.assertRaises(ValueError):
            p.plan([dict(self.update, revision="bad")])
        with self.assertRaises(SyntaxError):
            p.plan([dict(self.update, text="def bad (")])
        with self.assertRaises(ValueError):
            p.plan([dict(self.update, action="delete")])
        self.assertEqual(p.read(self.src), "version = 1\n")

    def test_rollback(self):
        receipts = []
        with patch.object(p, "idle"), patch.object(p, "activate"):
            p.handle(dict(op="apply", changes=[self.update]), receipts.append)
            self.assertEqual(p.load(receipts[0]["id"])["state"], "已生效")
            self.assertEqual(p.read(self.src), "version = 2\n")
            p.handle(dict(op="rollback", id=receipts[0]["id"]), receipts.append)
            self.assertEqual(p.read(self.src), "version = 1\n")

    def test_crash(self):
        receipts = []
        with (
            patch.object(p, "idle"),
            patch.object(p, "ctl"),
            patch.object(p, "activate", side_effect=[RuntimeError, None]),
        ):
            p.handle(dict(op="apply", changes=[self.update]), receipts.append)
            self.assertEqual(p.read(self.src), "version = 1\n")
            self.assertIn("已回滚", p.load(receipts[0]["id"])["state"])

    def test_busy(self):
        with (
            patch.object(p, "idle", side_effect=RuntimeError),
            patch.object(p, "activate") as fake,
        ):
            p.handle(dict(op="apply", changes=[self.update]), lambda x: None)
            fake.assert_not_called()
            self.assertEqual(p.read(self.src), "version = 1\n")

    def test_routing(self):
        self.assertFalse(
            {"backend_code", "request_host"} & {t["name"] for t in fleet.BASIC}
        )
        direct = st.Direct(None, 10**10)
        with patch.object(fleet, "rpc", return_value={"error": "denied"}) as fun:
            direct.call("backend_code", dict(op="list"))
            self.assertEqual(fun.call_args.args[0], "/run/vesta-publish.sock")
            for kind in ["pc", "cloud"]:
                st.Direct(None, 10**10).call(
                    "request_host",
                    dict(target=kind, purpose="test", command="echo test"),
                )
                self.assertEqual(
                    fun.call_args.args[0], "/run/vesta-offload/compute.sock"
                )
                self.assertIn("review_v1", fun.call_args.args[1])

    def test_web(self):
        import mind
        import tasks

        self.addCleanup(setattr, tasks, "DB", tasks.DB)
        tasks.DB = p.STATE / "test.db"
        tasks.setup()
        mind.team.setup()
        mind.observatory.setup()

        with (
            patch.object(mind, "choose", return_value="low"),
            patch.object(fleet, "codex_turn") as chat,
            patch.object(
                mind.hostfiles, "respond", return_value={"valid": True}
            ) as files,
            patch.object(fleet, "rpc", side_effect=AssertionError),
        ):

            def run(*args, **kw):
                self.assertIn("backend_code", {x["name"] for x in args[4]})
                args[5]("host_file", dict(path="/vesta/test.txt", op="read"))
                return "{}"

            chat.side_effect = run
            mind.decide("", {"用户原话": "test"}, dict())
            files.assert_called_once_with(
                dict(path="/vesta/test.txt", op="read"), web=True
            )
