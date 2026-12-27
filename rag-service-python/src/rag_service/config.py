from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables (and an optional .env file)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_url: str = "postgresql://rag:rag@localhost:5433/rag"
    ollama_base_url: str = "http://localhost:11434"
    ollama_embedding_model: str = "nomic-embed-text"
    ollama_chat_model: str = "qwen3:1.7b"
    ollama_embedding_timeout: float = 300.0
    ollama_chat_timeout: float = 300.0
    ollama_chat_think: bool = False
    embedding_dimensions: int = 768
    default_top_k: int = 5

    @property
    def sqlalchemy_database_url(self) -> str:
        """SQLAlchemy URL for the psycopg 3 driver, used by Alembic."""
        if self.db_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + self.db_url.removeprefix("postgresql://")
        return self.db_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
