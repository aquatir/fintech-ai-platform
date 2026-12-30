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
    ollama_chat_model: str = "qwen3:0.6b"
    ollama_embedding_timeout: float = 300.0
    ollama_chat_timeout: float = 300.0
    ollama_chat_think: bool = False
    ollama_chat_num_ctx: int = 4096
    ollama_chat_num_predict: int = 512
    ollama_chat_temperature: float = 0.0
    embedding_dimensions: int = 768
    default_top_k: int = 5

    langfuse_enabled: bool = False
    langfuse_base_url: str = "http://localhost:3000"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_project_id: str = "rag-service-python"
    otel_service_name: str = "rag-service-python"

    @property
    def sqlalchemy_database_url(self) -> str:
        """SQLAlchemy URL for the psycopg 3 driver, used by Alembic."""
        if self.db_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + self.db_url.removeprefix("postgresql://")
        return self.db_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
