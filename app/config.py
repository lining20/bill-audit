"""应用配置：从项目根目录 .env 读取，敏感信息不落代码。"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = ""
    postgres_db: str = "bill_audit"

    studio_model_key: str = ""
    studio_model_url: str = "https://api.deepseek.com"
    studio_model: str = "deepseek-flash"

    fixture_mode: bool = False

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def model_config_masked(self) -> dict:
        key = self.studio_model_key
        masked = f"{key[:3]}****" if len(key) > 12 else ("未配置" if not key else "****")
        return {
            "base_url": self.studio_model_url,
            "model": self.studio_model,
            "api_key": masked,
            "fixture_mode": self.fixture_mode,
        }


settings = Settings()
