from fastapi import HTTPException

from app.core.tag_catalog import TAGS_DATA
from app.utils import ai_tags

MAIN_TAG = {sub: category["main"] for category in TAGS_DATA for sub in category["sub"]}


# 순서를 지키면서 중복을 없앤다.
def main_tags_of(sub_tags: list[str]) -> list[str]:
    return list(dict.fromkeys(MAIN_TAG[tag] for tag in sub_tags if tag in MAIN_TAG))


def recommend(prompt: str, text: str) -> dict:
    sub_tags = ai_tags.extract_tags(prompt, text)
    return {"recommended_main_tags": main_tags_of(sub_tags), "recommended_sub_tags": sub_tags}


def resolve(selected: list[str], prompt: str, text: str | None) -> tuple[list[str], list[str]]:
    """사용자가 고른 태그를 쓰고, 없으면 글에서 뽑는다. (대분류, 세부 태그)를 돌려준다."""
    raw = selected or ai_tags.extract_tags(prompt, text)
    sub_tags = list(dict.fromkeys(tag.strip() for tag in raw))
    main_tags = main_tags_of(sub_tags)
    if not main_tags:
        raise HTTPException(
            status_code=400, detail="내용을 더 자세히 적어주시거나 관심 태그를 선택해주세요."
        )
    return main_tags, sub_tags
