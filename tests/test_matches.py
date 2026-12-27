from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest

from app import models


def job_status(db, post_id):
    db.expire_all()
    return db.get(models.JobPost, UUID(post_id)).status


def match_status(db, match_id):
    db.expire_all()
    return db.get(models.Matching, UUID(match_id)).status


def together(*calls):
    """여러 요청을 같은 순간에 보낸다."""
    barrier = Barrier(len(calls))

    def run(call):
        barrier.wait()
        return call()

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


# --- 누가 바꿀 수 있는가 ---


def test_지원은_공고_주인만_수락할_수_있다(api, db):
    owner, stranger, senior, other = api.requester(), api.requester(), api.senior(), api.senior()
    post_id = api.job_id(owner)
    match_id = api.apply(senior, post_id).json()["match_id"]

    for user in (stranger, other, senior):
        assert api.decide(user, match_id).status_code == 403
    assert match_status(db, match_id) == "WAITING"

    assert api.decide(owner, match_id).status_code == 200
    assert match_status(db, match_id) == "ACCEPTED"
    assert job_status(db, post_id) == "MATCHED"


def test_제안은_받은_시니어만_수락할_수_있다(api, db):
    owner, senior, other = api.requester(), api.senior(), api.senior()
    match_id = api.propose(owner, api.job_id(owner), senior["id"]).json()["match_id"]

    for user in (owner, other):
        assert api.decide(user, match_id).status_code == 403
    assert api.decide(senior, match_id).status_code == 200
    assert match_status(db, match_id) == "ACCEPTED"


def test_관계없는_사용자는_완료하거나_취소할_수_없다(api, db):
    owner, senior = api.requester(), api.senior()
    _, match_id = api.accepted(owner, senior)

    for user in (api.requester(), api.senior()):
        assert api.call("POST", f"/api/matches/{match_id}/complete", user).status_code == 403
        assert api.call("DELETE", f"/api/matches/{match_id}/cancel", user).status_code == 403
    assert match_status(db, match_id) == "ACCEPTED"
    assert db.get(models.SeniorProfile, UUID(senior["id"])).trust_score == 50


@pytest.mark.parametrize("who", ["owner", "senior"])
def test_당사자는_한_번만_완료할_수_있다(api, db, who):
    users = {"owner": api.requester(), "senior": api.senior()}
    post_id, match_id = api.accepted(users["owner"], users["senior"])

    path = f"/api/matches/{match_id}/complete"
    assert api.call("POST", path, users[who]).status_code == 200
    assert api.call("POST", path, users[who]).status_code == 409
    assert job_status(db, post_id) == "DONE"
    assert db.get(models.SeniorProfile, UUID(users["senior"]["id"])).trust_score == 53


# --- 어떤 상태에서 바꿀 수 있는가 ---


def test_마감된_공고에는_지원하거나_제안할_수_없다(api):
    owner = api.requester()
    post_id, _ = api.accepted(owner, api.senior())

    assert api.apply(api.senior(), post_id).status_code == 409
    assert api.propose(owner, post_id, api.senior()["id"]).status_code == 409


def test_한_공고에_한_명만_수락된다(api, db):
    owner = api.requester()
    post_id = api.job_id(owner)
    first, second = (api.apply(api.senior(), post_id).json()["match_id"] for _ in range(2))

    assert api.decide(owner, first).status_code == 200
    assert api.decide(owner, second).status_code == 409
    assert match_status(db, second) == "WAITING"


def test_이미_처리한_요청은_다시_바꿀_수_없다(api, db):
    owner = api.requester()
    post_id, match_id = api.accepted(owner, api.senior())

    assert api.decide(owner, match_id, "REJECTED").status_code == 409
    assert match_status(db, match_id) == "ACCEPTED"
    assert job_status(db, post_id) == "MATCHED"


@pytest.mark.parametrize("status", ["WAITING", "DONE", "CANCELED"])
def test_수락과_거절만_요청할_수_있다(api, status):
    owner = api.requester()
    match_id = api.apply(api.senior(), api.job_id(owner)).json()["match_id"]
    assert api.decide(owner, match_id, status).status_code == 400


def test_취소하면_다른_지원자를_수락할_수_있다(api, db):
    owner = api.requester()
    post_id = api.job_id(owner)
    first, second = (api.apply(api.senior(), post_id).json()["match_id"] for _ in range(2))
    api.decide(owner, first)

    assert api.call("DELETE", f"/api/matches/{first}/cancel", owner).status_code == 200
    assert job_status(db, post_id) == "OPEN"
    assert api.decide(owner, second).status_code == 200


def test_같은_시니어에게_두_번_제안할_수_없다(api):
    owner, senior = api.requester(), api.senior()
    post_id = api.job_id(owner)

    assert api.propose(owner, post_id, senior["id"]).status_code == 200
    assert api.propose(owner, post_id, senior["id"]).status_code == 400
    assert api.apply(senior, post_id).status_code == 400


def test_시니어가_아닌_사용자에게_제안할_수_없다(api):
    owner = api.requester()
    post_id = api.job_id(owner)
    for target in (api.requester()["id"], str(uuid4())):
        assert api.propose(owner, post_id, target).status_code == 404


# --- 동시에 요청하면 ---


def test_동시에_지원해도_한_건만_저장된다(api, db):
    senior, post_id = api.senior(), api.job_id(api.requester())

    results = together(*[lambda: api.apply(senior, post_id).status_code] * 8)

    assert sorted(results) == [200] + [400] * 7
    assert db.query(models.Matching).count() == 1


def test_동시에_수락해도_한_명만_수락된다(api, db):
    owner = api.requester()
    post_id = api.job_id(owner)
    ids = [api.apply(api.senior(), post_id).json()["match_id"] for _ in range(6)]

    results = together(*[lambda i=i: api.decide(owner, i).status_code for i in ids])

    assert sorted(results) == [200] + [409] * 5
    assert db.query(models.Matching).filter_by(status="ACCEPTED").count() == 1


def test_동시에_완료해도_점수는_한_번만_오른다(api, db):
    owner, senior = api.requester(), api.senior()
    _, match_id = api.accepted(owner, senior)
    path = f"/api/matches/{match_id}/complete"

    results = together(*[lambda: api.call("POST", path, owner).status_code] * 6)

    assert sorted(results) == [200] + [409] * 5
    assert db.get(models.SeniorProfile, UUID(senior["id"])).trust_score == 53
