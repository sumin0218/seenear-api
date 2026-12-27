"""AI가 있을 때와 없을 때의 동작. 실제 모델과 API는 부르지 않는다."""

import builtins
from types import SimpleNamespace
from uuid import UUID

import pytest
from conftest import senior_body

from app import models
from app.core.config import settings
from app.core.tag_catalog import SUB_TAGS
from app.utils import ai_tags, vector_embedding

load_model = vector_embedding._load_model


def signup(api, **changes):
    body = senior_body(phone_number="010-9999-0001", **changes)
    return api.call("POST", "/api/auth/signup/senior", **body)


def answer(monkeypatch, text):
    """Gemini가 돌려준 답을 정한다."""
    models_api = SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text=text))
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(ai_tags, "_client", lambda: SimpleNamespace(models=models_api))


# --- AI가 없을 때 ---


def test_태그를_고르면_AI_없이_가입하고_공고를_올린다(api, db):
    res = signup(api)
    assert res.status_code == 200, res.text
    assert "embedding" not in res.json()
    assert db.get(models.SeniorProfile, UUID(res.json()["user_id"])).embedding is None
    assert api.job(api.requester()).status_code == 200


def test_소개글이_없어도_태그를_고르면_가입한다(api):
    assert signup(api, bio_summary=None).status_code == 200


def test_AI가_없고_태그도_없으면_태그를_골라_달라고_한다(api):
    assert signup(api, sub_tags=[]).status_code == 400
    assert api.job(api.requester(), sub_tags=[]).status_code == 400


def test_모델_라이브러리가_없으면_벡터_없이_동작한다(monkeypatch):
    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "sentence_transformers":
            raise ImportError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    monkeypatch.setattr(vector_embedding, "_load_model", load_model)
    load_model.cache_clear()
    try:
        assert vector_embedding.get_embedding("요리") is None
    finally:
        load_model.cache_clear()


# --- AI가 있을 때 ---


def test_소개글과_공고_내용에서_태그를_뽑는다(api, monkeypatch):
    answer(monkeypatch, '```json\n{"tags": ["#밑반찬", "#말벗", "#없는태그"]}\n```')

    for res in (signup(api, sub_tags=[]), api.job(api.requester(), sub_tags=[])):
        assert res.status_code == 200, res.text
        assert res.json()["sub_tags"] == ["#밑반찬", "#말벗"]
        assert res.json()["main_tags"] == ["가사 및 환경 관리", "동행 및 돌봄"]


@pytest.mark.parametrize("text", ["죄송합니다", None, "[]"])
def test_AI가_이상한_답을_해도_엉뚱한_태그를_넣지_않는다(api, monkeypatch, text):
    answer(monkeypatch, text)
    res = api.call("POST", "/api/auth/recommend-tags", content="요리를 좋아합니다.")
    assert res.json() == {"recommended_main_tags": [], "recommended_sub_tags": []}


def test_만든_벡터를_저장한다(api, db, monkeypatch):
    model = SimpleNamespace(encode=lambda text: SimpleNamespace(tolist=lambda: [0.5] * 768))
    monkeypatch.setattr(vector_embedding, "_load_model", lambda: model)

    res = signup(api)

    assert res.status_code == 200, res.text
    saved = db.get(models.SeniorProfile, UUID(res.json()["user_id"])).embedding
    assert list(saved) == [0.5] * 768


def test_시연용_태그는_모두_실제_태그다(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_ai", True)
    for text in ("요리", "강아지", "그 외"):
        tags = ai_tags.extract_tags(ai_tags.SENIOR_PROMPT, text)
        assert tags and set(tags) <= set(SUB_TAGS)
