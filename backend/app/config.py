from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    frontend_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_secret_key: SecretStr = SecretStr("")
    supabase_queue: str = "marketing_events"
    groq_api_key: SecretStr = SecretStr("")
    groq_reasoning_model: str = ""
    groq_writing_model: str = ""
    groq_rejection_model: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_classifier_model: str = ""
    text_embedding_model: str = ""
    image_embedding_model: str = ""
    cloudflare_account_id: str = ""
    cloudflare_api_token: SecretStr = SecretStr("")
    cloudflare_quality_model: str = ""
    cloudflare_fast_model: str = ""
    cf_access_client_id: str = ""
    cf_access_client_secret: SecretStr = SecretStr("")
    sd_cpp_binary: str = ""
    sd_model_path: str = ""
    piper_binary: str = ""
    piper_voice_path: str = ""
    ffmpeg_binary: str = "ffmpeg"
    meta_app_secret: SecretStr = SecretStr("")
    meta_verify_token: SecretStr = SecretStr("")
    meta_graph_version: str = ""


settings = Settings()
