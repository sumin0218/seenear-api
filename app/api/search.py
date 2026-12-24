from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import models, schemas
from app.api.deps import get_current_user
from app.core.database import get_db

router = APIRouter(prefix="/api/search", tags=["search"])
Radius = Annotated[int, Query(ge=0, description="검색 반경(m)")]


def _within(first, second, meters: int):
    # Use the spherical geography overload. PostGIS derives its WGS84 sphere
    # from (2a+b)/3, while the original Haversine code used R=6,371,000 m.
    radius = meters * (6371008.771415059 / 6371000.0)
    return func.ST_DWithin(first, second, radius, False)


@router.get("/jobs", response_model=list[schemas.JobPostResponse])
def get_searched_jobs_for_senior(
    range_m: Radius = 15000,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.role != "SENIOR":
        raise HTTPException(status_code=403, detail="시니어만 추천 공고를 볼 수 있습니다.")

    uid = current_user.user_id
    if db.scalar(select(models.SeniorProfile.user_id).filter_by(user_id=uid)) is None:
        raise HTTPException(status_code=404, detail="시니어 프로필을 찾을 수 없습니다.")

    return nearby_jobs(db, uid, range_m)


def nearby_jobs(db: Session, uid: UUID, range_m: int):
    job, loc = models.JobPost, models.SeniorLocation
    # Distinct IDs only: a job can be near several of the user's locations.
    hits = (
        select(job.post_id)
        .select_from(loc)
        .join(job, _within(job.location_coord, loc.coords, range_m))
        .where(loc.user_id == uid, job.status == "OPEN")
        .distinct()
        .subquery()
    )
    return db.scalars(select(job).join(hits, job.post_id == hits.c.post_id)).all()


@router.get("/seniors/{post_id}", response_model=list[schemas.SeniorDetailResponse])
def get_searched_seniors(
    post_id: UUID,
    range_m: Radius = 15000,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if current_user.role != "REQUESTER":
        raise HTTPException(status_code=403, detail="요청자만 시니어를 검색할 수 있습니다.")

    job, loc, senior = models.JobPost, models.SeniorLocation, models.SeniorProfile
    if db.scalar(select(job.post_id).filter_by(post_id=post_id)) is None:
        raise HTTPException(status_code=404, detail="공고를 찾을 수 없습니다.")

    nearby = (
        select(loc.user_id)
        .select_from(job)
        .join(loc, _within(loc.coords, job.location_coord, range_m))
        .where(job.post_id == post_id)
    )
    return db.scalars(select(senior).where(senior.user_id.in_(nearby))).all()
