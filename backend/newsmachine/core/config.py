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
    # Public HTTPS address (e.g. https://news.1-2-3-4.sslip.io). Shown in the app and used for push contact info.
    public_url: str = Field("", alias="NM_PUBLIC_URL")

    lead_minutes: int = Field(30, ge=0, le=24 * 60, alias="NM_LEAD_MINUTES")
    catchup_hours: float = Field(6, ge=0, alias="NM_CATCHUP_HOURS")
    max_concurrent_runs: int = Field(2, ge=1, alias="NM_MAX_CONCURRENT_RUNS")
    max_run_attempts: int = Field(3, ge=1, alias="NM_MAX_RUN_ATTEMPTS")
    scheduler_tick_seconds: float = Field(15, gt=0, alias="NM_SCHEDULER_TICK_SECONDS")

    deepseek_api_key: str = Field("", alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field("https://api.deepseek.com", alias="DEEPSEEK_BASE_URL")
    deepseek_model: str = Field("deepseek-flash", alias="DEEPSEEK_MODEL")
    deepseek_reasoning_effort: str = Field("max", alias="DEEPSEEK_REASONING_EFFORT")
    # Parallel DeepSeek requests when translating a report (into Latvian, for devices set to LV).
    translate_concurrency: int = Field(10, ge=1, le=32, alias="NM_TRANSLATE_CONCURRENCY")

    tor_path_override: Path | None = Field(None, alias="NM_TOR_PATH")
    # Our own ports, clear of a system Tor (9050) or Tor Browser (9150).
    tor_base_port: int = Field(9350, alias="NM_TOR_BASE_PORT")

    # Research depth. Coverage targets the discovery stage must reach before moving on.
    target_countries: int = Field(15, ge=1, alias="NM_TARGET_COUNTRIES")
    target_outlets: int = Field(40, ge=1, alias="NM_TARGET_OUTLETS")
    max_stories: int = Field(8, ge=1, alias="NM_MAX_STORIES")
    sources_per_story: int = Field(8, ge=2, alias="NM_SOURCES_PER_STORY")
    # Safety cap per agent stage so a confused model can't loop forever.
    max_tool_rounds: int = Field(60, ge=5, alias="NM_MAX_TOOL_ROUNDS")

    data_dir_override: Path | None = Field(None, alias="NM_DATA_DIR")

    # Housekeeping: daily database backups kept, and how long raw research material (candidate headlines,
    # full article text) is kept after a run. Reports, citations and story memory are kept for good.
    backup_keep: int = Field(14, ge=1, alias="NM_BACKUP_KEEP")
    retain_raw_days: int = Field(30, ge=1, alias="NM_RETAIN_RAW_DAYS")
    log_to_file: bool = Field(True, alias="NM_LOG_TO_FILE")  # data/logs/newsmachine.log, rotated

    @property
    def tor_path(self) -> Path:
        return self.tor_path_override or self.root / "ops" / "tor" / "bundle" / "tor" / "tor.exe"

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
