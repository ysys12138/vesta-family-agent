import time, os, signal, subprocess, sys, json
from pathlib import Path
from tasks import db
import team, engines, recall
import vesta_mod_route as routing


def claim():
    now = time.time()
    if (
        int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
        < 230 * 1024
    ):
        return
    with db() as c:
        c.execute("delete from starts where stamp<?", (now - 86400,))
        if c.execute("select count(*) from starts").fetchone()[0] >= 24:
            c.execute(
                "update jobs set info='今日后台轮次预算已满，等待额度恢复。' where state='待安排'"
            )
            return
        j = c.execute(
            "select * from jobs where state in ('待安排','等待中') and due<=? order by priority desc,due,id limit 1",
            (now,),
        ).fetchone()
        if not j:
            return
        agents = team.roster(c)
        lead = agents.get(j["agent"])
        if not lead or lead["kind"] != "work":
            c.execute(
                "update jobs set state='已暂停',info='执行代理已删除，请重新分配。' where id=?",
                (j["id"],),
            )
            return
        c.execute("insert into starts values(?)", (now,))
        c.execute(
            "update jobs set state='执行中',priority=min(priority,100),info='正在分析目标和历史结果。' where id=?",
            (j["id"],),
        )
        return dict(
            j,
            profile=engines.effective(lead, j["task_model"], j["task_effort"]),
            assistant=agents.get(j["helper"]),
        )


def active(c, j):
    return c.execute(
        "select 1 from jobs where id=? and rev=? and state='执行中'",
        (j["id"], j["rev"]),
    ).fetchone()


def step(j):
    import fleet, skills_vesta as sv

    with db() as c:
        past = c.execute(
            "select answer from rounds where job=? order by n desc limit 3", (j["id"],)
        ).fetchall()
        agents = team.roster(c, True)
    deadline = time.monotonic() + 900

    def valid():
        with db() as c:
            return bool(active(c, j))

    crew = json.loads(j["crew"])
    reports = fleet.batch(crew, agents, deadline, valid) if crew else []
    payload = dict(
        验收条件=j["criteria"],
        本轮委派=j["brief"],
        上次评审=j["info"],
        目标=j["goal"],
        轮次=j["step"] + 1,
        近期结果=[r[0][:4500] for r in reversed(past)],
        独立分支=[dict(x, answer=x["answer"][:5000]) for x in reports],
    )
    shared = json.loads(j.get("shared_history", "{}"))
    helper = j["assistant"]
    delegate = None
    if helper:

        def ask(a):
            if len(reports) >= 6:
                return "分支额度已用完"
            answer = fleet.run(
                helper,
                recall.attach(a["question"][:4500], shared.get("helper", [])),
                deadline,
                valid,
            )
            reports.append(answer)
            return answer["answer"][:4500]

        delegate = (
            sv.spec(
                "delegate",
                f"请{helper['name']}协助，写清独立问题和必要事实。",
                question=sv.string,
            ),
            ask,
        )
    out = fleet.run(
        j["profile"],
        recall.attach(json.dumps(payload, ensure_ascii=False), shared.get("agent", [])),
        deadline,
        valid,
        delegate,
    )
    out["blocked"] |= any(x.get("blocked") for x in reports)
    out["receipts"].insert(
        0,
        dict(tool="lead", agent=out["agent"], model=out["model"], effort=out["effort"]),
    )
    out["receipts"] += [
        dict(
            tool="dispatch",
            agent=r["agent"],
            model=r.get("model"),
            effort=r.get("effort"),
            blocked=r["blocked"],
            tools=r["receipts"],
            answer=r["answer"][:3500],
        )
        for r in reports
    ]
    print(json.dumps(out), flush=True)


def run(j):
    p = subprocess.Popen(
        [sys.executable, "-B", __file__, "step"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    end = time.monotonic() + 915
    payload = json.dumps(j).encode()
    try:
        while True:
            try:
                out, _ = p.communicate(payload, timeout=1)
                return json.loads(out) if not p.returncode else None
            except subprocess.TimeoutExpired:
                payload = None
                with db() as c:
                    if not active(c, j) or time.monotonic() > end:
                        return None
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        j = json.load(sys.stdin)
        with routing.policy(j.get("account_only")):
            step(j)
