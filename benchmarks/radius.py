"""Run from the repository root with python -m benchmarks.radius (see README)."""
import gc
import importlib.util
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.orm import Session

BASE = "a762c0f5284f516ec4154a24dc5142cb136d2c2b"
ROOT = Path(__file__).resolve().parents[1]
SENIOR = SimpleNamespace(role="SENIOR", user_id=UUID(int=1))
OWNER = SimpleNamespace(role="REQUESTER", user_id=UUID(int=0))
POST = UUID(int=1)
REPEATS = 7


def routes():
    # Only the dependency providing current_user is substituted. Both versions
    # receive the same user and use real SQLAlchemy sessions and models.
    src = subprocess.check_output(["git", "show", BASE + ":app/api/search.py"], cwd=ROOT)
    with tempfile.TemporaryDirectory() as d, patch.dict(
        sys.modules, {"app.api.deps": SimpleNamespace(get_current_user=lambda: None)}
    ):
        # Load new and previous versions in one process, without AI model login.
        from app.api import search, recommand
        path = Path(d) / "before.py"
        path.write_bytes(src)
        spec = importlib.util.spec_from_file_location("before", path)
        before = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(before)
    return before, search, recommand


def tables(conn, models):
    # An isolated schema in a transaction. No extension or tables are created
    # in public. Only the unrelated vector field uses an empty text fixture.
    name = "radius_" + uuid4().hex
    conn.exec_driver_sql("CREATE SCHEMA " + name)
    conn.exec_driver_sql("SET LOCAL search_path TO " + name + ", public")
    md = sa.MetaData()
    for model in [models.User, models.SeniorProfile, models.SeniorLocation, models.JobPost]:
        table = model.__table__.to_metadata(md)
        if "embedding" in table.c:
            table.c.embedding.type = sa.Text()
    md.create_all(conn)
    conn.exec_driver_sql((ROOT / "benchmarks/search.sql").read_text(encoding="utf-8"))


def seed(conn, n, people):
    sql = conn.exec_driver_sql
    sql("TRUNCATE job_posts, senior_profiles, senior_locations, users")
    sql(f"""
      INSERT INTO users(user_id, phone_number, role)
      SELECT lpad(to_hex(i),32,'0')::uuid, i::text,
             CASE WHEN i=0 THEN 'REQUESTER' ELSE 'SENIOR' END
      FROM generate_series(0,{people}) i;
      INSERT INTO senior_profiles(user_id,name,gender,birth_year,trust_score,main_tags,sub_tags)
      SELECT user_id,'test','X',1955,50,'{{}}','{{}}' FROM users WHERE role='SENIOR';
      SELECT setseed(0.2718);
      WITH points AS MATERIALIZED (
        SELECT i, CASE WHEN i=1 THEN 127.0 ELSE 126+random()*2 END AS lon,
                  CASE WHEN i=1 THEN 37.5 ELSE 36.5+random()*2 END AS lat
        FROM generate_series(1,{n}) i)
      INSERT INTO job_posts(post_id, requester_id, title, latitude, longitude, location_coord,
                            location_name, job_date, status, main_tags, sub_tags)
      SELECT lpad(to_hex(i),32,'0')::uuid, repeat('0',32)::uuid, 'test', lat, lon,
             ST_SetSRID(ST_MakePoint(lon,lat),4326)::geography,'test',DATE '2026-01-01',
             CASE WHEN mod(i,5)=0 THEN 'DONE' ELSE 'OPEN' END,'{{}}','{{}}' FROM points;
      SELECT setseed(0.314);
      WITH points AS MATERIALIZED (
        SELECT i,k, CASE WHEN i=1 THEN 127.0+k*0.01 ELSE 126+random()*2 END AS lon,
                    CASE WHEN i=1 THEN 37.5 ELSE 36.5+random()*2 END AS lat
        FROM generate_series(1,{people}) i CROSS JOIN generate_series(0,1) k)
      INSERT INTO senior_locations(location_id,user_id,latitude,longitude,coords,location_name)
      SELECT md5(i::text||':'||k::text)::uuid, lpad(to_hex(i),32,'0')::uuid,lat,lon,
             ST_SetSRID(ST_MakePoint(lon,lat),4326)::geography,'test' FROM points;
    """)
    for table in ("job_posts", "users", "senior_profiles", "senior_locations"):
        sql("ANALYZE " + table)


def run(conn, module, direction, meters=15000, user=None, post=POST):
    with Session(conn) as session:
        if direction == "jobs":
            rows = module.get_searched_jobs_for_senior(meters, session, user or SENIOR)
            return [r.post_id for r in rows]
        rows = module.get_searched_seniors(post, meters, session, user or OWNER)
        return [r.user_id for r in rows]


def checks(conn, old, new, recommendations):
    seed(conn, 5, 3)
    for direction, user in [('jobs', OWNER), ('seniors', SENIOR)]:
        for code in [403,404]:
            try:
                missing = SimpleNamespace(role="SENIOR", user_id=UUID(int=999))
                run(conn, new, direction, user=user if code==403 else
                    (missing if direction=='jobs' else OWNER), post=UUID(int=999))
            except HTTPException as e:
                assert e.status_code == code
            else:
                raise AssertionError(code)
    sql = conn.exec_driver_sql
    sql("DELETE FROM senior_locations WHERE user_id <> '00000000-0000-0000-0000-000000000001'")
    assert run(conn, new, 'jobs', user=SimpleNamespace(role='SENIOR',user_id=UUID(int=2))) == []
    assert run(conn, new, 'seniors') == [SENIOR.user_id]
    assert run(conn, new, 'jobs', 0) == [POST]
    with Session(conn) as db:
        assert recommendations.get_recommended_jobs_for_senior(0, db, SENIOR) == []
        sql("UPDATE senior_profiles SET sub_tags=ARRAY['test']")
        assert [j.post_id for j in recommendations.get_recommended_jobs_for_senior(0, db, SENIOR)] == [POST]
        assert [s.user_id for s in recommendations.get_recommended_seniors(POST,0,db,OWNER)] == [SENIOR.user_id]
    # One metre inside/outside and a point exactly on the mathematical boundary.
    sql("UPDATE senior_locations SET latitude=0,longitude=0,coords='SRID=4326;POINT(0 0)'::geography")
    for i, meters in enumerate([0,14999,15000,15001,500],1):
        lon = math.degrees(meters/6371000)
        sql("UPDATE job_posts SET latitude=0,longitude=%s,location_coord="
            "ST_SetSRID(ST_MakePoint(%s,0),4326)::geography WHERE post_id=%s",
            (lon,lon,str(UUID(int=i))))
    for version in (old, new):
        got = run(conn,version,'jobs')
        assert sorted(i.int for i in got)==[1,2,3], got
        for i in range(1,5):
            assert run(conn,version,'seniors',post=UUID(int=i)) == ([SENIOR.user_id] if i<=3 else [])
    print("PASS: roles, missing profile/post, no locations, OPEN, duplicate, zero and 15km boundary",flush=True)


def measure(conn, versions, direction, radius):
    statements = []
    def capture(_conn, _cursor, sql, params, *_):
        statements.append((sql,params))
    expected = None
    output = {}
    for name, version in versions.items():
        statements.clear()
        sa.event.listen(conn,"before_cursor_execute",capture)
        try:
            ids = run(conn,version,direction,radius)
        finally:
            sa.event.remove(conn,"before_cursor_execute",capture)
        if expected is None:
            expected = set(ids)
        assert len(ids) == len(expected) and set(ids)==expected
        record = output[name] = dict(sql=len(statements), rows=len(ids), ms=[])
        if name=="after":
            assert len(statements)==2
            query, params = statements[-1]
            plan = conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS) "+query,params)
            record["plan"] = [r[0] for r in plan]
    for i in range(REPEATS):
        for name in (list(versions) if i%2==0 else list(reversed(versions))):
            gc.collect()
            start = perf_counter()
            ids = run(conn,versions[name],direction,radius)
            output[name]['ms'].append(round((perf_counter()-start)*1000,3))
            assert len(ids)==len(expected) and set(ids)==expected
    for record in output.values():
        record['median_ms']=statistics.median(record['ms'])
    return output


def main():
    url = os.environ["SEARCH_TEST_URL"]
    if sa.engine.make_url(url).host not in ("localhost","127.0.0.1","::1"):
        raise ValueError("Use a dedicated local PostgreSQL database with PostGIS")
    os.environ["DATABASE_URL"] = url
    os.environ["SECRET_KEY"] = "benchmark-only"
    from app import models
    old,new,recommendations=routes()
    with sa.create_engine(url).connect() as conn:
        data = dict(baseline=BASE, postgres=conn.exec_driver_sql("SHOW server_version").scalar(),
                    postgis=conn.exec_driver_sql("SELECT postgis_lib_version()").scalar(),cases=[])
        tables(conn, models)
        checks(conn,old,new,recommendations)
        if '--check' in sys.argv:
            return
        for n,p in [(1000,100),(10000,1000),(100000,3000)]:
            seed(conn,n,p)
            for direction in ('jobs','seniors'):
                result=measure(conn,dict(before=old,after=new),direction,15000)
                data['cases'].append(dict(jobs=n,people=p,direction=direction,radius_m=15000,**result))
                print(n,p,direction,[(k,v['sql'],v['rows'],v['median_ms']) for k,v in result.items()],flush=True)
        conn.rollback()
    Path("radius-results.json").write_text(json.dumps(data,indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
