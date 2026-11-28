"""Application settings loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DocIntel"
    app_env: str = "development"
    debug: bool = True
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    upload_dir: str = "uploads"
    max_upload_mb: int = 50

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    database_url: str = ""

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048

    embedding_provider: str = "bedrock"
    embedding_model: str = "amazon.titan-embed-text-v2:0"
    embedding_api_key: str = ""
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_dimension: int = 1024
    embedding_region: str = "us-east-1"

    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    ocr_default_language: str = "en-IN"
    ocr_min_chars_per_page: int = 40

    tesseract_cmd: str = ""
    tesseract_lang: str = "eng+hin"

    retrieval_top_k: int = 12
    rerank_top_k: int = 5
    max_agent_retries: int = 1
    agent_max_steps: int = 8
    agentic_rag: bool = True
    fact_llm_discovery: bool = True
    llm_plain_summaries: bool = True
    chunk_parent_max_chars: int = 3500
    chunk_child_max_chars: int = 1200
    chunk_child_overlap: int = 120

    clause_categories: str = (
        "termination,confidentiality,liability,indemnification,payment,"
        "intellectual_property,data_protection,security,warranty,acceptance,"
        "support,renewal,suspension,dispute_resolution,governing_law,"
        "force_majeure,notices,obligations,other"
    )

    @field_validator("embedding_provider")
    @classmethod
    def _normalize_provider(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def clause_category_list(self) -> List[str]:
        return [c.strip().lower() for c in self.clause_categories.split(",") if c.strip()]

    @property
    def upload_path(self) -> Path:
        path = ROOT_DIR / self.upload_dir
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def supabase_key(self) -> str:
        return self.supabase_service_role_key or self.supabase_anon_key

    def has_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    def has_database(self) -> bool:
        return bool(self.database_url) and "YOUR_PASSWORD" not in self.database_url

    def has_llm(self) -> bool:
        return bool(self.llm_api_key) and self.llm_api_key != "your_llm_api_key"

    def has_sarvam(self) -> bool:
        return bool(self.sarvam_api_key) and self.sarvam_api_key != "your_sarvam_api_key"


@lru_cache
def get_settings() -> Settings:
    return Settings()
