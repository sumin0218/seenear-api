from sqlalchemy.orm import Session

from app import models


# 매칭과 그 매칭의 알림을 함께 지운다.
def delete_matches(db: Session, condition):
    ids = [row.match_id for row in db.query(models.Matching.match_id).filter(condition)]
    db.query(models.Notification).filter(models.Notification.related_id.in_(ids)).delete()
    db.query(models.Matching).filter(models.Matching.match_id.in_(ids)).delete()


# 공고에 연결된 매칭, 알림, 이미지를 지운 뒤 공고를 지운다.
def delete_jobs(db: Session, post_ids: list):
    delete_matches(db, models.Matching.post_id.in_(post_ids))
    db.query(models.JobImage).filter(models.JobImage.post_id.in_(post_ids)).delete()
    db.query(models.JobPost).filter(models.JobPost.post_id.in_(post_ids)).delete()
