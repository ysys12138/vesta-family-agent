import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch, Mock
import tasks, mind, fleet, supervision, recall, team, background
import vesta_mod_recovery as recovery
from contextlib import contextmanager
import codex_bridge


def response(text):
    return dict(
        output=[
            dict(
                type="message",
                phase="final_answer",
                content=[dict(type="output_text", text=text)],
            )
        ]
    )


def call(name, **args):
    return dict(
        output=[
            dict(
                type="function_call", name=name, arguments=json.dumps(args), call_id="a"
            )
        ]
    )


def decision(payload, **kw):
    schema = payload["text"]["format"]["schema"]

    def empty(v):
        return (
            v["enum"][0]
            if "enum" in v
            else {"integer": 0, "array": [], "string": ""}[v["type"]]
        )

    d = {k: empty(v) for k, v in schema["properties"].items()}
    return response(json.dumps(dict(d, **kw), ensure_ascii=False))


class Recovery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(setattr, tasks, "DB", tasks.DB)
        tasks.DB = Path(d.name) / "goals.db"
        tasks.setup()
        team.setup()
        mind.observatory.setup()
        self.calls = []
        self.answers = []
        self.starts = []
        self.turns = []
        self.results = []
        self.logs = []
        pending = []

        @contextmanager
        def server(*args):
            def send(**x):
                m = x.get("method")
                p = x.get("params", {})
                if m == "initialize":
                    pending.append(dict(id=x["id"], result={}))
                elif m == "thread/start":
                    self.starts.append(p)
                    pending.append(
                        dict(
                            id=x["id"],
                            result=dict(thread=dict(id="root"), model=p["model"]),
                        )
                    )
                elif m == "turn/start":
                    self.turns.append(p)
                    self.logs.extend(p["input"])
                    pending.append(
                        dict(
                            id=x["id"], result=dict(turn=dict(id=str(len(self.turns))))
                        )
                    )
                elif "result" in x:
                    self.results.append(x["result"])
                    self.logs.append(x["result"])

            def read():
                if pending:
                    return pending.pop(0)
                entry = self.answers.pop(0)
                body = dict(
                    text=dict(format=dict(schema=self.turns[-1].get("outputSchema"))),
                    input=list(self.logs),
                    tools=self.starts[-1]["dynamicTools"],
                )
                self.calls.append(body)
                if isinstance(entry, Exception):
                    raise entry
                if callable(entry):
                    entry = entry(body)
                tid = str(len(self.turns))
                if "method" in entry:
                    return entry
                item = entry["output"][0]
                if item["type"] == "function_call":
                    return dict(
                        method="item/tool/call",
                        id=99,
                        params=dict(
                            threadId="root",
                            turnId=tid,
                            tool=item["name"],
                            arguments=json.loads(item["arguments"]),
                        ),
                    )
                pending.append(
                    dict(
                        method="turn/completed",
                        params=dict(
                            threadId="root", turn=dict(id=tid, status="completed")
                        ),
                    )
                )
                return dict(
                    method="item/completed",
                    params=dict(
                        threadId="root",
                        turnId=tid,
                        item=dict(
                            type="agentMessage",
                            phase="final_answer",
                            text=item["content"][0]["text"],
                        ),
                    ),
                )

            yield send, read, "/tmp/empty"

        for obj, name, f in [
            (
                mind.w,
                "infer",
                Mock(side_effect=AssertionError("no Responses fallback")),
            ),
            (mind.w, "keyfile", Mock(read_text=Mock(return_value="dummy"))),
            (codex_bridge, "server", server),
            (mind, "choose", Mock(return_value="medium")),
            (fleet, "rpc", Mock(return_value=dict(exit_code=0, stdout="proof-A"))),
        ]:
            p = patch.object(obj, name, f)
            p.start()
            self.addCleanup(p.stop)

    def ask(self, *items):
        self.answers = list(items)
        return supervision.direct_request("test", "", [], mind.decide, 4)

    def test_effect_then_invalid_json(self):
        command = call(
            "request_host", target="pc", purpose="test", command="dummy-test"
        )
        self.assertEqual(
            self.ask(
                command, response('{"bad'), command, lambda p: decision(p, reply="ok")
            ),
            "ok",
        )
        self.assertEqual(fleet.rpc.call_count, 1)
        third = self.calls[2]
        self.assertIn("proof-A", str(third["input"]))
        self.assertIn("JSON 格式无效", str(third["input"]))
        self.assertEqual(len(self.starts), 1)
        self.assertEqual(len(self.turns), 2)
        self.assertNotIn("proof-A", str(self.turns[1]))
        self.assertTrue(self.starts[0]["ephemeral"])
        self.assertFalse(self.starts[0]["isolatedDynamicTools"])
        self.assertIn("未重复执行", str(self.results[-1]))
        self.assertEqual(mind.choose.call_count, 1)
        rows = recall.fetch(source="events", query="上报1")["rows"]
        self.assertIn("已恢复", str(rows))
        self.assertNotIn("proof-A", str(rows))
        self.assertNotIn("dummy-test", str(rows))

    def test_invalid_agent_rolls_back(self):
        edit = dict(
            action="create",
            kind="work",
            instructions="verify",
            name="校验组",
            tools=[],
            effort="light",
            model=mind.engines.BASE,
            escalate="",
            version=0,
        )

        def job(p, agent):
            return decision(
                p,
                action="create",
                agent=agent,
                brief="check",
                goal="routine",
                edits=[edit],
            )

        r = self.ask(lambda p: job(p, "不存在"), lambda p: job(p, "执行"))
        self.assertIn("号目标已交给执行", r)
        self.assertIn("需要指定有效工作代理", str(self.calls[1]["input"]))
        with tasks.db() as c:
            self.assertEqual(c.execute("select count(*) from jobs").fetchone()[0], 1)
            self.assertEqual(team.roster(c)["校验组"]["version"], 1)

    def test_child_and_stale_turn_cannot_operate_or_answer(self):
        def request(thread, tid):
            return dict(
                method="item/tool/call",
                id=45,
                params=dict(
                    threadId=thread,
                    turnId=tid,
                    tool="request_host",
                    arguments=dict(target="pc", purpose="test", command="dummy"),
                ),
            )

        r = self.ask(
            request("child", "1"),
            request("root", "old"),
            dict(
                method="item/completed",
                params=dict(
                    threadId="child",
                    turnId="1",
                    item=dict(type="agentMessage", text="wrong"),
                ),
            ),
            dict(
                method="turn/completed",
                params=dict(threadId="child", turn=dict(id="1", status="completed")),
            ),
            lambda p: decision(p, reply="主线程"),
        )
        self.assertEqual(r, "主线程")
        self.assertEqual([x["success"] for x in self.results], [False, False])
        fleet.rpc.assert_not_called()

    def test_no_writes_after_validation(self):
        self.assertEqual(
            self.ask(
                response("bad"),
                call("request_host", target="pc", purpose="test", command="dummy"),
                lambda p: decision(p, reply="核对完成"),
            ),
            "核对完成",
        )
        fleet.rpc.assert_not_called()
        self.assertFalse(self.results[0]["success"])

    def test_isolated_worker(self):
        self.answers = [
            call("request_host", target="cloud", purpose="test", command="dummy"),
            response("仅计算"),
        ]
        with tasks.db() as c:
            p = team.roster(c)["执行"]
        result = fleet.run(p, "test", 10**10)
        self.assertTrue(self.starts[0]["isolatedDynamicTools"])
        self.assertNotIn("request_host", str(self.starts[0]["dynamicTools"]))
        self.assertFalse(self.results[0]["success"])
        fleet.rpc.assert_not_called()
        self.assertEqual(result["answer"], "仅计算")

    def test_exception_returns_to_model(self):
        file = call(
            "host_file",
            op="read",
            path="/srv/vesta-work/aaa",
            text="",
            revision="",
            find="",
        )
        fleet.rpc.side_effect = [OSError("sensitive"), dict(text="verified")]
        self.assertEqual(
            self.ask(file, file, lambda p: decision(p, reply="读完")), "读完"
        )
        self.assertIn("OSError", str(self.calls[1]["input"]))
        self.assertNotIn("sensitive", str(self.calls[1]["input"]))
        self.assertIn("verified", str(self.calls[2]["input"]))

    def test_bad_argument(self):
        r = self.ask(
            call("request_host", target="cloud"), lambda p: decision(p, reply="未执行")
        )
        self.assertEqual(r, "未执行")
        fleet.rpc.assert_not_called()
        self.assertIn("缺少字段", str(self.calls[1]["input"]))

    def test_bound(self):
        r = self.ask(*[response("bad private draft")] * 3)
        self.assertEqual(len(self.calls), 3)
        self.assertIn("还没核实", r)
        self.assertNotIn("draft", r)
        with tasks.db() as c:
            self.assertEqual(
                c.execute("select state from inbox").fetchone()[0], "需检查"
            )

    def test_denial(self):
        fleet.rpc.return_value = {"error": "用户拒绝"}

        def cmd(s):
            return call("request_host", target="cloud", purpose="test", command=s)

        self.assertEqual(
            self.ask(cmd("a"), cmd("b"), lambda p: decision(p, reply="已停")), "已停"
        )
        fleet.rpc.assert_called_once()

    def test_interim(self):
        r = response("comment")
        r["output"][0]["phase"] = "commentary"
        r["output"].extend(response('{"ok":true}')["output"])
        self.assertEqual(recovery.final_text(r), '{"ok":true}')

    def test_review_without_rerun(self):
        self.ask(
            lambda p: decision(
                p, action="create", agent="执行", brief="check", goal="routine"
            )
        )
        with tasks.db() as c:
            c.execute("update jobs set state='执行中'")
            j = dict(c.execute("select * from jobs").fetchone())
        self.answers = [
            lambda p: decision(p, action="redo"),
            lambda p: decision(p, action="ask", verdict="核对"),
        ]
        with (
            patch.object(background, "claim", side_effect=[j, StopIteration]),
            patch.object(background, "run", side_effect=TimeoutError) as work,
            patch.object(mind.time, "sleep", return_value=None),
        ):
            with self.assertRaises(StopIteration):
                mind.loop()
            work.assert_called_once()
        self.assertIn("未确认", str(self.calls[-1]["input"]))
        with tasks.db() as c:
            self.assertEqual(
                tuple(c.execute("select state,step from jobs").fetchone()),
                ("已暂停", 1),
            )

    def test_worker_failed_tool_not_auto_accepted(self):
        out = recovery.worker_result(
            "test",
            lambda: dict(
                answer="ok", receipts=[dict(tool="compute", ok=False)], blocked=False
            ),
        )
        self.assertTrue(out["blocked"])

    def test_queued_repair(self):
        self.answers = [response("not json"), lambda p: decision(p, reply="已核对")]
        with tasks.db() as c:
            c.execute(
                "insert into inbox(payload,state,stamp) values(?, '待处理', 0)",
                (json.dumps(["test", "", []]),),
            )
        with patch.object(supervision.time, "sleep", side_effect=[None, StopIteration]):
            with self.assertRaises(StopIteration):
                supervision.drain(mind.decide)
        with tasks.db() as c:
            self.assertEqual(
                tuple(c.execute("select state,outcome from inbox").fetchone()),
                ("已处理", "已核对"),
            )

    def test_transient_failure_before_first_call(self):
        with patch.object(fleet, "compute", return_value=dict(output="3")) as calc:
            self.assertEqual(
                self.ask(
                    TimeoutError(),
                    call("compute", node="cloud", code="print(3)"),
                    lambda p: decision(p, reply="ok"),
                ),
                "ok",
            )
            calc.assert_called_once()
        self.assertIn("compute", {t["name"] for t in self.calls[1]["tools"]})

    def test_timeout_only_once(self):
        worker = Mock(side_effect=TimeoutError)
        out = recovery.worker_result("test", worker)
        worker.assert_called_once()
        self.assertTrue(out["blocked"] and recovery.unknown(out["receipts"]))
