"""Application settings. API keys are NOT stored here — LiteLLM reads them from
environment variables (OPENAI_API_KEY, ANTHROPIC_API_KEY, OPENROUTER_API_KEY,
OLLAMA_API_*, etc.) or from .env loaded at startup."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory
BACKEND_ROOT = Path(__file__).resolve().parent.parent
# repo root
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # SQLite database (relative paths resolve against backend/)
    db_path: str = "data/app.db"

    # Managed workspaces live under this directory (repo_root/workspaces by default)
    workspace_root: str = str(REPO_ROOT / "workspaces")

    # Server
    host: str = "127.0.0.1"
    port: int = 8000

    # Frontend origin for CORS
    frontend_origin: str = "http://localhost:3000"

    # LLM defaults
    default_model: str = "gpt-4o-mini"
    llm_timeout: float = 120.0
    llm_max_tokens: int = 4096

    # OpenCode CLI auth (passed to `opencode run` for the opencode backend).
    # Optional if OpenCode is already authenticated via `opencode auth login`.
    opencode_api_key: str | None = None

    # Optional override if the OpenCode service uses a custom fixed password.
    opencode_server_password: str | None = None

    # Agent behaviour
    max_supervisor_iterations: int = 20
    feed_message_window: int = 40  # how many recent messages agents see

    # Command execution
    command_timeout: float = 120.0
    command_output_cap: int = 40_000  # chars kept from command output


settings = Settings()


def resolve_db_path() -> Path:
    p = Path(settings.db_path)
    if not p.is_absolute():
        p = BACKEND_ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def resolve_workspace_root() -> Path:
    p = Path(settings.workspace_root)
    p.mkdir(parents=True, exist_ok=True)
    return p
