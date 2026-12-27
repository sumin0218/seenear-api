from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_current_user
from app.core.database import get_db
from app.db.cleanup import delete_jobs
from app.services import tags
from app.services.matching import lock_job
from app.utils.ai_tags import JOB_PROMPT
from app.utils.vector_embedding import get_embedding

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

# [POST] 공고 내용에 맞는 태그 추천
@router.post("/recommend-tags")
def get_recommended_tags(payload: schemas.JobTagRecommendRequest):
    return tags.recommend(JOB_PROMPT, f"{payload.title} {payload.content}")

# [POST] 새로운 소일거리 공고 등록 (이미지 포함)
@router.post("", response_model=schemas.JobPostResponse)
def create_job(
    payload: schemas.JobPostCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role != "REQUESTER":
        raise HTTPException(status_code=403, detail="요청자만 공고를 등록할 수 있습니다.")

    main_tags, sub_tags = tags.resolve(payload.sub_tags, JOB_PROMPT, payload.content)

    # 💡 제목 + 본문 결합하여 임베딩 생성
    combined_text = f"{payload.title} {payload.content}"
    job_embedding = get_embedding(combined_text)

    # 4) JobPost 생성
    new_job = models.JobPost(
        requester_id=current_user.user_id,
        title=payload.title,
        content=payload.content,
        main_tags=main_tags,
        sub_tags=sub_tags,
        job_date=payload.job_date,
        location_name=payload.location_name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        start_time=payload.start_time,
        embedding=job_embedding,
        reward=payload.reward,
        status="OPEN"
        # thumbnail_url=payload.thumbnail_url
    )
    db.add(new_job)
    db.flush() # ID 확보

    # 이미지 URL 저장
    for url in payload.image_urls:
        db.add(models.JobImage(post_id=new_job.post_id, image_url=url))
    
    db.commit()
    db.refresh(new_job)
    return new_job

# [GET] 내가 작성한 공고 목록 조회
@router.get("/my", response_model=List[schemas.JobPostResponse])
def get_my_jobs(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return db.query(models.JobPost).filter(models.JobPost.requester_id == current_user.user_id).all()

# [GET] 특정 공고 상세 정보 조회
@router.get("/{post_id}", response_model=schemas.JobPostDetailResponse)
def get_job_detail(post_id: UUID, db: Session = Depends(get_db)):
    job = db.query(models.JobPost).filter(models.JobPost.post_id == post_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="공고를 찾을 수 없습니다.")
    return job

# [PATCH] 공고 내용 수정 또는 모집 상태 변경
@router.patch("/{post_id}")
def update_job(
    post_id: UUID,
    payload: schemas.JobPostUpdate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    job = db.query(models.JobPost).filter(models.JobPost.post_id == post_id).first()
    if not job or job.requester_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="권한이 없거나 공고가 없습니다.")

    update_data = payload.model_dump(exclude_unset=True)

    # 매칭 상태는 수락·완료·취소 API로만 바뀐다. 여기서는 모집을 닫거나 다시 여는 것만 받는다.
    if "status" in update_data:
        if update_data["status"] not in ("OPEN", "EXPIRED"):
            raise HTTPException(status_code=400, detail="모집 중 또는 마감으로만 바꿀 수 있습니다.")
        job = lock_job(db, post_id)
        if job.status not in ("OPEN", "EXPIRED"):
            raise HTTPException(status_code=409, detail="매칭된 공고의 상태는 직접 바꿀 수 없습니다.")

    for key, value in update_data.items():
        setattr(job, key, value)
    
    if "title" in update_data or "content" in update_data:
        combined_text = f"{job.title} {job.content}"
        job.embedding = get_embedding(combined_text)

    db.commit()
    return {"message": "수정 완료"}

# [DELETE] 공고 삭제 (연관된 매칭 및 이미지 포함)
@router.delete("/{post_id}")
def delete_job(
    post_id: UUID,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    job = db.query(models.JobPost).filter(models.JobPost.post_id == post_id).first()
    if not job or job.requester_id != current_user.user_id:
        raise HTTPException(status_code=403, detail="권한이 없거나 공고가 없습니다.")
    
    lock_job(db, post_id)
    in_progress = db.query(models.Matching).filter(
        models.Matching.post_id == post_id, models.Matching.status == "ACCEPTED"
    ).first()
    if in_progress:
        raise HTTPException(status_code=409, detail="진행 중인 매칭을 끝내거나 취소한 뒤 삭제할 수 있습니다.")

    delete_jobs(db, [post_id])
    db.commit()
    return {"message": "삭제 완료"}
