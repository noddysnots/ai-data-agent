"""
Application configuration via environment and defaults.
"""

import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Load .env into os.environ so non-prefixed keys (GOOGLE_API_KEY) are available
_env_file = Path(__file__).resolve().parent.parent / ".env"
if _env_file.exists():
    load_dotenv(_env_file, override=False)


class Settings(BaseSettings):
    """Configuration for the data agent."""

    # Paths (relative to project root)
    project_root: Path = Path(__file__).resolve().parent.parent
    data_dir: Path = Path("data")
    raw_data_dir: Path = Path("data/raw")
    processed_data_dir: Path = Path("data/processed")
    db_path: Path = Path("data/processed/data.duckdb")

    # Dask
    chunk_size: int = 100_000
    blocksize: Optional[str] = None  # e.g. "64MB"

    # DuckDB
    duckdb_memory_limit: str = "4GB"

    # LLM provider: "gemini" or "openai"
    llm_provider: str = "gemini"

    # Google Gemini
    google_api_key: Optional[str] = None
    gemini_model: str = "gemini-2.5-flash-lite"
    gemini_fallback_models: str = "gemini-2.0-flash,gemini-2.5-flash,gemini-3-flash-preview"

    # OpenAI (fallback)
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"

    # Shared LLM settings
    llm_temperature: float = 0.0

    # Insight engine
    outlier_z_threshold: float = 3.0
    kmeans_max_clusters: int = 10
    kmeans_default_n: int = 5

    class Config:
        env_prefix = "DATA_AGENT_"
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Also accept GOOGLE_API_KEY without prefix (standard convention)
        if not self.google_api_key:
            self.google_api_key = os.environ.get("GOOGLE_API_KEY")
        # Also accept OPENAI_API_KEY without prefix
        if not self.openai_api_key:
            self.openai_api_key = os.environ.get("OPENAI_API_KEY")

    @property
    def data_path(self) -> Path:
        return self.project_root / self.data_dir

    @property
    def raw_path(self) -> Path:
        return self.project_root / self.raw_data_dir

    @property
    def processed_path(self) -> Path:
        return self.project_root / self.processed_data_dir

    @property
    def db_file(self) -> Path:
        return self.project_root / self.db_path


settings = Settings()
