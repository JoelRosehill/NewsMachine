from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from tzlocal import get_localzone_name


def _project_root() -> Path:
    override = os.environ.get("NM_ROOT")
    if override:
        return Path(override).resolve()
    # newsmachine/core/config.py -> core -> newsmachine -> backend -> project root
    return Path(__file__).resolve().parents[3]


ROOT = _project_root()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    root: Path = ROOT

    host: str = Field("0.0.0.0", alias="NM_HOST")
    port: int = Field(8740, alias="NM_PORT")
    secure_cookies: Literal["auto", "true", "false"] = Field("auto", alias="NM_SECURE_COOKIES")
    timezone: str = Field("", alias="NM_TIMEZONE")

    lead_minutes: int = Field(30, ge=0, le=24 * 60, alias="NM_LEAD_MINUTES")
    catchup_hours: float = Field(6, ge=0, alias="NM_CATCHUP_HOURS")
    max_concurrent_runs: int = Field(2, ge=1, alias="NM_MAX_CONCURRENT_RUNS")
    max_run_attempts: int = Field(3, ge=1, alias="NM_MAX_RUN_ATTEMPTS")
    scheduler_tick_seconds: float = Field(15, gt=0, alias="NM_SCHEDULER_TICK_SECONDS")

    deepseek_api_key: str = Field("", alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field("https://api.deepseek.com", alias="DEEPSEEK_BASE_URL")
    deepseek_model: str = Field("deepseek-flash", alias="DEEPSEEK_MODEL")
    deepseek_reasoning_effort: str = Field("max", alias="DEEPSEEK_REASONING_EFFORT")

    data_dir_override: Path | None = Field(None, alias="NM_DATA_DIR")

    @property
    def data_dir(self) -> Path:
        return self.data_dir_override or self.root / "data"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'newsmachine.db').as_posix()}"

    @property
    def access_code_file(self) -> Path:
        return self.root / "access-code.txt"

    @property
    def default_timezone(self) -> str:
        return self.timezone or get_localzone_name() or "UTC"


@lru_cache
def get_settings() -> Settings:
    return Settings()
