from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "InsightPilot"
    app_env: str = "development"
    cors_origins: str = "http://localhost:5173"

    duckdb_path: str = "data/warehouse/insightpilot.duckdb"
    raw_data_dir: str = "data/raw"
    max_upload_mb: int = 100

    # Gemini configuration
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        extra="ignore",
        case_sensitive=False
    )

    @property
    def warehouse_path(self) -> Path:
        p = Path(self.duckdb_path)
        return p if p.is_absolute() else (ROOT / p).resolve()

    @property
    def raw_path(self) -> Path:
        p = Path(self.raw_data_dir)
        return p if p.is_absolute() else (ROOT / p).resolve()


settings = Settings()