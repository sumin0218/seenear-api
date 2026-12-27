from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import models
from app.db.cleanup import delete_jobs, delete_matches


# 사용자와 관련된 모든 공고를 잠근다. 다른 API와 같은 공고, 사용자 순서로 잠가 교착을 피한다.
def lock_user_and_jobs(db: Session, uid: UUID):
    job, match = models.JobPost, models.Matching
    joined = db.query(match.post_id).filter(match.senior_id == uid)
    related = db.query(job.post_id).filter(
        or_(job.requester_id == uid, job.post_id.in_(joined))
    ).order_by(job.post_id)

    for _ in range(3):
        locked = {row.post_id for row in related.with_for_update()}
        user = db.query(models.User.user_id).filter(models.User.user_id == uid).with_for_update().first()
        if not user:
            raise HTTPException(status_code=404, detail="이미 탈퇴한 사용자입니다.")

        # 사용자를 잠근 뒤에는 새 공고나 매칭이 생기지 않는다.
        # 그 직전에 생긴 공고가 있으면 잠금을 모두 풀고 처음부터 다시 잠근다.
        if {row.post_id for row in related} <= locked:
            return
        db.rollback()

    raise HTTPException(status_code=409, detail="처리 중인 요청이 있습니다. 잠시 후 다시 시도해주세요.")


# 프로필과 거점은 CASCADE로 지워지고, 공고·매칭·신고는 먼저 직접 지운다.
def withdraw(db: Session, current_user: models.User):
    uid = current_user.user_id
    job, match = models.JobPost, models.Matching

    lock_user_and_jobs(db, uid)

    own_jobs = [row.post_id for row in db.query(job.post_id).filter(job.requester_id == uid)]
    mine = or_(match.senior_id == uid, match.post_id.in_(own_jobs))
    if db.query(match).filter(mine, match.status == "ACCEPTED").first():
        raise HTTPException(status_code=409, detail="진행 중인 일을 끝내거나 취소한 뒤 탈퇴할 수 있습니다.")

    delete_matches(db, match.senior_id == uid)
    delete_jobs(db, own_jobs)
    db.query(models.UserReport).filter(
        or_(models.UserReport.reporter_user_id == uid, models.UserReport.reported_user_id == uid)
    ).delete()
    db.delete(current_user)
    db.commit()
