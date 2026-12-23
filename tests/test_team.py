import tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
import team, supervision as sup, tasks, background


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.orig = tasks.DB
        tasks.DB = Path(tmp.name) / "data"
        self.addCleanup(setattr, tasks, "DB", self.orig)
        tasks.setup()
        team.setup()
        import observatory
        observatory.setup()

    def test_no_supervisor(self):
        fail = Mock(side_effect=AssertionError)
        job = sup.handle(dict(event="prepare", text="你好"), fail)["dialogue"]
        self.assertEqual(
            sup.handle(
                dict(
                    event="finish",
                    text="你好",
                    briefing={"summary": "问好", "route": "done"},
                    name=job["name"],
                    version=1,
                ),
                fail,
            ),
            {},
        )
        sup.handle(dict(event="record",text="你好",reply="你好呀"), fail)
        self.assertEqual(sup.memory()[0]["answer"], "你好呀")
        fail.assert_not_called()

    def test_handoff(self):
        fail = Mock(side_effect=AssertionError)
        r = sup.handle(
            dict(
                event="finish",
                text="请持续跟进",
                briefing={"summary": "跟进", "route": "assign"},
                name="对话",
                version=1,
            ),
            fail,
        )
        self.assertIn("转交", r["reply"])
        with tasks.db() as c:
            self.assertEqual(
                c.execute("select count(*) from inbox where state='待处理'").fetchone()[
                    0
                ],
                1,
            )
        fail.assert_not_called()
        boss = Mock(return_value=dict(action="answer", id=0, edits=[], reply="已澄清"))
        self.assertEqual(
            sup.handle(
                dict(
                    event="finish",
                    text="遇到问题",
                    briefing={"route": "consult"},
                    name="对话",
                    version=1,
                ),
                boss,
            )["reply"],
            "已澄清",
        )
        boss.assert_called_once()

    def test_live_revoke(self):
        with tasks.db() as c:
            e = team.profile(
                "专员", "work", "独立计算", "不确定上报", "low", ["compute"]
            )
            team.change(c, [dict(e, action="create")], {})
            c.execute(
                "insert into jobs(goal,criteria,due,priority,brief,agent,state) values('测试','测试',0,20,'测试','专员','执行中')"
            )
            j = dict(c.execute("select * from jobs").fetchone())
            self.assertTrue(background.active(c, j))
            team.change(c, [dict(e, action="remove")], {"专员": 1})
            self.assertNotIn("专员", team.roster(c))
            self.assertFalse(background.active(c, j))
            self.assertEqual(
                c.execute("select state from jobs").fetchone()[0], "已暂停"
            )
            team.change(c, [dict(e, action="rollback", version=1)], {"专员": 2})
            self.assertEqual(team.roster(c)["专员"]["version"], 3)
            self.assertFalse(background.active(c, j))

    def test_edit_rejects_stale(self):
        with tasks.db() as c:
            p = team.roster(c)["对话"]
            e = dict(p, action="edit", instructions="短答", tools=["clock"])
            team.change(c, [e], {"对话": 1})
            with self.assertRaises(ValueError):
                team.change(c, [e], {"对话": 1})
            with self.assertRaises(ValueError):
                team.change(c, [dict(e, tools=["shell"])], {"对话": 2})
        self.assertEqual(sup.prepare("hi")["dialogue"]["tools"], ["clock"])
        response = sup.handle(
            dict(
                event="finish",
                text="消息",
                briefing={"route": "assign"},
                name="对话",
                version=1,
            ),
            Mock(),
        )
        self.assertIn("已被替换", response["reply"])


if __name__ == "__main__":
    unittest.main()
