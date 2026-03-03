"""Local server entrypoint."""
from __future__ import annotations

import os
from wsgiref.simple_server import make_server

from .bootstrap.runtime import create_api_app


def create_app(db_path: str | None = None):
    return create_api_app(db_path)


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0").strip() or "0.0.0.0"
    try:
        port = int(os.getenv("PORT", "8000"))
    except ValueError:
        port = 8000
    app = create_app()
    with make_server(host, port, app) as server:
        provider_name = os.getenv("AI_PROVIDER", "openrouter").strip().lower()
        tts_provider_name = os.getenv("TTS_PROVIDER", "system").strip().lower()
        tts_fallback_provider_name = os.getenv("TTS_FALLBACK_PROVIDER", "system").strip().lower()
        llm_fallback_enabled = os.getenv("LLM_FALLBACK_ENABLED", "true").strip().lower()
        print(
            f"Serving on http://{host}:{port} (AI_PROVIDER={provider_name}, "
            f"TTS_PROVIDER={tts_provider_name}, TTS_FALLBACK_PROVIDER={tts_fallback_provider_name}, "
            f"SYSTEM_TTS_RATE_WPM={os.getenv('SYSTEM_TTS_RATE_WPM', '150')}, "
            f"MAX_MESSAGE_CHARS={os.getenv('MAX_MESSAGE_CHARS', '4000')}, "
            f"MAX_TTS_CHARS={os.getenv('MAX_TTS_CHARS', '12000')}, "
            f"MAX_TRAINING_FILE_BYTES={os.getenv('MAX_TRAINING_FILE_BYTES', '8000000')}, "
            f"MAX_TRAINING_DOCS_PER_AVATAR={os.getenv('MAX_TRAINING_DOCS_PER_AVATAR', '40')}, "
            f"MAX_STUDENT_IMAGE_FILE_BYTES={os.getenv('MAX_STUDENT_IMAGE_FILE_BYTES', '6000000')}, "
            f"OCR_ENABLED={os.getenv('OCR_ENABLED', 'true')}, "
            f"OCR_MAX_PAGES={os.getenv('OCR_MAX_PAGES', '15')}, "
            f"SERVE_WEB_UI={os.getenv('SERVE_WEB_UI', 'true')}, "
            f"CORS_ALLOW_ORIGIN={os.getenv('CORS_ALLOW_ORIGIN', '*')}, "
            f"INTERNET_LOOKUP_ENABLED={os.getenv('INTERNET_LOOKUP_ENABLED', 'false')}, "
            f"STRICT_BOOK_ONLY_MODE={os.getenv('STRICT_BOOK_ONLY_MODE', 'true')}, "
            f"HINGLISH_ENABLED={os.getenv('HINGLISH_ENABLED', 'true')}, "
            f"LLM_FALLBACK_ENABLED={llm_fallback_enabled})"
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
