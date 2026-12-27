from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app import models, schemas
from app.api.deps import get_current_user
from uuid import UUID
from typing import List

router = APIRouter(prefix="/api/matches", tags=["matches"])


# 같은 공고의 지원, 수락, 완료, 취소는 공고 행을 잠그고 차례로 처리한다.
# 잠금을 기다리는 동안 값이 바뀔 수 있어 잠근 뒤의 최신 값을 다시 읽는다.
def lock_job(db: Session, post_id: UUID) -> models.JobPost:
    job = db.query(models.JobPost).filter(
        models.JobPost.post_id == post_id
    ).populate_existing().with_for_update().first()
    if not job:
        raise HTTPException(status_code=404, detail="존재하지 않는 공고입니다.")
    return job


# 매칭과 공고를 함께 잠그고, 시니어나 공고 주인이 아니면 막는다.
def lock_match(db: Session, match_id: UUID, user: models.User):
    match = db.query(models.Matching).filter(models.Matching.match_id == match_id).first()
    if not match:
        raise HTTPException(status_code=404, detail="매칭 정보를 찾을 수 없습니다.")

    job = lock_job(db, match.post_id)
    if user.user_id not in (match.senior_id, job.requester_id):
        raise HTTPException(status_code=403, detail="이 매칭을 변경할 권한이 없습니다.")

    # 잠금을 기다리는 동안 탈퇴나 공고 삭제로 매칭이 지워졌을 수 있다.
    match = db.query(models.Matching).filter(
        models.Matching.match_id == match_id
    ).populate_existing().first()
    if not match:
        raise HTTPException(status_code=404, detail="매칭 정보를 찾을 수 없습니다.")
    return match, job


# 새 지원과 제안은 모집 중인 공고에 시니어마다 한 번만 받는다.
def check_new_match(db: Session, job: models.JobPost, senior_id: UUID):
    existing = db.query(models.Matching).filter(
        models.Matching.post_id == job.post_id,
        models.Matching.senior_id == senior_id
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="이미 지원(또는 제안)된 공고입니다.")
    if job.status != "OPEN":
        raise HTTPException(status_code=409, detail="모집이 끝난 공고입니다.")


# [POST] 시니어가 특정 공고에 지원하기
@router.post("/apply", response_model=schemas.MatchResponse)
def apply_job(
    payload: schemas.MatchApplyRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != "SENIOR":
        raise HTTPException(status_code=403, detail="시니어만 공고에 지원할 수 있습니다.")

    job = lock_job(db, payload.post_id)
    check_new_match(db, job, current_user.user_id)

    # 1) 매칭 생성
    new_match = models.Matching(
        post_id=payload.post_id,
        senior_id=current_user.user_id,
        proposed_by="SENIOR",
        status="WAITING"
    )
    db.add(new_match)
    db.flush()

    # 2) 요청자에게 알림 생성
    new_noti = models.Notification(
        user_id=job.requester_id,
        related_id=new_match.match_id,
        type="PROPOSAL",
        content=f"'{job.title}' 공고에 새로운 지원자가 있습니다!"
    )
    db.add(new_noti)
    
    db.commit()
    db.refresh(new_match)
    return new_match

# [POST] 요청자가 특정 시니어에게 업무 직접 제안하기
@router.post("/propose", response_model=schemas.MatchResponse)
def propose_job(
    payload: schemas.MatchProposeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != "REQUESTER":
        raise HTTPException(status_code=403, detail="요청자만 제안할 수 있습니다.")

    job = lock_job(db, payload.post_id)
    if job.requester_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="본인의 공고에만 제안할 수 있습니다.")

    senior = db.query(models.SeniorProfile).filter(models.SeniorProfile.user_id == payload.senior_id).first()
    if not senior:
        raise HTTPException(status_code=404, detail="시니어를 찾을 수 없습니다.")
    check_new_match(db, job, payload.senior_id)

    # 1) 매칭 생성
    new_match = models.Matching(
        post_id=payload.post_id,
        senior_id=payload.senior_id,
        proposed_by="REQ",
        status="WAITING"
    )
    db.add(new_match)
    db.flush()

    # 2) 시니어에게 알림 생성
    new_noti = models.Notification(
        user_id=payload.senior_id,
        related_id=new_match.match_id,
        type="JOB",
        content=f"새로운 업무 제안이 도착했습니다: '{job.title}'"
    )
    db.add(new_noti)
    
    db.commit()
    db.refresh(new_match)
    return new_match

# [PATCH] 매칭 요청 수락 또는 거절 처리
@router.patch("/{match_id}/status")
def update_match_status(
    match_id: UUID,
    payload: schemas.MatchStatusUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if payload.status not in ("ACCEPTED", "REJECTED"):
        raise HTTPException(status_code=400, detail="수락 또는 거절만 요청할 수 있습니다.")

    match, job = lock_match(db, match_id, current_user)

    # 지원은 공고 주인이, 제안은 제안받은 시니어가 결정한다.
    decider_id = job.requester_id if match.proposed_by == "SENIOR" else match.senior_id
    if current_user.user_id != decider_id:
        raise HTTPException(status_code=403, detail="요청을 받은 사람만 수락하거나 거절할 수 있습니다.")
    if match.status != "WAITING":
        raise HTTPException(status_code=409, detail="이미 처리된 요청입니다.")

    if payload.status == "ACCEPTED":
        if job.status != "OPEN":
            raise HTTPException(status_code=409, detail="모집이 끝난 공고입니다.")
        match.status = "ACCEPTED"
        job.status = "MATCHED" # 공고 상태 변경
        
        # 처리한 요청의 알림을 지운다. 수락이 취소될 수 있으므로 다른 지원자의 알림은 남긴다.
        db.query(models.Notification).filter(
            models.Notification.related_id == match_id
        ).delete()
        
        # 상대방에게 수락 알림 생성
        target_user_id = job.requester_id if current_user.role == "SENIOR" else match.senior_id
        db.add(models.Notification(
            user_id=target_user_id,
            related_id=match.match_id,
            type="ACCEPT",
            content=f"'{job.title}' 제안이 수락되었습니다! 채팅을 시작해보세요."
        ))

    elif payload.status == "REJECTED":
        match.status = "REJECTED"
        # 거절 시 해당 매칭 알림만 삭제
        db.query(models.Notification).filter(models.Notification.related_id == match_id).delete()

    db.commit()
    return {"message": f"매칭 상태가 {payload.status}로 변경되었습니다."}

# [GET] 현재 진행 중인(ACCEPTED) 매칭 목록 조회
# 시니어와 요청자 모두 본인이 포함된 'ACCEPTED' 상태의 매칭을 확인합니다.
@router.get("/active", response_model=List[schemas.MatchResponse])
def get_active_matches(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(models.Matching).filter(models.Matching.status == "ACCEPTED")
    
    if current_user.role == "SENIOR":
        query = query.filter(models.Matching.senior_id == current_user.user_id)
    else:
        # 요청자의 경우 본인이 쓴 공고와 연결된 매칭만 필터링
        query = query.join(models.JobPost).filter(models.JobPost.requester_id == current_user.user_id)
        
    return query.all()


# [POST] 완료된 업무의 종료 처리 (매칭 및 공고 상태 업데이트)
@router.post("/{match_id}/complete")
def complete_job(
    match_id: UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    # 앱의 '일 종료' 버튼이 시니어 화면에도 있어 두 당사자 모두 종료할 수 있다.
    match, job = lock_match(db, match_id, current_user)
    if match.status != "ACCEPTED":
        raise HTTPException(status_code=409, detail="종료할 수 있는 활성화된 매칭이 아닙니다.")

    match.status = "DONE"
    job.status = "DONE"

    # 시니어 & 요청자 각각의 trust_score 업데이트 로직 (예시: 시니어는 +3, 요청자는 +3)
    senior = db.query(models.SeniorProfile).filter(models.SeniorProfile.user_id == match.senior_id).first()
    requester = db.query(models.RequesterProfile).filter(models.RequesterProfile.user_id == job.requester_id).first()

    # 프로필이 존재할 때만 점수 부여 (안전장치)
    if senior:
        senior.trust_score += 3
    if requester:
        requester.trust_score += 3

    # 종료 알림 생성 (시니어에게 수고했다는 알림)
    db.add(models.Notification(
        user_id=match.senior_id,
        related_id=match.match_id,
        type="DONE",
        content=f"'{job.title}' 업무가 완료 처리되었습니다. 수고하셨습니다!"
    ))
    
    db.commit()
    return {"message": "소일거리가 성공적으로 종료되었습니다."}

# [GET] 내 알림 내역 조회 (최신순)
@router.get("/notifications", response_model=List[schemas.NotificationResponse])
def get_notifications(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # .all()을 호출하면 리스트가 반환되므로 위 response_model도 List여야 합니다.
    return db.query(models.Notification).filter(
        models.Notification.user_id == current_user.user_id
    ).order_by(models.Notification.created_at.desc()).all()

# [DELETE] 특정 알림 삭제 (예: 사용자가 알림을 읽고 삭제하는 경우)
@router.delete("/notifications/{noti_id}")
def delete_notification(
    noti_id: UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    noti = db.query(models.Notification).filter(
        models.Notification.noti_id == noti_id,
        models.Notification.user_id == current_user.user_id
    ).first()
    
    if not noti:
        raise HTTPException(status_code=404, detail="알림을 찾을 수 없습니다.")
    
    db.delete(noti)
    db.commit()
    return {"message": "알림이 삭제되었습니다."}   


# [DELETE] 잡힌 매칭을 취소 (시니어 또는 요청자가 매칭을 취소하는 경우)
@router.delete("/{match_id}/cancel")
def cancel_match(
    match_id: UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    match, job = lock_match(db, match_id, current_user)
    if match.status != "ACCEPTED":
        raise HTTPException(status_code=409, detail="취소할 수 있는 활성화된 매칭이 아닙니다.")

    match.status = "CANCELED"
    job.status = "OPEN" # 공고 상태 원복
    
    # 취소한 주체의 trust_score 감점 로직 (예시: -3점)
    if current_user.role == "SENIOR":
        senior = db.query(models.SeniorProfile).filter(models.SeniorProfile.user_id == match.senior_id).first()
        if senior:
            senior.trust_score -= 3
    else:
        requester = db.query(models.RequesterProfile).filter(models.RequesterProfile.user_id == job.requester_id).first()
        if requester:
            requester.trust_score -= 3

    # 상대방에게 취소 알림 생성
    target_user_id = job.requester_id if current_user.role == "SENIOR" else match.senior_id
    db.add(models.Notification(
        user_id=target_user_id,
        related_id=match.match_id,
        type="CANCELED",
        content=f"'{job.title}' 제안이 취소되었습니다."
    ))
    
    db.commit()
    return {"message": "매칭이 성공적으로 취소되었습니다."}

