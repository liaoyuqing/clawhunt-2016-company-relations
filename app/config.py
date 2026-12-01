"""运行期配置：一律从环境变量读取，仓库内不保存任何口令。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

REQUIRED_KEYS = ("DATABASE_URL", "APP_AUTH_SIGNING_KEY", "INTERNAL_SERVICE_TOKEN")


class ConfigError(RuntimeError):
    """缺少必需的环境变量。"""


@dataclass(frozen=True)
class Settings:
    database_url: str
    auth_signing_key: str
    internal_service_token: str
    token_ttl_seconds: int = 3600

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        missing = [key for key in REQUIRED_KEYS if not source.get(key)]
        if missing:
            raise ConfigError("missing environment variables: " + ", ".join(missing))
        return cls(
            database_url=source["DATABASE_URL"],
            auth_signing_key=source["APP_AUTH_SIGNING_KEY"],
            internal_service_token=source["INTERNAL_SERVICE_TOKEN"],
            token_ttl_seconds=int(source.get("APP_TOKEN_TTL_SECONDS", "3600")),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
