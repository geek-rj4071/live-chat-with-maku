"""Local server entrypoint."""
from __future__ import annotations

import os
from wsgiref.simple_server import make_server

from .api import AvatarAPI
from .models import Avatar
from .persistent_service import PersistentChatService
from .persistence import SQLiteRepository
from .providers import (
    DeterministicLLMProvider,
    MockTTSProvider,
    OllamaChatProvider,
    OpenAIChatProvider,
    SystemTTSProvider,
)


def create_app(db_path: str = "/tmp/avatar_ai.db"):
    repo = SQLiteRepository(db_path)
    provider_name = os.getenv("AI_PROVIDER", "ollama").strip().lower()
    tts_provider_name = os.getenv("TTS_PROVIDER", "system").strip().lower()
    llm_fallback_enabled = os.getenv("LLM_FALLBACK_ENABLED", "true").strip().lower() in {"1", "true", "yes"}

    if provider_name == "openai":
        llm_provider = OpenAIChatProvider(
            api_key=os.getenv("OPENAI_API_KEY"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        )
    elif provider_name == "ollama":
        llm_provider = OllamaChatProvider(
            base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            model=os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
        )
    else:
        llm_provider = DeterministicLLMProvider()

    if tts_provider_name == "mock":
        tts_provider = MockTTSProvider()
    else:
        tts_provider = SystemTTSProvider()

    service = PersistentChatService(
        repository=repo,
        llm_provider=llm_provider,
        tts_provider=tts_provider,
        llm_fallback_enabled=llm_fallback_enabled,
        ai_provider_name=provider_name,
        tts_provider_name=tts_provider_name,
    )
    service.seed_avatars(
        [
            Avatar(id="av_coach", name="Coach Ava", persona_prompt="Coach Ava", voice_id="alloy"),
            Avatar(id="av_tutor", name="Tutor Leo", persona_prompt="Tutor Leo", voice_id="sage"),
            Avatar(id="av_friend", name="Friend Nia", persona_prompt="Friend Nia", voice_id="verse"),
        ]
    )
    return AvatarAPI(service).app


def main() -> None:
    app = create_app()
    with make_server("127.0.0.1", 8000, app) as server:
        provider_name = os.getenv("AI_PROVIDER", "ollama").strip().lower()
        tts_provider_name = os.getenv("TTS_PROVIDER", "system").strip().lower()
        llm_fallback_enabled = os.getenv("LLM_FALLBACK_ENABLED", "true").strip().lower()
        print(
            f"Serving on http://127.0.0.1:8000 (AI_PROVIDER={provider_name}, "
            f"TTS_PROVIDER={tts_provider_name}, LLM_FALLBACK_ENABLED={llm_fallback_enabled})"
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
