import json
import logging
from functools import lru_cache

from app.core.config import settings
from app.core.tag_catalog import SUB_TAGS

logger = logging.getLogger(__name__)

SENIOR_PROMPT = """
시니어 인력 매칭 전문가로서 아래 자기소개를 분석해.
[태그 후보]: {tags}
반드시 후보 중 관련도가 매우 높은 태그들을 골라 JSON 형식으로 답해: {{"tags": ["#태그1", "#태그2"]}}
[자기소개]: {text}
"""

JOB_PROMPT = """
[태그 후보]: {tags}
구인 공고 분류기야. 아래 내용을 읽고
반드시 후보 중 관련 있는 태그를 최대 10개 골라 JSON 형식으로 답해: {{"tags": ["#태그1", "#태그2"]}}
[공고 내용]: {text}
"""


@lru_cache(maxsize=1)
def _client():
    from google.genai import Client

    return Client(api_key=settings.gemini_api_key)


# 시연에서 API 없이 쓰는 가짜 태그. USE_MOCK_AI=True일 때만 쓴다.
def _mock_tags(text: str) -> list[str]:
    if "요리" in text or "음식" in text:
        return ["#집밥제조", "#전통요리전수"]
    if "산책" in text or "강아지" in text:
        return ["#강아지산책", "#산책친구"]
    return SUB_TAGS[:2]


def extract_tags(prompt: str, text: str | None) -> list[str]:
    """글에 맞는 태그를 고른다. AI를 쓸 수 없으면 엉뚱한 태그 대신 빈 목록을 돌려준다."""
    if not text:
        return []
    if settings.use_mock_ai:
        return _mock_tags(text)
    if not settings.gemini_api_key:
        return []

    try:
        response = _client().models.generate_content(
            model="gemini-2.5-flash", contents=prompt.format(tags=", ".join(SUB_TAGS), text=text)
        )
        answer = response.text.replace("```json", "").replace("```", "").strip()
        return [tag for tag in json.loads(answer).get("tags", []) if tag in SUB_TAGS]
    except Exception as error:
        logger.warning("AI 태그 추출에 실패했습니다: %s", type(error).__name__)
        return []
