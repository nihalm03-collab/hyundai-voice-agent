from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


    # LLM provider: "gemini" (default) | "groq" | "openai" | "qwen"
    llm_provider: str = "gemini"

    # Gemini LLM
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"

    # Groq LLM
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # OpenAI LLM
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Qwen (vLLM)
    qwen_api_key: str = ""
    qwen_base_url: str = "http://127.0.0.1:8000/v1"
    qwen_model: str = "Qwen/Qwen3-4B-Instruct-2507"

    # STT provider: "sarvam" (default) or "gladia"
    stt_provider: str = "sarvam"

    sip_listen_port: int = 8127
    sip_public_ip: str = "127.0.0.1"

    # Voice providers
    sarvam_api_key: str = ""
    aic_sdk_license: str = ""
    sarvam_stt_model: str = "saarika:v2.5"
    cartesia_api_key: str = ""
    cartesia_version: str = "2025-04-16"
    cartesia_model_id: str = "sonic-3.5"
    cartesia_voice_id_ml: str = ""
    cartesia_voice_id_en: str = ""
    cartesia_pronunciation_dict_id: str = ""
    cartesia_tts_container: str = "raw"       # must be raw (no WAV header) — PJSUA2 feeds bytes directly to RTP
    cartesia_tts_encoding: str = "pcm_s16le"
    cartesia_tts_sample_rate: int = 8000       # must match PJSUA2 AudioMediaPort clock rate (8 kHz)

    # TTS provider: "cartesia" (default) or "sarvam"
    tts_provider: str = "cartesia"

    # Sarvam TTS
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_tts_voice_ml: str = "priya"
    sarvam_tts_voice_en: str = "priya"
    sarvam_tts_sample_rate: int = 8000
    sarvam_tts_pace: float = 1.0

    port: int = 16000
    audio_dir: Path = Path("static/audio")

    # Optional integrations. Supply credentials via environment variables.
    poptalk_api_token: str = ""
    doubletick_api_key: str = ""

    # Optional MySQL database. No company database defaults are included.
    mysql_host: str = ""
    mysql_port: int = 3306
    mysql_user: str = ""
    mysql_password: str = ""
    mysql_db: str = ""


settings = Settings()
