from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


INSECURE_SECRET_PLACEHOLDERS = frozenset(
    {
        "secret",
        "changeme",
        "change-me",
        "change_me",
        "your-secret-key",
        "dev-secret",
        "super-secret",
        "relay-secret",
    }
)


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    socketio_ping_interval: int = 10
    socketio_ping_timeout: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [
            origin.strip().rstrip("/")
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]
        return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.app_env.strip().lower() == "production":
            key = self.jwt_secret_key.strip()
            if len(key) < 32 or key.lower() in INSECURE_SECRET_PLACEHOLDERS:
                raise ValueError(
                    "운영 환경(APP_ENV=production)에서는 32자 이상의 안전한 JWT_SECRET_KEY를 설정해야 합니다."
                )
        return self


settings = Settings()
