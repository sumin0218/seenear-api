<div align="center">

# SEENEAR

**자주 가는 곳 주변에서 찾는 시니어 일자리**

제2회 경희대학교 세모톤 장려상 · 2026.03–04 · 7인 팀

`Python`  `FastAPI`  `SQLAlchemy`  `PostgreSQL`  `PostGIS`  `pgvector`

[서비스 소개](#서비스-소개) · [시스템 설계](#시스템-설계) · [주요 API](#주요-api) · [저장소 구조](#저장소-구조) · [로컬 실행](#로컬-실행) · [검색 실험](benchmarks/README.md)

</div>

---

## 서비스 소개

오전에는 집 근처에서, 오후에는 복지관 근처에서 일할 수 있다면 어떨까요? SEENEAR에서는 시니어가 자주 가는 장소를 여러 곳 등록하고, 그중 한 곳에서라도 가까운 일자리를 찾을 수 있습니다. 구인자도 근무지 주변에서 활동하는 시니어에게 직접 일을 제안할 수 있습니다.

| 시니어 | 구인자 |
| --- | --- |
| 자기소개와 활동 거점을 등록합니다. | 업무 내용과 근무지를 담은 공고를 올립니다. |
| 거점 주변에서 모집 중인 일자리를 찾습니다. | 공고 위치를 기준으로 주변 시니어를 찾습니다. |
| 원하는 공고에 지원하거나 제안에 응답합니다. | 지원자를 확인하거나 먼저 일자리를 제안합니다. |

이 저장소는 두 사용자의 가입부터 검색, 지원·제안, 매칭 상태 관리까지 담당하는 **백엔드 API**입니다. `mock_frontend/`에는 API 호출을 시험하는 Dart 코드가 있습니다.

## 시스템 설계

```mermaid
flowchart LR
    A["시니어 · 구인자"] --> B["Flutter 앱"]
    B -->|HTTP · JSON| C["FastAPI · EC2"]
    C -->|SQLAlchemy| D[("PostgreSQL · RDS")]
    C -->|태그 추출| E["Gemini"]
    C -->|문장 임베딩| F["Ko-SBERT"]
    D --- G["PostGIS · 활동 거점과 근무지"]
    D --- H["pgvector · 소개와 공고 벡터"]
```

**활동 거점과 근무지**

[데이터 모델](app/models.py)에서 한 사용자에게 여러 `senior_locations`를 연결하고, 공고마다 `job_posts`에 근무지 하나를 저장합니다. 두 좌표는 모두 PostGIS의 `geography(Point, 4326)` 타입입니다. [검색 API](app/api/search.py)는 기본 반경 15km 안에 있는 위치를 찾고, 두 거점에서 같은 공고가 검색돼도 한 번만 보여 줍니다.

**지원과 제안**

시니어가 지원하든 구인자가 제안하든 [매칭 규칙](app/services/matching.py)은 같은 `matchings` 테이블에 공고와 시니어를 연결합니다. 지원은 공고 주인이, 제안은 제안받은 시니어가 수락하거나 거절합니다. 같은 공고에 요청이 동시에 들어와도 한 명만 수락되도록 공고 행을 잠그고 차례로 처리합니다.

**태그와 임베딩**

[Gemini](app/utils/ai_tags.py)로 자기소개와 업무 설명에서 태그를 추출하고 [Ko-SBERT](app/utils/vector_embedding.py)로 만든 벡터를 저장합니다. AI 라이브러리나 키가 없으면 태그는 직접 골라야 하고 벡터는 비워 두며, 나머지 기능은 그대로 동작합니다. 현재 [추천 API](app/api/recommand.py)는 반경 내 후보를 반환합니다. 공고 추천에는 시니어의 관심 태그가 필요하며, 벡터 유사도 순으로 정렬하는 기능은 연결되어 있지 않습니다.

## 주요 API

| 기능 | 메서드와 경로 | 동작 |
| --- | --- | --- |
| [인증](app/api/auth.py) | `POST /api/auth/login` | 로그인 및 토큰 발급 |
| [거점](app/api/locations.py) | `PUT /api/locations/my` | 내 활동 거점 수정 |
| [공고](app/api/jobs.py) | `POST /api/jobs` | 구인 공고 등록 |
| [일자리 검색](app/api/search.py) | `GET /api/search/jobs?range_m=3000` | 내 거점 중 한 곳에서 3km 이내인 모집 공고 조회 |
| [시니어 검색](app/api/search.py) | `GET /api/search/seniors/{post_id}` | 공고 주변에서 활동하는 시니어 조회 |
| [지원·제안](app/api/matches.py) | `POST /api/matches/apply` · `POST /api/matches/propose` | 매칭 요청 생성 |
| [신고](app/api/report.py) | `POST /api/reports` | 사용자 신고 접수 |

전체 요청 형식과 응답 예시는 서버를 실행한 뒤 [Swagger UI](http://127.0.0.1:8000/docs)에서 확인할 수 있습니다. 기존 클라이언트와의 호환을 위해 추천 경로는 `/api/recommand` 표기를 유지합니다.

## 저장소 구조

```text
app/
├── main.py              FastAPI 앱과 라우터 등록
├── api/                 요청을 받고 응답을 돌려주는 라우터
├── services/            매칭, 탈퇴, 태그 규칙
├── core/                설정, DB 연결, 토큰, 태그 목록
├── db/cleanup.py        공고와 매칭을 연결된 데이터까지 삭제
├── models.py            SQLAlchemy 테이블과 관계
├── schemas.py           Pydantic 요청·응답 모델
└── utils/               태그 추출과 문장 임베딩
migrations/              DB 변경 기록 (Alembic)
tests/                   실제 PostgreSQL에서 실행하는 API 테스트
benchmarks/              반경 검색 검증 코드, 측정 기록과 실행 계획
mock_frontend/           API 호출용 Dart 예제
```

## 로컬 실행

> [!IMPORTANT]
> 세모톤 시연용으로 인증번호 검증을 단순화한 버전입니다. 로컬 테스트에는 가상 데이터를 사용하고 공개 서비스에 배포하기 전에 인증 절차를 교체하세요.

**1. 환경 준비**

Python 3.12와 PostGIS·pgvector 확장을 설치할 수 있는 PostgreSQL을 준비합니다. 아래 명령은 저장소 루트에서 실행합니다.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

태그 추출과 임베딩까지 쓰려면 `requirements-app.txt`도 설치합니다. PowerShell에서는 가상환경 활성화에 `.\.venv\Scripts\Activate.ps1`, 파일 복사에 `Copy-Item .env.example .env`를 사용합니다.

**2. DB와 환경변수 설정**

빈 개발용 DB를 만들고 [환경변수 예시](.env.example)를 참고해 `.env`를 채웁니다. 아래 명령이 `postgis`와 `vector` 확장 및 테이블을 만듭니다. 실행 계정에 확장 생성 권한이 없다면 DB 관리자가 미리 활성화해야 합니다.

| 변수 | 설정 |
| --- | --- |
| `DATABASE_URL` | 개발용 PostgreSQL 연결 주소 |
| `SECRET_KEY` | 로컬 전용 임의 비밀키. `python -c "import secrets; print(secrets.token_hex(32))"`로 생성 |
| `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | 토큰 알고리즘과 만료 시간. 비우지 말고 예시 값을 그대로 써도 됩니다. |
| `GEMINI_API_KEY`, `USE_MOCK_AI` | 선택. Gemini 키와 시연용 태그 사용 여부 |
| `HUGGINGFACE_TOKEN` | 선택. 모델을 내려받을 때 쓸 Hugging Face 토큰 |

```bash
alembic upgrade head
```

예전 버전의 서버가 테이블을 만든 DB라면 `alembic stamp 0001`을 한 번 실행한 뒤 `alembic upgrade head`를 실행합니다. 운영 DB는 먼저 백업하세요. 중복 매칭이 있으면 지우지 않고 멈추므로 정리한 뒤 다시 실행합니다.

**3. 서버 시작**

```bash
python -m uvicorn app.main:app --reload
```

[API 문서](http://127.0.0.1:8000/docs)에서 확인합니다. AI 라이브러리를 설치했다면 첫 가입이나 공고 등록 때 `jhgan/ko-sbert-sts` 모델을 내려받아 시간이 걸립니다.

**4. 테스트**

먼저 `python -m pip install -r requirements-dev.txt`로 테스트 도구를 설치합니다. 이름이 `_test`로 끝나는 빈 DB를 만들고 실행합니다. 테이블을 지우고 다시 만들며 테스트마다 데이터를 비우므로 다른 데이터가 있는 DB는 사용하지 마세요. AI 모델과 API 키는 필요하지 않습니다.

```bash
createdb seenear_test
export TEST_DATABASE_URL='postgresql+psycopg2://localhost:5432/seenear_test'
python -m pytest
ruff check .
```

PR을 올리면 GitHub Actions가 같은 테스트와 코드 검사를 실행하고, 비밀값(gitleaks), 라이브러리 취약점(pip-audit), 코드 취약점(CodeQL)을 확인합니다.

## 업데이트

**2026.12 · 구조 정리**: 매칭 규칙을 라우터에서 분리하고 DB 변경을 Alembic으로 관리합니다. AI 라이브러리와 키 없이도 서버가 실행됩니다.

**2026.12 · 매칭 권한과 중복 처리 수정**: 관계없는 사용자가 매칭을 수락하거나 완료할 수 있던 문제와 동시에 지원하면 중복 저장되던 문제를 [테스트](tests/test_matches.py)로 재현하고 고쳤습니다.

**2026.12 · 반경 검색 개선** — 대회 이후 Codex와 함께 거리 계산을 PostGIS로 옮겼습니다. 로컬 합성 공고 10만 건에서 반경 15km 검색 함수의 7회 중앙값은 **3,553.6ms → 49.4ms**였고 공고 ID 1,450개가 일치했습니다. [실험 설계 및 결과](benchmarks/README.md)

## 팀과 역할

| 역할 | 성함 | 주요 업무 및 기술적 기여 |
| :--- | :--- | :--- |
| **Backend / Infra** | **손수민** | **백엔드 아키텍처 설계 및 API 총괄**, AWS RDS/EC2 인프라 구축, Gemini/Embedding 파이프라인 통합 및 DB 스키마 설계 |
| **AI Engineer** | **송동현** | 시니어 역량-일감 간 **벡터 임베딩 최적화**, 고차원 데이터의 유사도 알고리즘 튜닝 |
| **AI Engineer** | **황정빈** | **Gemini 프롬프트 엔지니어링**, 비정형 데이터 정형화 로직 및 매칭 스코어링 시스템 개발 |
| **Frontend** | **최웅철** | **Flutter 앱 메인 아키텍처**, 역할별(시니어/주민) API 연동 및 복잡한 회원가입/공고 상태 관리 |
| **Frontend** | **김현수** | **Leaflet 기반 위치 시각화**, 실시간 지오펜싱 UI 구현 및 지도 기반 일감 탐색 로직 개발 |
| **UI/UX Design** | **최수현** | 시니어 사용자 중심의 **High-Contrast 인터페이스** 및 지도 시각화 디자인 시스템 구축 |
| **Project Manager** | **홍지욱** | **비즈니스 모델(BM) 수립**, 지역 복지관 파트너십 전략 기획 및 서비스 철학 정의 |

## 라이선스

[MIT License](LICENSE)
