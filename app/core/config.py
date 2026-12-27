from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경변수와 .env를 한곳에서 읽는다. 필수 값이 없으면 서버가 켜지기 전에 알려 준다."""

    # 오류 메시지에 입력값을 넣지 않아 비밀번호와 키가 로그에 남지 않게 한다.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: str = Field(min_length=1)
    secret_key: str = Field(min_length=1)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # AI 설정은 선택이다. 없으면 태그 추천과 임베딩만 꺼지고 나머지 기능은 동작한다.
    gemini_api_key: str = ""
    huggingface_token: str = ""
    use_mock_ai: bool = False


settings = Settings()
