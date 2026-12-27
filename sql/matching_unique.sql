-- 이미 만들어진 DB에 한 번 실행한다. 새 DB는 앱 시작 시 models.py 기준으로 만들어진다.
-- 중복이 남아 있으면 마지막 ALTER TABLE이 실패하므로, 먼저 아래 조회로 확인하고 남길 매칭을 정한다.
SELECT post_id, senior_id, count(*)
FROM matchings
GROUP BY post_id, senior_id
HAVING count(*) > 1;

ALTER TABLE matchings
    ADD CONSTRAINT uq_matchings_post_senior UNIQUE (post_id, senior_id);
