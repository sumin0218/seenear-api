"""지원, 제안, 수락, 완료, 취소의 규칙.

공고 상태와 매칭 상태는 이 파일에서만 함께 바꾼다. 같은 공고의 요청은 공고 행을 잠그고
차례로 처리하며, 잠금을 기다리는 동안 값이 바뀔 수 있어 잠근 뒤의 최신 값을 다시 읽는다.
잠그는 순서는 항상 공고, 사용자 순이다.
"""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models


def lock_job(db: Session, post_id: UUID) -> models.JobPost:
    job = (
        db.query(models.JobPost)
        .filter(models.JobPost.post_id == post_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not job:
        raise HTTPException(status_code=404, detail="존재하지 않는 공고입니다.")
    return job


# 매칭의 공고를 잠그고, 시니어나 공고 주인이 아니면 막는다.
def lock_match(db: Session, match_id: UUID, user: models.User):
    found = db.query(models.Matching).filter(models.Matching.match_id == match_id)
    match = found.first()
    if not match:
        raise HTTPException(status_code=404, detail="매칭 정보를 찾을 수 없습니다.")

    job = lock_job(db, match.post_id)
    if user.user_id not in (match.senior_id, job.requester_id):
        raise HTTPException(status_code=403, detail="이 매칭을 변경할 권한이 없습니다.")

    # 잠금을 기다리는 동안 탈퇴나 공고 삭제로 매칭이 지워졌을 수 있다.
    match = found.populate_existing().first()
    if not match:
        raise HTTPException(status_code=404, detail="매칭 정보를 찾을 수 없습니다.")
    return match, job


def apply(db: Session, senior: models.User, post_id: UUID) -> models.Matching:
    if senior.role != "SENIOR":
        raise HTTPException(status_code=403, detail="시니어만 공고에 지원할 수 있습니다.")

    job = lock_job(db, post_id)
    return _create(
        db,
        job,
        senior.user_id,
        proposed_by="SENIOR",
        notify=job.requester_id,
        type="PROPOSAL",
        content=f"'{job.title}' 공고에 새로운 지원자가 있습니다!",
    )


def propose(db: Session, requester: models.User, post_id: UUID, senior_id: UUID) -> models.Matching:
    if requester.role != "REQUESTER":
        raise HTTPException(status_code=403, detail="요청자만 제안할 수 있습니다.")

    job = lock_job(db, post_id)
    if job.requester_id != requester.user_id:
        raise HTTPException(status_code=403, detail="본인의 공고에만 제안할 수 있습니다.")
    if db.get(models.SeniorProfile, senior_id) is None:
        raise HTTPException(status_code=404, detail="시니어를 찾을 수 없습니다.")

    return _create(
        db,
        job,
        senior_id,
        proposed_by="REQ",
        notify=senior_id,
        type="JOB",
        content=f"새로운 업무 제안이 도착했습니다: '{job.title}'",
    )


def decide(db: Session, user: models.User, match_id: UUID, status: str) -> None:
    """받은 지원이나 제안을 수락하거나 거절한다."""
    if status not in ("ACCEPTED", "REJECTED"):
        raise HTTPException(status_code=400, detail="수락 또는 거절만 요청할 수 있습니다.")

    match, job = lock_match(db, match_id, user)

    # 지원은 공고 주인이, 제안은 제안받은 시니어가 결정한다.
    decider_id = job.requester_id if match.proposed_by == "SENIOR" else match.senior_id
    if user.user_id != decider_id:
        raise HTTPException(status_code=403, detail="요청을 받은 사람만 수락하거나 거절할 수 있습니다.")
    if match.status != "WAITING":
        raise HTTPException(status_code=409, detail="이미 처리된 요청입니다.")
    if status == "ACCEPTED" and job.status != "OPEN":
        raise HTTPException(status_code=409, detail="모집이 끝난 공고입니다.")

    # 처리한 요청의 알림을 지운다. 수락이 취소될 수 있으므로 다른 지원자의 알림은 남긴다.
    db.query(models.Notification).filter(models.Notification.related_id == match_id).delete()

    match.status = status
    if status == "ACCEPTED":
        job.status = "MATCHED"
        _notify(
            db,
            _other_party(match, job, user),
            match,
            "ACCEPT",
            f"'{job.title}' 제안이 수락되었습니다! 채팅을 시작해보세요.",
        )
    db.commit()


def complete(db: Session, user: models.User, match_id: UUID) -> None:
    """일을 끝내고 두 사람의 신뢰 점수를 올린다. 앱처럼 시니어와 요청자 모두 끝낼 수 있다."""
    match, job = lock_match(db, match_id, user)
    if match.status != "ACCEPTED":
        raise HTTPException(status_code=409, detail="종료할 수 있는 활성화된 매칭이 아닙니다.")

    match.status = "DONE"
    job.status = "DONE"
    _add_trust(db, models.SeniorProfile, match.senior_id, 3)
    _add_trust(db, models.RequesterProfile, job.requester_id, 3)
    _notify(
        db,
        match.senior_id,
        match,
        "DONE",
        f"'{job.title}' 업무가 완료 처리되었습니다. 수고하셨습니다!",
    )
    db.commit()


def cancel(db: Session, user: models.User, match_id: UUID) -> None:
    """수락된 매칭을 취소하고 공고를 다시 연다. 취소한 사람의 신뢰 점수를 내린다."""
    match, job = lock_match(db, match_id, user)
    if match.status != "ACCEPTED":
        raise HTTPException(status_code=409, detail="취소할 수 있는 활성화된 매칭이 아닙니다.")

    match.status = "CANCELED"
    job.status = "OPEN"
    profile = models.SeniorProfile if user.user_id == match.senior_id else models.RequesterProfile
    _add_trust(db, profile, user.user_id, -3)
    _notify(
        db,
        _other_party(match, job, user),
        match,
        "CANCELED",
        f"'{job.title}' 제안이 취소되었습니다.",
    )
    db.commit()


# 새 지원과 제안은 모집 중인 공고에 시니어마다 한 번만 받는다.
def _create(db, job, senior_id, *, proposed_by, notify, type, content) -> models.Matching:
    existing = (
        db.query(models.Matching)
        .filter(models.Matching.post_id == job.post_id, models.Matching.senior_id == senior_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="이미 지원(또는 제안)된 공고입니다.")
    if job.status != "OPEN":
        raise HTTPException(status_code=409, detail="모집이 끝난 공고입니다.")

    match = models.Matching(
        post_id=job.post_id, senior_id=senior_id, proposed_by=proposed_by, status="WAITING"
    )
    db.add(match)
    db.flush()  # 알림에 넣을 매칭 ID를 먼저 받는다.
    _notify(db, notify, match, type, content)
    db.commit()
    db.refresh(match)
    return match


def _other_party(match, job, user) -> UUID:
    return job.requester_id if user.user_id == match.senior_id else match.senior_id


def _notify(db, user_id, match, type, content) -> None:
    db.add(
        models.Notification(
            user_id=user_id, related_id=match.match_id, type=type, content=content
        )
    )


# 다른 요청이 같은 사람의 점수를 동시에 바꿔도 사라지지 않게 DB에서 더한다.
def _add_trust(db, profile, user_id, points) -> None:
    db.query(profile).filter(profile.user_id == user_id).update(
        {profile.trust_score: profile.trust_score + points}
    )
