from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    alpaca_api_key: str = Field(default="", repr=False)
    alpaca_secret_key: str = Field(default="", repr=False)
    openai_api_key: str = Field(default="", repr=False)
    anthropic_api_key: str = Field(default="", repr=False)
    google_api_key: str = Field(default="", repr=False)
    alpaca_paper: bool = True
    db_path: Path = Path("swing_swarm.sqlite3")
    default_risk_cap: float = Field(default=25.0, gt=0)
    option_approval: Literal["none", "covered_calls", "long_options", "defined_risk_spreads"] = "none"


@lru_cache
def get_settings() -> Settings:
    return Settings()
