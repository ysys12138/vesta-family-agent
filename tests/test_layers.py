import tempfile, time, unittest, json
from pathlib import Path
from unittest.mock import Mock
import tasks, team, recall, observatory as obs, layered as lm, supervision as sup, fleet


def put(k, **kw):
    return lm.configure(k, dict(op="set", **kw))


def reply(text):
    return dict(output=[dict(content=[dict(type="output_text", text=text)])])


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, tasks, "DB", tasks.DB)
        tasks.DB = Path(tmp.name) / "db"
        tasks.setup()
        team.setup()
        obs.setup()
        for n in range(15):
            obs.save_exchange("要求" + str(n), "答复" + str(n), "phone")

    def test_window(self):
        self.assertEqual(len(sup.memory()), 15)
        self.assertEqual(len(sup.prepare("你好")["dialogue"]["memory"]), 3)
        self.assertEqual(put("main_memory", turns=12), dict(turns=12))
        team.setup()
        self.assertEqual(len(sup.memory()), 12)
        self.assertIn("error", put("main_memory", turns=1000))
        self.assertEqual(len(sup.memory()), 12)
        put("main_memory", turns=0)
        self.assertEqual(sup.memory(), [])
        self.assertEqual(recall.fetch(id=1)["rows"][0]["question"], "要求0")
        self.assertTrue(
            set(t["name"] for t in lm.TOOLS).isdisjoint(t["name"] for t in fleet.BASIC)
        )

    def test_summary(self):
        api = Mock(return_value=reply("材料一[1]"))
        self.assertTrue(lm.update(api, "m"))
        self.assertFalse(lm.update(api, "m"))
        self.assertEqual(api.call_count, 1)
        self.assertEqual(lm.state()["memory_summary"]["through"], 15)
        for i in range(6):
            obs.save_exchange("下一条", "材料二")
        api.return_value = reply("更新[21]")
        self.assertTrue(lm.update(api, "m"))
        payload = json.loads(api.call_args.args[0]["input"])
        self.assertEqual(payload["旧摘要"], "材料一[1]")
        self.assertEqual([r[0] for r in payload["新增对话"]], list(range(16, 22)))
        self.assertEqual(lm.state()["memory_summary"]["through"], 21)
        self.assertNotIn("更新[21]", str(sup.prepare("你好")))

    def test_safe_retry(self):
        with self.assertRaises(RuntimeError):
            lm.update(lambda *_: "offline", "m")
        self.assertEqual(lm.state()["memory_summary"]["through"], 0)

        def race(*a):
            put("memory_summary", text="手工调整", revision=0)
            return reply("过时的版本")

        self.assertFalse(lm.update(race, "m"))
        self.assertIn("error", put("memory_summary", text="过时", revision=0))
        self.assertEqual(lm.state()["memory_summary"]["text"], "手工调整")
        self.assertIn("error", put("memory_summary", text="超" * 1800, revision=1))

    def test_pending(self):
        with tasks.db() as c:
            c.execute("insert into inbox(id,state,stamp) values(22,'处理中',1)")
        obs.save_exchange("临时委派", "主智能体正在处理，编号22。")
        lm.update(lambda *_: reply("已整理"), "m")
        self.assertEqual(lm.state()["memory_summary"]["through"], 15)
        with tasks.db() as c:
            c.execute("update inbox set state='已处理',outcome='结果' where id=22")
        lm.configure("memory_summary", dict(op="refresh"))
        api = Mock(return_value=reply("已补充"))
        self.assertTrue(lm.update(api, "m"))
        self.assertIn("结果", api.call_args.args[0]["input"])

    def test_tasks(self):
        with tasks.db() as c:
            for s in ("待安排", "执行中", "等待中", "已完成", "已取消", "已暂停"):
                c.execute(
                    "insert into jobs(goal,criteria,state,priority,due,report) values('工作','合格',?,10,0,?)",
                    (s, s + "报告"),
                )
        captured = {}

        def decide(prompt, data, *a):
            captured.update(data)
            return dict(action="answer", edits=[], reply="好")

        sup.supervise("你好", "", sup.memory(), decide)
        self.assertEqual(
            {r["status"] for r in captured["已有目标"]}, {"待安排", "等待中", "执行中"}
        )
        self.assertNotIn("已完成报告", str(captured))
        self.assertIn(
            "已完成报告",
            lm.Search().call(dict(source="task", query="已完成"))["rows"][0]["answer"],
        )

    def test_policy(self):
        put("memory_policy", match="all", context_tokens=1200, retrieval_tokens=1000)
        self.assertEqual(
            lm.Search().call(dict(query="要求 答复12"))["rows"][0]["id"], 13
        )
        obs.save_exchange("测试", "长" * 3200)
        ctx = lm.context(sup.memory(), lm.state())
        self.assertLessEqual(lm.tokens(lm.compact(ctx)), 1200)
        pos = 0
        chunks = []
        while True:
            query = lm.Search()
            page = query.call(dict(source="chat", id=16, offset=pos))
            chunks.append(page["rows"][0]["excerpt"])
            self.assertLessEqual(query.spent, 1000)
            pos = page["next_offset"]
            if not pos:
                break
            self.assertIn("error", query.call(dict(id=16)))
        self.assertEqual("".join(chunks), "测试\n" + "长" * 3200)
