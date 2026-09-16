"""应用配置。生产 profile 缺 secret 或数据库地址即拒绝启动：骨架不携带可运行假生产。"""

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENVS = {"development", "test", "production"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str | None = None
    secret_key: str | None = None

    @field_validator("app_env")
    @classmethod
    def _env_must_be_known(cls, v: str) -> str:
        if v not in _ENVS:
            raise ValueError(f"app_env must be one of {sorted(_ENVS)}")
        return v

    @model_validator(mode="after")
    def _production_requires_runtime_config(self) -> "Settings":
        # 生产缺 secret / 数据库地址直接拒绝启动
        if self.app_env == "production":
            missing = [
                name
                for name, val in (
                    ("secret_key", self.secret_key),
                    ("database_url", self.database_url),
                )
                if not val
            ]
            if missing:
                raise ValueError(f"production requires: {', '.join(missing)}")
        return self
