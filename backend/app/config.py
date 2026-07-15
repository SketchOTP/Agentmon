from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class EmbeddingProviderConfig(BaseModel):
    type: str = "lmstudio_openai_compatible"
    name: str = "local_lmstudio_embeddings"
    base_url: str = "http://localhost:1234/v1"
    api_key_literal: str = "not-needed"
    model: str = "text-embedding-nomic-embed-text-v1.5"
    endpoint: str = "/embeddings"


class RouterBotConfig(BaseModel):
    """External RouterBot OpenAI-compatible gateway (D-097)."""

    base_url: str = "https://atlas-2.tail1a5964.ts.net:10000/v1"
    api_key_env: str = "AGENTMON_ROUTERBOT_API_KEY"
    api_key_literal: str = "routerbot"
    health_path: str = "/health"
    models_path: str = "/v1/models"
    timeout_seconds: int = 120
    fallback_route: str = "fallback"
    baseline_route: str = "review"
    named_routes: tuple[str, ...] = ("review", "cheap", "research", "fallback")
    max_additional_candidates: int = 4


class LmStudioFailsafeConfig(BaseModel):
    """Final local fail-safe when RouterBot is unavailable (D-097)."""

    base_url: str = "http://localhost:1234/v1"
    default_model: str = "local-model"
    max_context_tokens: int = 8192
    max_output_tokens: int = 2048


class ProviderRoleAssignments(BaseModel):
    main_agent: str | None = None
    task_evaluator: str | None = None
    truth_auditor: str | None = None
    research_agent: str | None = None
    embedding_provider: str | None = "local_lmstudio_embeddings"


class ProviderConfigSchema(BaseModel):
    """Configuration schema for LLM providers — not required to be functional in Phase 0."""

    provider_type: str
    name: str
    base_url: str
    api_key_secret_ref: str = ""
    default_model: str = ""
    structured_output_mode: str = "json_prompt_validate_retry"
    timeout_seconds: int = 120
    max_retries: int = 2
    is_active: bool = False


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTMON_", env_nested_delimiter="__")

    data_dir: Path = Field(default=Path("data"))
    sqlite_filename: str = "agentmon.sqlite"
    kuzu_filename: str = "kuzu_brain"
    environment: str = "development"
    post_battle_learning_enabled: bool = True
    mastery_xp_reward: int = 100
    embedding_provider: EmbeddingProviderConfig = Field(default_factory=EmbeddingProviderConfig)
    provider_roles: ProviderRoleAssignments = Field(default_factory=ProviderRoleAssignments)
    routerbot: RouterBotConfig = Field(default_factory=RouterBotConfig)
    lm_studio_failsafe: LmStudioFailsafeConfig = Field(default_factory=LmStudioFailsafeConfig)

    @property
    def sqlite_path(self) -> Path:
        return self.data_dir / self.sqlite_filename

    @property
    def kuzu_path(self) -> Path:
        return self.data_dir / self.kuzu_filename

    def ensure_data_dir(self) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir


def load_yaml_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Config file must be a mapping: {path}")
    return data


def load_app_config(config_path: Path | None = None) -> AppConfig:
    path = config_path or Path("config.yaml")
    overrides = load_yaml_config(path)
    return AppConfig(**overrides)
