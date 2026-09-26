"""Configuration settings for Lumen Study."""
import logging
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application configuration with environment variable support and sane defaults."""
    database_url: str = "sqlite:///./study_materials.db"
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 1800
    chunk_overlap: int = 250
    rag_top_k: int = 6
    data_dir: Path = Path("./data")
    output_dir: Path = Path("./data/output")
    max_workers: int = 2

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def ollama_base_url(self) -> str:
        """Alias for ollama_host for backwards compatibility."""
        return self.ollama_host

    @property
    def storage_dir(self) -> Path:
        """Alias for data_dir for backwards compatibility."""
        return self.data_dir

    def prepare(self) -> None:
        """Ensure necessary local storage directories exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        for name in ("uploads", "cache", "output"):
            (self.data_dir / name).mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.prepare()

# Module-level uppercase exports matching requirements
OLLAMA_HOST = settings.ollama_host
OLLAMA_MODEL = settings.ollama_model
EMBEDDING_MODEL = settings.embedding_model
CHUNK_SIZE = settings.chunk_size
CHUNK_OVERLAP = settings.chunk_overlap
RAG_TOP_K = settings.rag_top_k
DATABASE_URL = settings.database_url
DATA_DIR = settings.data_dir
OUTPUT_DIR = settings.output_dir
MAX_WORKERS = settings.max_workers
