import os
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="GENEVAULT_",
        extra="ignore",
    )

    ZAI_API_KEY: str = ""
    ZAI_BASE_URL: str = "https://api.z.ai/api/coding/paas/v4"
    SECRET_KEY: str = "change-this-to-a-random-64-char-string-before-production-use!!"
    DB_PATH: str = "data/db/app.db"
    CLINVAR_DB_PATH: str = "data/db/clinvar.db"
    UPLOAD_DIR: str = "uploads"
    ADMIN_EMAIL: str = "admin@genevault.local"
    AUTH_ENABLED: bool = False  # Set True to require login/invites
    HOST: str = "0.0.0.0"
    PORT: int = 19847

    @field_validator("ZAI_API_KEY", mode="before")
    @classmethod
    def resolve_zai_key(cls, v: str) -> str:
        # Allow ZAI_API_KEY without the GENEVAULT_ prefix
        if not v:
            return os.environ.get("ZAI_API_KEY", "")
        return v

    @field_validator("ZAI_BASE_URL", mode="before")
    @classmethod
    def resolve_zai_url(cls, v: str) -> str:
        if not v:
            return os.environ.get("ZAI_BASE_URL", os.environ.get("ZAI_ENDPOINT", "https://api.z.ai/api/coding/paas/v4"))
        return v

    @property
    def BASE_DIR(self) -> Path:
        return Path(__file__).resolve().parent.parent

    @property
    def db_url(self) -> str:
        db_path = self.BASE_DIR / self.DB_PATH
        return f"sqlite+aiosqlite:///{db_path}"

    @property
    def clinvar_db_url(self) -> str:
        db_path = self.BASE_DIR / self.CLINVAR_DB_PATH
        return f"sqlite:///{db_path}"

    @property
    def clinvar_db_path(self) -> Path:
        return self.BASE_DIR / self.CLINVAR_DB_PATH

    @property
    def upload_path(self) -> Path:
        return self.BASE_DIR / self.UPLOAD_DIR


settings = Settings()
