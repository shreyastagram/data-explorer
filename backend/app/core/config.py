"""All backend settings, from environment variables (12-factor). Defaults run the local Docker Compose stack."""
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["development", "production"] = "development"
    log_level: str = "INFO"
    log_format: Literal["text", "json"] = "text"
    cors_origins: str = ""  # comma-separated; empty = same-origin only (frontend proxies /api)

    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "admin"  # internal: stats, benchmarks
    clickhouse_password: SecretStr = SecretStr("admin")
    explorer_user: str = "explorer"  # read-only: every LLM-generated query
    explorer_password: SecretStr = SecretStr("explorer")

    # --- LLM provider -----------------------------------------------------------------------------
    # ollama: local Ollama native API. openai: any OpenAI-compatible Chat Completions API (hosted or local)
    # whose model supports tool calling. LLM_BASE_URL / LLM_MODEL override the Ollama defaults below.
    llm_provider: Literal["ollama", "openai"] = "ollama"
    llm_base_url: str | None = None  # e.g. https://api.groq.com/openai/v1
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None  # never logged or sent to the frontend
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    llm_timeout_s: float = 600  # per model call; covers the one-time model load on CPU (~60 is plenty for hosted APIs)
    llm_max_retries: int = 2  # on 429/5xx (hosted providers)
    llm_retry_max_wait_s: float = 20  # total backoff per call before giving up with llm_rate_limited
    llm_max_tokens_plan: int = 512  # output cap per planning call (a tool call is ~50-150 tokens)
    llm_max_tokens_summary: int = 400  # output cap for the 2-4 sentence summary

    max_rows: int = 1000
    max_execution_time_s: int = 10
    summary_rows: int = 30

    # agent loop limits
    agent_max_steps: int = 4  # model decisions (tool-call turns) per question
    agent_token_budget: int = 12000  # cumulative prompt tokens before the loop must finish
    agent_deadline_s: float = 900  # wall clock for the loop (first question on CPU includes the model load)
    agent_observation_rows: int = 10  # rows of each intermediate result shown to the model
    history_turns: int = 3  # earlier turns of the conversation given to the model for follow-ups
    plan_cache_enabled: bool = True  # false: always plan with the model (used by the evaluation)
    max_concurrent_asks: int = 4  # per backend process; more get HTTP 429 (protects the LLM quota)
    sse_ping_s: int = 15  # keep-alive comments so proxies don't cut long model calls

    sqlite_path: str = "./cache.sqlite3"
    sqs_endpoint_url: str | None = None
    sqs_queue_name: str = "trips-ingest"
    sqs_dlq_name: str = "trips-ingest-dlq"
    aws_region: str = "us-east-1"

    @property
    def llm_url(self) -> str:
        if self.llm_base_url:
            return self.llm_base_url
        return self.ollama_base_url if self.llm_provider == "ollama" else "https://api.openai.com/v1"

    @property
    def llm_model_name(self) -> str:
        return self.llm_model or self.ollama_model

    def startup_problems(self) -> list[str]:
        """Config that is fine for local development but not for production (where startup is refused)."""
        bad = [f"{name} is still the development default" for name, value, default in (
            ("CLICKHOUSE_PASSWORD", self.clickhouse_password, "admin"),
            ("EXPLORER_PASSWORD", self.explorer_password, "explorer")) if value.get_secret_value() == default]
        if self.llm_provider == "openai":
            if not self.llm_base_url:
                bad.append("LLM_PROVIDER=openai needs LLM_BASE_URL")
            if not self.llm_model:
                bad.append("LLM_PROVIDER=openai needs LLM_MODEL")
            local = any(h in self.llm_url for h in ("localhost", "127.0.0.1", "ollama"))
            if not (self.llm_api_key and self.llm_api_key.get_secret_value()) and not local:
                bad.append("LLM_PROVIDER=openai needs LLM_API_KEY for a hosted endpoint")
        return bad


settings = Settings()
