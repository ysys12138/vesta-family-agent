"""Private state of the Vesta supervisor. No permissions or user identity from model output."""

import sqlite3, time, datetime
from pathlib import Path
from contextlib import contextmanager

DB = Path("/var/lib/vesta-mind/goals.db")


@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=4)
    c.row_factory = sqlite3.Row
    try:
        with c:
            c.execute("begin immediate")
            yield c
    finally:
        c.close()


def setup():
    with db() as c:
        c.executescript("""
        create table if not exists jobs(id integer primary key autoincrement,goal text,criteria text,state text,due real,priority integer,brief text,step integer default 0,rev integer default 0,info text default '',report text default '');
        create table if not exists rounds(job integer,n integer,stamp real,brief text,answer text,review text default '',primary key(job,n));
        create table if not exists execution_events(id integer primary key autoincrement,stamp real not null,scope text not null,tool text not null,state text not null,detail text not null);
        create index if not exists event_scope on execution_events(scope,id);
        create table if not exists starts(stamp real);
        update jobs set state='需检查',info='执行进程曾中断，请核实后恢复' where state='执行中';
        """)

        if "announced" not in [r[1] for r in c.execute("pragma table_info(jobs)")]:
            c.execute("alter table jobs add column announced integer default 0")
        if "evidence" not in [r[1] for r in c.execute("pragma table_info(rounds)")]:
            c.execute("alter table rounds add column evidence text default ''")


def when(t):
    return datetime.datetime.fromtimestamp(
        t, datetime.timezone(datetime.timedelta(hours=8))
    ).strftime("%Y-%m-%d %H:%M")


def snapshot(c,active_only=False):
    clause="where state not in ('已完成','已取消','已暂停')" if active_only else ""
    return [
        dict(
            id=r["id"],
            goal=r["goal"][:350],
            status=r["state"],
            next=when(r["due"]),
            progress=r["info"][:300],
            priority=r["priority"],
            step=r["step"],
            criteria=r["criteria"][:300],
            agent=r["agent"],
            helper=r["helper"],
            crew=r["crew"],
            model=r["task_model"],
            effort=r["task_effort"],
        )
        for r in c.execute(
            f"select * from jobs {clause} order by state in ('已取消','已完成'),priority desc,id desc limit 16"
        )
    ]


def visible(s):
    import re

    x = re.sub(r"[\s，,。号第]", "", s)
    with db() as c:
        if x in ("任务列表", "我的任务", "查看任务列表"):
            return (
                "\n".join(
                    f"{j['id']}号 {j['status']} {j['goal'][:45]}" for j in snapshot(c)
                )
                or "没有已保存的目标。"
            )
        if x in ("研究报告", "待看报告", "查看报告"):
            return (
                "\n".join(
                    f"{r[0]}号 {r[1]}"
                    for r in c.execute(
                        "select id,report from jobs where report!='' order by id desc limit 4"
                    )
                )[:1600]
                or "暂无需要交付的报告。"
            )
        m = re.fullmatch(
            r"(任务分工|任务进度|任务结果|暂停任务|取消任务|继续任务|删除任务)(\d{1,9})(?:轮(\d{1,5}))?(?:页(\d{1,5}))?",
            x,
        )
        if not m:
            return
        op, num, rd, page = m.groups()
        j = c.execute("select * from jobs where id=?", (num,)).fetchone()
        if not j:
            return "未找到该目标。"
        summary = f"{num}号{j['state']}，已执行{j['step']}轮。" + j["info"]
        if op == "任务进度":
            return summary + (
                " 下次" + when(j["due"]) if j["state"] == "等待中" else ""
            )
        if op == "任务分工":
            import json

            row = c.execute(
                "select evidence from rounds where job=? and n=?",
                (num, rd or j["step"]),
            ).fetchone()
            evidence = json.loads(row[0]) if row and row[0] else []
            lines = []
            for t in evidence:
                if t["tool"] not in ("dispatch", "lead") or not t.get("model"):
                    continue
                role = "执行" if t["tool"] == "lead" else "分支"
                state = "（需核对）" if t.get("blocked") else ""
                lines.append(
                    f"{role} · {t['agent']} · {t['model']} / {t['effort']}{state}"
                )
            return "\n".join(lines) or "该轮暂无可查看的分工回执。"
        if op == "任务结果":
            r = c.execute(
                "select answer,review from rounds where job=? and n=?",
                (num, rd or j["step"]),
            ).fetchone()
            if not r:
                return summary
            answer = "验收意见：" + (r[1] or "尚未验收") + "\n子代理产出：" + r[0]
            n = max(1, int(page or 1))
            return (
                answer[(n - 1) * 1000 : n * 1000]
                + (
                    f"。下一页说任务结果{num}轮{rd or j['step']}页{n + 1}"
                    if n * 1000 < len(answer)
                    else ""
                )
                or "没有这一页。"
            )
        if op == "删除任务":
            if j["state"] not in ("已取消", "已完成"):
                return "请先取消任务。"
            c.execute("delete from rounds where job=?", (num,))
            c.execute("delete from jobs where id=?", (num,))
            return "已删除目标和阶段记录。"
        if j["state"] in ("已完成", "已取消"):
            return summary
        if op == "继续任务" and j["state"] not in ("已暂停", "需检查", "等待中"):
            return summary
        state = {"暂停任务": "已暂停", "取消任务": "已取消", "继续任务": "待安排"}[op]
        c.execute(
            "update jobs set state=?,rev=rev+1,due=?,info='',report='' where id=?",
            (state, time.time(), num),
        )
        return f"{num}号{state}。"
