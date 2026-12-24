from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_current_user
from app.api.search import Radius, get_searched_seniors, nearby_jobs
from app.core.database import get_db

# Keep the original URL spelling for existing clients.
router = APIRouter(prefix="/api/recommand", tags=["recommand"])


@router.get("/recommend-jobs", response_model=list[schemas.JobPostResponse])
def get_recommended_jobs_for_senior(
    range_m: Radius = 15000,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.role != "SENIOR":
        raise HTTPException(status_code=403, detail="시니어만 추천 공고를 볼 수 있습니다.")
    tags = db.scalar(
        select(models.SeniorProfile.sub_tags).filter_by(user_id=current_user.user_id)
    )
    if not tags:
        return []
    return nearby_jobs(db, current_user.user_id, range_m)


@router.get("/recommend-seniors/{post_id}", response_model=list[schemas.SeniorDetailResponse])
def get_recommended_seniors(
    post_id: UUID,
    range_m: Radius = 15000,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return get_searched_seniors(post_id, range_m, db, current_user)
