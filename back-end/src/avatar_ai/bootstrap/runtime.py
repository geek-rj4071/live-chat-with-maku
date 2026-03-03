"""Runtime bootstrap helpers for backend app wiring."""
from __future__ import annotations

import os
from pathlib import Path

from ..api import AvatarAPI
from ..models import Avatar
from ..persistent_service import PersistentChatService, PersistentServiceConfig
from ..persistence import SQLiteRepository
from ..providers import (
    DeterministicLLMProvider,
    FallbackTTSProvider,
    GeminiChatProvider,
    GeminiTTSProvider,
    MockTTSProvider,
    OllamaChatProvider,
    OpenAIChatProvider,
    OpenRouterChatProvider,
    SystemTTSProvider,
)


def _configure_ssl_cert_file() -> None:
    if str(os.getenv("SSL_CERT_FILE", "")).strip():
        return
    try:
        import certifi  # type: ignore

        os.environ["SSL_CERT_FILE"] = certifi.where()
    except Exception:
        # Keep startup resilient if certifi is unavailable.
        pass


def _load_backend_secret_env(var_name: str, secret_filename: str) -> None:
    existing = str(os.getenv(var_name, "")).strip()
    if existing:
        return

    secret_file_env = str(os.getenv(f"{var_name}_FILE", "")).strip()
    candidate_paths: list[Path] = []
    if secret_file_env:
        candidate_paths.append(Path(secret_file_env))
    candidate_paths.append(Path(__file__).resolve().parents[3] / ".secrets" / secret_filename)
    candidate_paths.append(Path("/app/secrets") / secret_filename)

    for path in candidate_paths:
        try:
            if not path.exists() or not path.is_file():
                continue
            value = path.read_text(encoding="utf-8", errors="ignore").strip()
            if value:
                os.environ[var_name] = value
                return
        except Exception:
            continue


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    fallback = "true" if default else "false"
    return os.getenv(name, fallback).strip().lower() in {"1", "true", "yes"}


def _build_llm_provider(provider_name: str):
    if provider_name == "openrouter":
        return OpenRouterChatProvider(
            api_key=os.getenv("OPENROUTER_API_KEY"),
            model=os.getenv("OPENROUTER_MODEL", "openrouter/free"),
            base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            site_url=os.getenv("OPENROUTER_SITE_URL", ""),
            app_name=os.getenv("OPENROUTER_APP_NAME", "SP Sir"),
        )
    if provider_name == "openai":
        return OpenAIChatProvider(
            api_key=os.getenv("OPENAI_API_KEY"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        )
    if provider_name == "gemini":
        return GeminiChatProvider(
            api_key=os.getenv("GEMINI_API_KEY"),
            model=os.getenv("GEMINI_MODEL", "gemini-flash-latest"),
            base_url=os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com"),
        )
    if provider_name == "ollama":
        return OllamaChatProvider(
            base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            model=os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
        )
    return DeterministicLLMProvider()


def _build_tts_provider(tts_provider_name: str, tts_fallback_provider_name: str):
    system_tts_rate_wpm = _env_int("SYSTEM_TTS_RATE_WPM", 150)
    runtime_tts_provider_name = tts_provider_name
    if tts_provider_name == "mock":
        return MockTTSProvider(), runtime_tts_provider_name
    if tts_provider_name == "gemini":
        if tts_fallback_provider_name == "mock":
            fallback_tts_provider = MockTTSProvider()
        else:
            fallback_tts_provider = SystemTTSProvider(rate_wpm=system_tts_rate_wpm)
            tts_fallback_provider_name = "system"
        primary_tts_provider = GeminiTTSProvider(
            api_key=os.getenv("GEMINI_API_KEY"),
            model=os.getenv("GEMINI_TTS_MODEL", "gemini-2.5-flash-preview-tts"),
            base_url=os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com"),
            voice_name=os.getenv("GEMINI_TTS_VOICE", "Kore"),
        )
        tts_provider = FallbackTTSProvider(primary=primary_tts_provider, fallback=fallback_tts_provider)
        runtime_tts_provider_name = f"gemini->fallback:{tts_fallback_provider_name}"
        return tts_provider, runtime_tts_provider_name
    return SystemTTSProvider(rate_wpm=system_tts_rate_wpm), "system"


def _build_service_config() -> PersistentServiceConfig:
    max_message_chars = _env_int("MAX_MESSAGE_CHARS", 4000)
    max_tts_chars = _env_int("MAX_TTS_CHARS", 12000)
    max_training_file_bytes = _env_int("MAX_TRAINING_FILE_BYTES", 8_000_000)
    max_training_docs_per_avatar = _env_int("MAX_TRAINING_DOCS_PER_AVATAR", 40)
    max_student_image_file_bytes = _env_int("MAX_STUDENT_IMAGE_FILE_BYTES", 6_000_000)
    chunk_chars = _env_int("TRAINING_CHUNK_CHARS", 900)
    chunk_overlap_chars = _env_int("TRAINING_CHUNK_OVERLAP", 130)
    embedding_dimension = _env_int("EMBEDDING_DIMENSION", 256)
    ocr_max_pages = _env_int("OCR_MAX_PAGES", 15)
    ocr_language = os.getenv("OCR_LANGUAGE", "eng").strip() or "eng"

    return PersistentServiceConfig(
        max_message_chars=max(500, max_message_chars),
        max_tts_chars=max(1000, max_tts_chars),
        max_training_file_bytes=max(1_000_000, max_training_file_bytes),
        max_training_docs_per_avatar=max(1, max_training_docs_per_avatar),
        max_student_image_file_bytes=max(300_000, max_student_image_file_bytes),
        internet_lookup_enabled=_env_bool("INTERNET_LOOKUP_ENABLED", False),
        strict_book_only_mode=_env_bool("STRICT_BOOK_ONLY_MODE", True),
        hinglish_enabled=_env_bool("HINGLISH_ENABLED", True),
        chunk_chars=max(300, chunk_chars),
        chunk_overlap_chars=max(40, chunk_overlap_chars),
        embedding_dimension=max(64, embedding_dimension),
        embedding_provider=os.getenv("EMBEDDING_PROVIDER", "auto"),
        embedding_model=os.getenv("EMBEDDING_MODEL", "nomic-embed-text"),
        embedding_base_url=os.getenv("EMBEDDING_BASE_URL", os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")),
        ocr_enabled=_env_bool("OCR_ENABLED", True),
        ocr_max_pages=max(1, ocr_max_pages),
        ocr_language=ocr_language,
    )


def seed_default_avatars(service: PersistentChatService) -> None:
    service.seed_avatars(
        [
            Avatar(id="av_coach", name="Coach Ava", persona_prompt="Coach Ava", voice_id="alloy"),
            Avatar(id="av_tutor", name="Tutor Leo", persona_prompt="Tutor Leo", voice_id="sage"),
            Avatar(id="av_friend", name="Friend Nia", persona_prompt="Friend Nia", voice_id="verse"),
        ]
    )


def build_persistent_service(db_path: str | None = None) -> PersistentChatService:
    _configure_ssl_cert_file()
    _load_backend_secret_env("OPENROUTER_API_KEY", "openrouter_api_key")
    _load_backend_secret_env("GEMINI_API_KEY", "gemini_api_key")

    resolved_db_path = db_path or os.getenv("AVATAR_DB_PATH", "/tmp/avatar_ai.db")
    repo = SQLiteRepository(resolved_db_path)

    provider_name = os.getenv("AI_PROVIDER", "openrouter").strip().lower()
    tts_provider_name = os.getenv("TTS_PROVIDER", "system").strip().lower()
    tts_fallback_provider_name = os.getenv("TTS_FALLBACK_PROVIDER", "system").strip().lower()
    llm_fallback_enabled = _env_bool("LLM_FALLBACK_ENABLED", True)

    llm_provider = _build_llm_provider(provider_name)
    tts_provider, runtime_tts_provider_name = _build_tts_provider(tts_provider_name, tts_fallback_provider_name)
    service = PersistentChatService(
        repository=repo,
        config=_build_service_config(),
        llm_provider=llm_provider,
        tts_provider=tts_provider,
        llm_fallback_enabled=llm_fallback_enabled,
        ai_provider_name=provider_name,
        tts_provider_name=runtime_tts_provider_name,
    )
    seed_default_avatars(service)
    return service


def create_api_app(db_path: str | None = None):
    return AvatarAPI(build_persistent_service(db_path)).app
