from threading import Thread
from uuid import UUID

from sqlalchemy import event

from app import models
from app.core.database import engine


def test_탈퇴_중에_온_제안을_수락해도_공고가_매칭_상태로_남지_않는다(api, db):
    """탈퇴가 공고를 잠근 직후 새 제안이 오고, 지우기 직전에 시니어가 수락하는 순서를 만든다."""
    owner, senior = api.requester(), api.senior()
    post_id = api.job_id(owner)
    steps, accepts = {}, []

    def accept():
        accepts.append(api.decide(senior, steps["match_id"]).status_code)

    def interleave(conn, cursor, statement, *_):
        if "match_id" not in steps and "FROM job_posts" in statement and "FOR UPDATE" in statement:
            steps["match_id"] = None  # 아래 제안 요청의 잠금에 다시 반응하지 않게 한다.
            steps["match_id"] = api.propose(owner, post_id, senior["id"]).json()["match_id"]
        elif steps.get("match_id") and "thread" not in steps and "status = " in statement:
            # 진행 중인 일이 없다고 확인한 직후다. 수락이 잠금을 기다릴 수 있어 1초만 기다린다.
            steps["thread"] = Thread(target=accept)
            steps["thread"].start()
            steps["thread"].join(1)

    event.listen(engine, "after_cursor_execute", interleave)
    try:
        withdrawn = api.withdraw(senior).status_code
        steps["thread"].join(10)
    finally:
        event.remove(engine, "after_cursor_execute", interleave)

    assert (withdrawn, accepts) == (200, [404])
    assert db.query(models.Matching).count() == 0
    assert db.get(models.JobPost, UUID(post_id)).status == "OPEN"
