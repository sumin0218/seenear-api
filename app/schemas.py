from pydantic import BaseModel, Field, EmailStr, HttpUrl, field_validator
from pgvector.sqlalchemy import Vector
from typing import List, Optional
from uuid import UUID
from datetime import date, time, datetime
from enum import Enum
from zoneinfo import ZoneInfo

# --- 공통 Enums ---
class UserRole(str, Enum):
    SENIOR = "SENIOR"
    REQUESTER = "REQUESTER"
    ADMIN = "ADMIN"

class MatchStatus(str, Enum):
    WAITING = "WAITING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCLED = "CANCELED"
    DONE = "DONE"

class JobStatus(str, Enum):
    OPEN = "OPEN"
    MATCHED = "MATCHED"
    DONE = "DONE"
    EXPIRED = "EXPIRED"

class NotificationType(str, Enum):
    PROPOSAL = "PROPOSAL"
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    JOB = "JOB"
    DONE = "DONE"
    CANCELED = "CANCELED"

class SeniorReportReason(str, Enum): # 시니어가 요청자를 신고할 때의 사유
    RUDENESS = "RUDENESS"
    UNREASONABLE_REQUESTS = "UNREASON"
    TARDINESS = "TARDINESS"
    NO_SHOW = "NO_SHOW"
    LATE_PAYMENT = "LATE_PAYMENT"
    NON_PAYMENT = "NON_PAYMENT"

class RequesterReportReason(str, Enum): # 요청자가 시니어를 신고할 때의 사유
    POOR_QUALITY = "POOR_QUALITY"
    RUDENESS = "RUDENESS"
    TARDINESS = "TARDINESS"
    NO_SHOW = "NO_SHOW"

class ReportStatus(str, Enum):
    PENDING = "PENDING"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"

class GenderPreference(str, Enum):
    MALE = "MALE"
    FEMALE = "FEMALE"
    ANY = "ANY"


# --- 1. Auth & Profiles ---

class Token(BaseModel):
    access_token: str
    token_type: str
    is_registered: bool
    role: Optional[UserRole] = None

# OTP 인증

class OTPRequest(BaseModel):
    phone_number: str = Field(..., example="01012345678")

class OTPVerify(BaseModel):
    phone_number: str = Field(..., example="01012345678")
    otp_code: str = Field(..., example="123456")

# 로그인응답

class LoginRequest(BaseModel):
    phone_number: str
    otp_code: str

class LoginResponse(BaseModel):
    access_token: str
    is_registered: bool
    role: Optional[UserRole] = None

# 위치 정보 기본 구조 (위경도)
class LocationBase(BaseModel):
    location_name: str
    latitude: float
    longitude: float
    is_primary: Optional[bool] = False

# 저장할 때만 범위를 검사한다. 이미 저장된 값을 조회할 때는 막지 않는다.
class LocationCreate(LocationBase):
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)

class LocationResponse(LocationBase):
    location_id: UUID

    class Config:
        from_attributes = True

class LocationListResponse(BaseModel):
    locations: List[LocationResponse]

class LocationUpdateList(BaseModel):
    locations: List[LocationCreate]

# 시니어 가입/수정
class SeniorCreate(BaseModel):
    phone_number: str
    name: str
    gender: str
    birth_year: int
    auth_code: Optional[str] = None
    profile_icon: Optional[str] = "default_icon"
    bio_summary: Optional[str] = None
    gender_preference: Optional[GenderPreference] = GenderPreference.ANY
    main_tags: List[str] = []
    sub_tags: List[str] = []
    embedding: List[float] = []
    locations: List[LocationCreate] = Field(..., min_items=1, max_items=3)

class SeniorUpdate(BaseModel):
    name: Optional[str] = None
    gender: Optional[str] = None
    main_tags: List[str] = None
    sub_tags: List[str] = None
    profile_image_url: Optional[str] = None
    birth_year: Optional[int] = None
    bio_summary: Optional[str] = None
    profile_icon: Optional[str] = None
    embedding: List[float] = []

    locations: Optional[List[LocationCreate]] = Field(None, min_length=1, max_length=3)

# 시니어 상세 응답 (위치 정보 포함)
class SeniorDetailResponse(BaseModel):
    user_id: UUID
    name: str
    gender: str
    birth_year: int
    trust_score: int = 50
    profile_icon: Optional[str] = None 
    bio_summary: Optional[str] = None
    main_tags: List[str]
    sub_tags: List[str]
    embedding: List[float] = []

    locations: List[LocationResponse] = []

    class Config:
        from_attributes = True

# 요청자 가입/수정
class RequesterCreate(BaseModel):
    phone_number: str
    nickname: str
    gender: str
    gender_preference: Optional[GenderPreference] = GenderPreference.ANY
    birth_year: int

class RequesterResponse(BaseModel):
    user_id: UUID
    nickname: str
    profile_image_url: Optional[str] = None
    gender_preference: Optional[GenderPreference] = GenderPreference.ANY

    trust_score: int

    class Config:
        from_attributes = True

class RequesterUpdate(BaseModel):
    nickname: Optional[str] = None
    gender: Optional[str] = None
    birth_year: Optional[int] = None
    gender_preference: Optional[GenderPreference] = GenderPreference.ANY
    profile_image_url: Optional[str] = None

# --- 2. Job Posts ---

class JobPostCreate(BaseModel):
    title: str
    content: str
    main_tags: List[str]
    sub_tags: List[str]
    thumbnail_url: Optional[str] = None
    job_date: date
    start_time: time
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    location_name: str
    reward: int = Field(0, ge=0)
    embedding: List[float] = []
    image_urls: List[str] = []

    @field_validator("job_date")
    @classmethod
    def not_past(cls, value: date) -> date:
        if value < datetime.now(ZoneInfo("Asia/Seoul")).date():
            raise ValueError("지난 날짜는 등록할 수 없습니다.")
        return value

class JobPostUpdate(BaseModel):
    title: Optional[str] = None
    content: Optional[str] = None
    embedding: List[float] = []

    status: Optional[JobStatus] = None

class JobPostResponse(BaseModel):
    post_id: UUID
    requester_id: UUID
    title: str
    main_tags: List[str]
    sub_tags: List[str]
    job_date: date
    location_name: str
    thumbnail_url: Optional[str]
    status: JobStatus
    embedding: List[float] = []
    created_at: datetime

    class Config:
        from_attributes = True

class JobPostDetailResponse(JobPostResponse):
    content: str
    latitude: float
    longitude: float
    reward: int
    image_urls: List[str] = []

# --- 3. Matchings & Notifications ---

class MatchResponse(BaseModel):
    match_id: UUID
    post_id: UUID
    senior_id: UUID
    status: MatchStatus
    created_at: datetime

    class Config:
        from_attributes = True

class MatchApplyRequest(BaseModel):
    post_id: UUID

class MatchProposeRequest(BaseModel):
    post_id: UUID
    senior_id: UUID

class MatchStatusUpdate(BaseModel):
    status: MatchStatus

    class Config:
        from_attributes = True


class NotificationResponse(BaseModel):
    noti_id: UUID
    type: NotificationType
    content: str
    related_id: UUID
    is_read: bool
    created_at: datetime

    class Config:
        from_attributes = True


# --- 4. User Report ---
class UserReportRequest(BaseModel):
    reported_user_id: UUID
    reason: list[SeniorReportReason] | list[RequesterReportReason]
    description: Optional[str] = None

class UserReportCreate(UserReportRequest):
    pass

class UserReportResponse(BaseModel):
    report_id: UUID
    reporter_user_id: UUID
    reported_user_id: UUID
    reason: list[SeniorReportReason] | list[RequesterReportReason]
    description: Optional[str] = None
    status: ReportStatus
    created_at: datetime

    class Config:
        from_attributes = True

# --- 5. AI Tag Extraction ---

# 시니어 태그 추천 요청용
class SeniorTagRecommendRequest(BaseModel):
    content: str

# 공고 카테고리 추천 요청용
class JobTagRecommendRequest(BaseModel):
    title: str
    content: str