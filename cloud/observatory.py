"""Read-only views over project records. No tool arguments, raw audio, or model reasoning."""

import json, re, time
from tasks import db
import team, engines, recall

PRIVATE = re.compile(
    r"口令|密码|验证码|确认执行|取消执行|访问码|观测码|登录码|凭据|私钥|密钥|授权码|token|password|secret|bearer|api[-_ ]?key|sk-[a-zA-Z0-9_-]{10,}|[A-Za-z0-9_-]{35,}|[?&](?:code|key|auth)=|(?:\d[ -]?){12,}",
    re.I,
)


def observer_text(value, size=500):
    s = str(value or "").strip()
    return (
        "〔敏感内容已隐藏〕"
        if PRIVATE.search(s)
        else s[:size] + ("…" if len(s) > size else "")
    )


def setup():
    with db() as c:
        c.executescript("""
        create table if not exists exchanges(id integer primary key autoincrement,stamp real,question text,reply text,ticket integer);
        create table if not exists fieldnotes(id integer primary key autoincrement,stamp real,agent text,model text,effort text,topic text,result text,blocked integer);
        """)
        if "source" not in [r[1] for r in c.execute("pragma table_info(exchanges)")]:
            c.execute("alter table exchanges add column source text default 'phone'")
        c.execute("create index if not exists exchange_ticket on exchanges(ticket)")


def save_exchange(question, reply, source='phone'):
    if not question or not reply:
        return
    m = re.search(r"^(?:主智能体正在处理|已转交主智能体)，编号(\d{1,12})", reply)
    with db() as c:
        c.execute(
            "insert into exchanges(stamp,question,reply,ticket,source) values(?,?,?,?,?)",
            (
                time.time(),
                recall.scrub(question),
                recall.scrub(reply),
                int(m[1]) if m else None,
                source if source in ("web","audio") else "phone",
            ),
        )


def notes(members, out):
    with db() as c:
        for x, y in zip(members, out):
            c.execute(
                "insert into fieldnotes(stamp,agent,model,effort,topic,result,blocked) values(?,?,?,?,?,?,?)",
                (
                    time.time(),
                    recall.scrub(y["agent"]),
                    y.get("model"),
                    y.get("effort"),
                    recall.scrub(x["mission"]),
                    recall.scrub(y["answer"]),
                    int(y["blocked"]),
                ),
            )


def view(admin=False):
    admin = admin is True

    def clean(value, size=500):
        # The authenticated owner reads the stored value, including long replies.
        if admin:
            return str(value or "")
        return observer_text(value, size)

    boss = team.setting("model", engines.BASE)
    effort = team.setting("effort", "auto")
    with db() as c:
        people = [
            dict(
                name="主智能体",
                model=boss,
                effort=effort,
                kind="mind",
                role="规划目标、组织团队并验收成果。",
                version=0,
            )
        ]
        people.extend(
            dict(
                name=clean(p["name"], 30),
                model=p["model"],
                effort=p["effort"],
                kind=p["kind"],
                role=clean(p["instructions"], 230),
                version=p["version"],
            )
            for p in team.roster(c).values()
        )
        if c.execute("select 1 from sqlite_master where name='orbit_live'").fetchone():
            live={clean(r['name'],30):r['effort'] for r in c.execute('select * from orbit_live where stamp>? order by stamp',(time.time()-900,))}
            for p in people:
                if p['name'] in live:
                    p['live']=live.pop(p['name']) or 'auto'
            for name,level in live.items():
                people.append(dict(name=name,kind='temp',live=level or 'auto',effort=level,model='',role='临时成员',version=0))
        history = [
            dict(
                stamp=int(r["stamp"]),
                source=r["source"],ticket=r["ticket"] if admin else None,
                question=clean(r["question"]),
                reply=clean(r["outcome"] or r["reply"], 1700),
            )
            for r in c.execute(
                "select e.*,i.outcome from exchanges e left join inbox i on e.ticket=i.id where (? or (coalesce(e.source,'phone')='phone' and e.stamp>=?)) order by e.id desc limit 60", (int(admin),time.time()-604800)
            )
        ]
        notes = [
            dict(
                name=clean(r["agent"],30),
                model=r["model"],
                effort=r["effort"],
                topic=clean(r["topic"],240),
                result=clean(r["result"],800),
                stamp=int(r["stamp"]),
                state="需核对" if r["blocked"] else "已返回",
            )
            for r in c.execute("select * from fieldnotes where ? or stamp>=? order by id desc limit 120", (int(admin),time.time()-604800))
        ]
        activity = [
            dict(
                id=r["id"],
                stamp=int(r["stamp"]),
                scope=observer_text(r["scope"], 60),
                tool=observer_text(r["tool"], 80),
                state=observer_text(r["state"], 30),
                detail=observer_text(r["detail"], 600),
            )
            for r in c.execute(
                "select * from execution_events order by id desc limit 160"
            )
        ]
        projects = []
        for j in c.execute(
            "select * from jobs order by state in ('已取消','已完成'),id desc limit 80"
        ):
            project = dict(
                id=j["id"],
                title=clean(j["goal"], 420),
                lead=clean(j["agent"], 30),
                step=j["step"],
                status=j["state"],
                brief=clean(j["brief"], 340),
                info=clean(j["info"], 400),
                report=clean(j["report"], 900),
                due=int(j["due"] or 0),
                rounds=[],
            )
            projects.append(project)
            for r in c.execute(
                "select * from rounds where job=? order by n desc limit 4", (j["id"],)
            ):
                project["rounds"].append(
                    dict(
                        n=r["n"],
                        stamp=int(r["stamp"]),
                        review=clean(r["review"], 350),
                        result=clean(r["answer"], 850),
                    )
                )
                try:
                    evidence = json.loads(r["evidence"] or "[]")
                except ValueError:
                    evidence = []
                for item in evidence:
                    if item.get("tool") not in ("lead", "dispatch"):
                        continue
                    notes.append(
                        dict(
                            name=clean(item.get("agent"), 30),
                            model=item.get("model"),
                            effort=item.get("effort"),
                            topic=project["title"],
                            result=clean(item.get("answer") or r["answer"], 850),
                            stamp=int(r["stamp"]),
                            state="需核对"
                            if item.get("blocked")
                            else project["status"],
                            job=j["id"],
                        )
                    )
        notes.sort(key=lambda x: -x["stamp"])
        return dict(people=people, work=notes[:150], projects=projects, activity=activity, history=history)
