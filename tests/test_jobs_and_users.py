from uuid import UUID

import pytest
from conftest import location, senior_body

from app import models


# --- 태그 없이 등록 ---


def test_태그를_고르지_않으면_소개글에서_뽑는다(api):
    body = senior_body(sub_tags=[], phone_number="010-9999-0001")
    res = api.call("POST", "/api/auth/signup/senior", **body)
    assert res.status_code == 200, res.text
    assert len(res.json()["sub_tags"]) == 2


def test_태그와_소개글이_모두_없으면_이유를_알려준다(api):
    body = senior_body(sub_tags=[], bio_summary=None, phone_number="010-9999-0001")
    assert api.call("POST", "/api/auth/signup/senior", **body).status_code == 400


def test_태그_없는_공고는_내용에서_뽑는다(api):
    res = api.job(api.requester(), sub_tags=[])
    assert res.status_code == 200, res.text
    assert len(res.json()["sub_tags"]) == 2


# --- 입력값 ---


@pytest.mark.parametrize(
    "wrong",
    [
        {"latitude": 999},
        {"latitude": -91},
        {"longitude": 181},
        {"reward": -5},
        {"job_date": "2020-01-01"},
    ],
)
def test_잘못된_공고는_저장하지_않는다(api, db, wrong):
    assert api.job(api.requester(), **wrong).status_code == 422
    assert db.query(models.JobPost).count() == 0


def test_잘못된_거점은_저장하지_않는다(api):
    senior = api.senior()
    wrong = [location(latitude=999)]
    assert api.call("PUT", "/api/locations/my", senior, locations=wrong).status_code == 422
    assert api.call("PATCH", "/api/auth/me", senior, locations=wrong).status_code == 422


@pytest.mark.parametrize("size", [0, 4])
def test_거점은_한_개에서_세_개까지_둘_수_있다(api, size):
    senior = api.senior()
    res = api.call("PATCH", "/api/auth/me", senior, locations=[location()] * size)
    assert res.status_code == 422
    assert len(api.call("GET", "/api/locations/my", senior).json()["locations"]) == 2


# --- 거점 삭제 ---


def test_대표_거점을_지우면_남은_거점이_대표가_된다(api):
    senior = api.senior()
    before = api.call("GET", "/api/locations/my", senior).json()["locations"]
    primary = next(x for x in before if x["is_primary"])

    res = api.call("DELETE", f"/api/locations/my/{primary['location_id']}", senior)

    assert res.status_code == 200, res.text
    after = api.call("GET", "/api/locations/my", senior).json()["locations"]
    assert [x["is_primary"] for x in after] == [True]
    last = after[0]["location_id"]
    assert api.call("DELETE", f"/api/locations/my/{last}", senior).status_code == 400


def test_남의_거점은_지울_수_없다(api):
    owner, other = api.senior(), api.senior()
    target = api.call("GET", "/api/locations/my", owner).json()["locations"][0]["location_id"]
    assert api.call("DELETE", f"/api/locations/my/{target}", other).status_code == 404


# --- 공고 상태와 삭제 ---


def test_공고_주인도_매칭_상태를_직접_바꿀_수_없다(api, db):
    owner = api.requester()
    post_id, _ = api.accepted(owner, api.senior())
    path = f"/api/jobs/{post_id}"

    assert api.call("PATCH", path, owner, status="OPEN").status_code == 409
    assert api.call("PATCH", path, owner, title="제목 수정").status_code == 200
    assert db.get(models.JobPost, UUID(post_id)).status == "MATCHED"

    open_job = f"/api/jobs/{api.job_id(owner)}"
    assert api.call("PATCH", open_job, owner, status="DONE").status_code == 400
    assert api.call("PATCH", open_job, owner, status="EXPIRED").status_code == 200
    assert api.call("PATCH", open_job, owner, status="OPEN").status_code == 200


def test_지원자가_있는_공고를_지우면_지원과_알림도_지운다(api, db):
    owner = api.requester()
    post_id = api.job_id(owner)
    api.apply(api.senior(), post_id)

    assert api.call("DELETE", f"/api/jobs/{post_id}", owner).status_code == 200
    for table in (models.JobPost, models.Matching, models.Notification):
        assert db.query(table).count() == 0


def test_진행_중인_공고는_지울_수_없다(api):
    owner = api.requester()
    post_id, match_id = api.accepted(owner, api.senior())

    assert api.call("DELETE", f"/api/jobs/{post_id}", owner).status_code == 409
    api.call("DELETE", f"/api/matches/{match_id}/cancel", owner)
    assert api.call("DELETE", f"/api/jobs/{post_id}", owner).status_code == 200


# --- 탈퇴 ---


def test_시니어가_탈퇴하면_지원과_신고도_지운다(api, db):
    owner, senior = api.requester(), api.senior()
    post_id = api.job_id(owner)
    api.apply(senior, post_id)
    report = api.call(
        "POST", "/api/reports", senior, reported_user_id=owner["id"], reason=["RUDENESS"]
    )
    assert report.status_code == 200, report.text

    assert api.withdraw(senior).status_code == 200
    for table in (models.Matching, models.Notification, models.UserReport):
        assert db.query(table).count() == 0
    assert db.get(models.JobPost, UUID(post_id)) is not None


def test_구인자가_탈퇴하면_올린_공고도_지운다(api, db):
    owner, senior = api.requester(), api.senior()
    api.apply(senior, api.job_id(owner))

    assert api.withdraw(owner).status_code == 200
    assert db.query(models.JobPost).count() == 0
    assert db.query(models.User).count() == 1


@pytest.mark.parametrize("who", ["owner", "senior"])
def test_진행_중인_일이_있으면_탈퇴할_수_없다(api, who):
    users = {"owner": api.requester(), "senior": api.senior()}
    api.accepted(users["owner"], users["senior"])
    assert api.withdraw(users[who]).status_code == 409


# --- 프로필 수정 ---


def test_역할에_맞는_프로필만_수정한다(api):
    senior, owner = api.senior(), api.requester()
    res = api.call("PATCH", "/api/auth/me", senior, name="새 이름", locations=[location()])
    assert (res.status_code, res.json()["name"]) == (200, "새 이름")
    assert len(api.call("GET", "/api/locations/my", senior).json()["locations"]) == 1

    res = api.call("PATCH", "/api/auth/me", owner, nickname="새 별명")
    assert (res.status_code, res.json()["nickname"]) == (200, "새 별명")
