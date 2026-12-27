from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, jobs, locations, matches, recommand, report, search

# 테이블은 서버가 만들지 않는다. 배포 전에 `alembic upgrade head`로 맞춘다.
app = FastAPI(title="SEENEAR API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (auth, jobs, locations, matches, report, recommand, search):
    app.include_router(module.router)


@app.get("/")
def root():
    return {"message": "SEENEAR RDS Server is Live!"}
