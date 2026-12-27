from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_current_user
from app.core.database import get_db
from app.services import matching

router = APIRouter(prefix="/api/matches", tags=["matches"])


# [POST] 시니어가 특정 공고에 지원하기
@router.post("/apply", response_model=schemas.MatchResponse)
def apply_job(
    payload: schemas.MatchApplyRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    return matching.apply(db, current_user, payload.post_id)


# [POST] 요청자가 특정 시니어에게 업무 직접 제안하기
@router.post("/propose", response_model=schemas.MatchResponse)
def propose_job(
    payload: schemas.MatchProposeRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    return matching.propose(db, current_user, payload.post_id, payload.senior_id)


# [PATCH] 매칭 요청 수락 또는 거절 처리
@router.patch("/{match_id}/status")
def update_match_status(
    match_id: UUID,
    payload: schemas.MatchStatusUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    matching.decide(db, current_user, match_id, payload.status.value)
    return {"message": f"매칭 상태가 {payload.status.value}로 변경되었습니다."}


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
    matching.complete(db, current_user, match_id)
    return {"message": "소일거리가 성공적으로 종료되었습니다."}


# [DELETE] 잡힌 매칭을 취소 (시니어 또는 요청자가 매칭을 취소하는 경우)
@router.delete("/{match_id}/cancel")
def cancel_match(
    match_id: UUID,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    matching.cancel(db, current_user, match_id)
    return {"message": "매칭이 성공적으로 취소되었습니다."}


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
