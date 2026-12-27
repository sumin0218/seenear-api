-- Used by benchmarks/radius.py. Real databases use the Alembic migration 0002 instead.
-- The API writes longitude/latitude; older imports may lack matching points.
UPDATE senior_locations
SET coords = ST_SetSRID(ST_MakePoint(longitude, latitude),4326)::geography
WHERE coords IS NULL OR ST_X(coords::geometry) <> longitude OR ST_Y(coords::geometry) <> latitude;

UPDATE job_posts
SET location_coord = ST_SetSRID(ST_MakePoint(longitude, latitude),4326)::geography
WHERE location_coord IS NULL OR ST_X(location_coord::geometry) <> longitude
   OR ST_Y(location_coord::geometry) <> latitude;

CREATE INDEX IF NOT EXISTS ix_senior_locations_user_id ON senior_locations(user_id);
CREATE INDEX IF NOT EXISTS idx_senior_locations_coords ON senior_locations USING gist(coords);
CREATE INDEX IF NOT EXISTS idx_job_posts_location_coord ON job_posts USING gist(location_coord);
ANALYZE senior_locations;
ANALYZE job_posts;
