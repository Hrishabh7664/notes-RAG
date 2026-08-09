from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "sqlite:///./study_materials.db"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    storage_dir: Path = Path("./data")
    chunk_size: int = 1800
    chunk_overlap: int = 250
    max_workers: int = 2
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    def prepare(self):
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        for name in ("uploads", "cache", "output"):
            (self.storage_dir / name).mkdir(exist_ok=True)


settings = Settings()
settings.prepare()
