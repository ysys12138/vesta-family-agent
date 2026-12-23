import time, uuid
from contextlib import contextmanager

@contextmanager
def pulse(name, effort):
    key=uuid.uuid4().hex
    try:
        from tasks import db
        with db() as c:
            c.execute('create table if not exists orbit_live(k text primary key,name text,effort text,stamp real)')
            c.execute('delete from orbit_live where stamp<?',(time.time()-900,))
            c.execute('insert into orbit_live values(?,?,?,?)',(key,name,effort,time.time()))
    except Exception:
        yield
        return
    try:
        yield
    finally:
        try:
            with db() as c:
                c.execute('delete from orbit_live where k=?',(key,))
        except Exception:
            pass
