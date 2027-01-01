"""Shared environment settings for the FastAPI server and background worker."""
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Render and Docker environment variables override the local backend/.env file.
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[1] / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # API and Supabase
    frontend_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: SecretStr = SecretStr("")

    # Groq
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_api_key: SecretStr = SecretStr("")
    groq_reasoning_model: str = "openai/gpt-oss-120b"
    groq_writing_model: str = "qwen/qwen3.8-27b"
    groq_vision_model: str = ""
    groq_rejection_model: str = "openai/gpt-oss-20b"

    # Local inference and retrieval
    enable_retrieval: bool = False
    groq_transcription_model: str = ""
    workflow_alert_url: SecretStr = SecretStr("")
    workflow_alert_token: SecretStr = SecretStr("")
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_classifier_model: str = "qwen3.5:2b"
    text_embedding_model: str = "embeddinggemma:300m"
    image_embedding_model: str = "google/siglip-base-patch16-224"
    cf_access_client_id: str = ""
    cf_access_client_secret: SecretStr = SecretStr("")

    # Cloudflare Workers AI
    cloudflare_base_url: str = "https://api.cloudflare.com/client/v4"
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_quality_model: str = "@cf/black-forest-labs/flux-2-klein-4b"
    cloudflare_fast_model: str = "@cf/black-forest-labs/flux-1-schnell"

    # Local image, voice and video tools
    sd_cpp_binary: str = ""
    sd_model_path: str = ""
    piper_binary: str = ""
    piper_voice_path: str = ""
    ffmpeg_binary: str = "ffmpeg"
    browser_executable: str = ""

    source_connections: SecretStr = SecretStr("{}")

    # Instagram
    meta_graph_base_url: str = "https://graph.instagram.com"
    meta_graph_version: str = "v26.0"
    managed_instagram: bool = False
    sync_instagram_metrics: bool = False
    meta_accounts: SecretStr = SecretStr("{}")
    meta_app_secret: SecretStr = SecretStr("")
    meta_verify_token: SecretStr = SecretStr("")

    # Background worker
    enable_delivery: bool = False
    enable_auto_replies: bool = False
    poll_seconds: int = Field(default=10, ge=1)

    @property
    def allowed_origins(self) -> list[str]:
        return [url.strip().rstrip("/") for url in self.frontend_origins.split(",") if url.strip()]

    @property
    def instagram_api_url(self) -> str:
        return f"{self.meta_graph_base_url.rstrip('/')}/{self.meta_graph_version}"


settings = Settings()
