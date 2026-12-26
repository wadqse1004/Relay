import socket
import uuid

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

    # Day 27: Redis & Distributed Presence / Socket.IO
    presence_store_backend: str = "inmemory"  # inmemory | redis
    socketio_manager_backend: str = "inmemory"  # inmemory | redis
    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_key_prefix: str = "relay"
    redis_socketio_channel: str = "relay:socketio"
    redis_connect_timeout_seconds: float = 2.0
    redis_socket_timeout_seconds: float = 2.0

    presence_session_ttl_seconds: int = 45
    presence_heartbeat_interval_seconds: int = 15
    presence_sweep_interval_seconds: int = 10
    instance_id: str = ""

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

    @property
    def resolved_instance_id(self) -> str:
        if self.instance_id and self.instance_id.strip():
            return self.instance_id.strip()
        return _DEFAULT_PROCESS_INSTANCE_ID

    @property
    def is_redis_presence_enabled(self) -> bool:
        return self.presence_store_backend.strip().lower() == "redis"

    @property
    def is_redis_socketio_enabled(self) -> bool:
        return self.socketio_manager_backend.strip().lower() == "redis"

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        if self.app_env.strip().lower() == "production":
            key = self.jwt_secret_key.strip()
            if len(key) < 32 or key.lower() in INSECURE_SECRET_PLACEHOLDERS:
                raise ValueError(
                    "운영 환경(APP_ENV=production)에서는 32자 이상의 안전한 JWT_SECRET_KEY를 설정해야 합니다."
                )

        if self.presence_store_backend.strip().lower() not in {"inmemory", "redis"}:
            raise ValueError(
                "PRESENCE_STORE_BACKEND는 'inmemory' 또는 'redis'여야 합니다."
            )
        if self.socketio_manager_backend.strip().lower() not in {"inmemory", "redis"}:
            raise ValueError(
                "SOCKETIO_MANAGER_BACKEND는 'inmemory' 또는 'redis'여야 합니다."
            )
        return self


_DEFAULT_PROCESS_INSTANCE_ID = f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"

settings = Settings()
