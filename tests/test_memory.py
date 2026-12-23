import contextlib, io, unittest, json, tempfile, time
from pathlib import Path
from unittest.mock import patch

import tasks, team, observatory as obs, supervision as sup, recall, fleet, background


class Memory(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, tasks, "DB", tasks.DB)
        tasks.DB = Path(temp.name) / "goals.db"
        tasks.setup()
        team.setup()
        obs.setup()

    def test_admin_view_is_not_the_guest_preview(self):
        answer = "关于 token 用量的解释。" + "正文。" * 620 + "最后一行"
        obs.save_exchange("如何估算 token 用量？", answer, "phone")
        obs.save_exchange("一条仅限网页的消息", "主智能体正在处理，编号78。", "web")
        with tasks.db() as c:
            c.execute("insert into inbox(id,state,stamp,outcome) values(78,'已处理',1,?)", (answer,))
        obs.notes([dict(mission="讨论密钥管理")], [dict(agent="研究",answer=answer,blocked=False)])
        for flag in (False, "true", 1):
            guest = obs.view(flag)
            self.assertEqual(len(guest["history"]), 1)
            self.assertEqual(guest["history"][0]["reply"], "〔敏感内容已隐藏〕")
            self.assertEqual(guest["work"][0]["result"], "〔敏感内容已隐藏〕")
        owner = obs.view(True)
        self.assertEqual([r["reply"] for r in owner["history"]], [answer, answer])
        self.assertEqual(owner["work"][0]["result"], answer)
        self.assertEqual(owner["work"][0]["topic"], "讨论密钥管理")

    def test_full(self):
        obs.save_exchange("最早的约定", "纸船" + "甲" * 1930 + "约定", "web")
        with tasks.db() as c:
            c.execute("update exchanges set stamp=1")
        for n in range(130):
            obs.save_exchange("第%d题" % n, "对")
        obs.setup()
        self.assertEqual(
            len(recall.fetch(query="纸船", day="1970")["rows"][0]["answer"]), 1934
        )
        self.assertEqual([r['id'] for r in recall.recent()],list(range(1,132)))
        cursor = 0
        ids = []
        while True:
            data = recall.fetch(before=cursor)
            ids.extend(r["id"] for r in data["rows"])
            cursor = data["next_before"]
            if not cursor:
                break
        self.assertEqual(ids, list(range(131, 0, -1)))
        self.assertEqual(len(obs.view(True)["history"]), 60)
        self.assertEqual(recall.selected([1])[0]["question"], "最早的约定")

    def test_pending(self):
        obs.save_exchange("问候", "主智能体正在处理，编号99。稍后说", "web")
        with tasks.db() as c:
            c.execute(
                "insert into inbox(id,state,stamp,outcome) values(99,'已处理',1,'上报完成')"
            )
        self.assertEqual(recall.fetch(query="上报完成")["rows"][0]["ticket"], 99)
        self.assertEqual(
            recall.fetch(source="inbox", id=99)["rows"][0]["answer"], "上报完成"
        )
        self.assertEqual(obs.view(False)["history"], [])
        self.assertEqual(obs.view(True)["history"][0]["reply"], "上报完成")

    def test_scope(self):
        obs.save_exchange("例甲", "蓝色", "phone")
        obs.save_exchange("例乙", "红色", "web")
        obs.save_exchange("例丙", "绿色", "phone")
        for policy, expected in (([], []), ([-2], [2, 3]), ([1, 3], [1, 3])):
            recall.set_policy(policy)
            team.setup()
            self.assertEqual(
                [r["id"] for r in sup.prepare("说话")["dialogue"]["memory"]], expected
            )
        self.assertIn("error", recall.set_policy([9999]))
        with tasks.db() as c:
            agents = team.roster(c)
        group = [
            dict(name="代理" + str(n), mission="帮忙", model="", effort="", history=sel)
            for n, sel in enumerate(([], [1], [-1]))
        ]
        with patch.object(fleet, "run", side_effect=lambda p, m, *args: m):
            ans = fleet.batch(group, agents, 0)
        self.assertEqual(ans[0], "帮忙")
        self.assertIn("例甲", ans[1])
        self.assertNotIn("例乙", ans[1])
        self.assertIn("例丙", ans[2])
        self.assertNotIn("例甲", ans[2])
        self.assertFalse(
            {"recall", "dialogue_memory"}.intersection(t["name"] for t in fleet.BASIC)
        )

    def test_job(self):
        obs.save_exchange("甲约定", "蓝色")
        obs.save_exchange("乙约定", "红色")
        crew = [dict(name="研究", mission="撰写报告", model="", effort="", history=[1])]

        def plan(*a):
            return dict(
                action="create",
                edits=[],
                id=0,
                agent="执行",
                helper="复核",
                checkmode="basic",
                delivery="report",
                criteria="验收",
                brief="试算",
                goal="测试",
                delay=0,
                priority=50,
                agent_history=[-1],
                helper_history=[],
                crew=crew,
            )

        sup.supervise("任务", "", [], plan)
        obs.save_exchange("后发消息", "绿色")
        with tasks.db() as c:
            j = dict(c.execute("select * from jobs").fetchone())
            agents = team.roster(c)
        self.assertEqual(json.loads(j["shared_history"]), dict(agent=[2], helper=[]))
        j.update(profile=agents["执行"], assistant=agents["复核"])
        output = {}

        def run(p, mission, until, valid, delegate=None):
            output[p["name"]] = mission
            if delegate:
                delegate[1](dict(question="验算"))
            return dict(
                agent=p["name"],
                model="a",
                effort="low",
                answer="好",
                blocked=False,
                receipts=[],
            )

        with (
            patch.object(fleet, "run", side_effect=run),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            background.step(j)
        self.assertIn("甲约定", output["研究"])
        self.assertIn("乙约定", output["执行"])
        self.assertNotIn("后发消息", str(output))
        self.assertEqual(output["复核"], "验算")
        self.assertNotIn("甲约定", output["执行"])

    def test_secrets(self):
        obs.save_exchange("如何轮换密钥，密码:DEMO_ONLY", "sk-" + "a" * 32)
        with tasks.db() as c:
            v = str(tuple(c.execute("select question,reply from exchanges").fetchone()))
        self.assertIn("如何轮换密钥", v)
        self.assertNotIn("DEMO_ONLY", v)
        self.assertNotIn("sk-", v)

    def test_reports(self):
        with tasks.db() as c:
            c.execute(
                "insert into rounds(job,n,stamp,brief,answer,review) values(1,1,1,'查','成功','好')"
            )
        obs.notes(
            [dict(mission="出发")],
            [dict(agent="研究", answer="甲" * 2000 + "成功", blocked=False)],
        )
        self.assertIn("好", recall.fetch(source="round")["rows"][0]["answer"])
        self.assertEqual(
            len(recall.fetch(source="work", query="成功")["rows"][0]["answer"]), 2002
        )
