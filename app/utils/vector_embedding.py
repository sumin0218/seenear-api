import logging
from functools import lru_cache
from threading import Lock

from app.core.config import settings

logger = logging.getLogger(__name__)

# 768차원 벡터를 만드는 한국어 문장 모델
MODEL_NAME = "jhgan/ko-sbert-sts"
_lock = Lock()


@lru_cache(maxsize=1)
def _load_model():
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(MODEL_NAME, token=settings.huggingface_token or None)
    except Exception as error:
        # 실패도 기억해 요청마다 다시 내려받지 않는다. 다시 시도하려면 서버를 재시작한다.
        logger.warning("임베딩 모델을 불러오지 못해 벡터 없이 저장합니다: %s", type(error).__name__)
        return None


def get_embedding(text: str | None) -> list[float] | None:
    """문장을 벡터로 바꾼다. 내용이 없거나 모델을 쓸 수 없으면 None을 돌려준다."""
    if not text:
        return None
    # 처음 요청이 동시에 와도 모델을 한 번만 불러온다.
    with _lock:
        model = _load_model()
    return model.encode(text).tolist() if model else None
