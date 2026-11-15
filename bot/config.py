"""Settings from environment variables (or a local .env file)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    bot_token: str
    database_url: str
    access_code: str  # staff type this once to get in
    owner_ids: str = ""  # Telegram ids of owners, comma separated; they need no code
    shop_name: str = "Puma"
    undo_window_minutes: int = 15
    seed_file: str = "data/sklad.xlsx"  # imported once, only while the database is empty
    seed_on_empty: bool = True
    result_style: str = "text"  # image: cards like a picture; text: plain message
    log_level: str = "INFO"

    @property
    def owners(self) -> set[int]:
        return {int(p) for p in self.owner_ids.replace(";", ",").split(",") if p.strip().isdigit()}

    @property
    def async_database_url(self) -> str:
        """Railway gives postgresql://...; SQLAlchemy's async engine needs the asyncpg driver."""
        url = self.database_url.strip()
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+asyncpg://" + url[len(prefix) :]
        return url
