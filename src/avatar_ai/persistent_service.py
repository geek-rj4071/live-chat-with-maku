"""Persistent chat service using SQLite repository and pluggable providers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterator

from .errors import ModerationError, NotFoundError, RateLimitError, ValidationError
from .models import Avatar, Conversation, Message, Role, TurnResponse, new_id
from .moderation import ModerationPolicy
from .persistence import SQLiteRepository
from .providers import (
    DeterministicLLMProvider,
    LLMProvider,
    MockSTTProvider,
    MockTTSProvider,
    STTProvider,
    TTSProvider,
)
from .rate_limit import FixedWindowRateLimiter, RateLimitConfig


@dataclass(frozen=True)
class PersistentServiceConfig:
    max_message_chars: int = 1000
    memory_messages_limit: int = 40
    rate_limit_max_requests: int = 20
    rate_limit_window_seconds: int = 60


class PersistentChatService:
    def __init__(
        self,
        *,
        repository: SQLiteRepository,
        config: PersistentServiceConfig | None = None,
        moderation: ModerationPolicy | None = None,
        llm_provider: LLMProvider | None = None,
        stt_provider: STTProvider | None = None,
        tts_provider: TTSProvider | None = None,
        llm_fallback_enabled: bool = True,
        ai_provider_name: str | None = None,
        tts_provider_name: str | None = None,
    ) -> None:
        self.repository = repository
        self.config = config or PersistentServiceConfig()
        self.moderation = moderation or ModerationPolicy()
        self.llm_provider = llm_provider or DeterministicLLMProvider()
        self.fallback_llm_provider = DeterministicLLMProvider()
        self.llm_fallback_enabled = llm_fallback_enabled
        self.stt_provider = stt_provider or MockSTTProvider()
        self.tts_provider = tts_provider or MockTTSProvider()
        self.ai_provider_name = ai_provider_name or type(self.llm_provider).__name__
        self.tts_provider_name = tts_provider_name or type(self.tts_provider).__name__
        self.rate_limiter = FixedWindowRateLimiter(
            RateLimitConfig(
                max_requests=self.config.rate_limit_max_requests,
                window_seconds=self.config.rate_limit_window_seconds,
            )
        )

    def seed_avatars(self, avatars: list[Avatar]) -> None:
        for avatar in avatars:
            self.repository.upsert_avatar(avatar)

    def list_avatars(self) -> list[Avatar]:
        return self.repository.list_avatars()

    def register_user(self, email: str):
        clean = email.strip().lower()
        if "@" not in clean:
            raise ValidationError("invalid_email")
        return self.repository.create_user(user_id=new_id("usr"), email=clean)

    def create_conversation(self, *, user_id: str, avatar_id: str) -> Conversation:
        user = self.repository.get_user(user_id)
        if user is None:
            raise NotFoundError("user_not_found")
        avatar = self.repository.get_avatar(avatar_id)
        if avatar is None:
            raise NotFoundError("avatar_not_found")
        return self.repository.create_conversation(
            conversation_id=new_id("cnv"),
            user_id=user.id,
            avatar_id=avatar.id,
        )

    def get_conversation(self, *, user_id: str, conversation_id: str) -> Conversation:
        self._ensure_user(user_id)
        convo = self.repository.get_conversation(conversation_id)
        if convo is None or convo.user_id != user_id:
            raise NotFoundError("conversation_not_found")
        return convo

    def send_message(self, *, user_id: str, conversation_id: str, text: str) -> TurnResponse:
        return self._process_turn(user_id=user_id, conversation_id=conversation_id, text=text)

    def stream_message(self, *, user_id: str, conversation_id: str, text: str) -> Iterator[dict]:
        turn = self._process_turn(user_id=user_id, conversation_id=conversation_id, text=text, persist_assistant=False)
        yield {
            "event": "user.accepted",
            "conversationId": conversation_id,
            "message": {
                "id": turn.user_message.id,
                "role": turn.user_message.role.value,
                "text": turn.user_message.text,
                "createdAt": turn.user_message.created_at.isoformat(),
            },
        }

        assistant_text = turn.assistant_message.text
        chunk_size = 18
        for index in range(0, len(assistant_text), chunk_size):
            chunk = assistant_text[index:index + chunk_size]
            yield {
                "event": "assistant.delta",
                "conversationId": conversation_id,
                "delta": chunk,
            }

        assistant_msg = self.repository.add_message(
            conversation_id=conversation_id,
            message_id=turn.assistant_message.id,
            role=Role.ASSISTANT,
            text=turn.assistant_message.text,
            emotion=turn.assistant_message.emotion,
        )
        self.repository.trim_messages(
            conversation_id=conversation_id,
            keep_last=self.config.memory_messages_limit,
        )

        yield {
            "event": "assistant.final",
            "conversationId": conversation_id,
            "message": {
                "id": assistant_msg.id,
                "role": assistant_msg.role.value,
                "text": assistant_msg.text,
                "emotion": assistant_msg.emotion,
                "createdAt": assistant_msg.created_at.isoformat(),
            },
        }

    def _process_turn(
        self,
        *,
        user_id: str,
        conversation_id: str,
        text: str,
        persist_assistant: bool = True,
    ) -> TurnResponse:
        self._ensure_user(user_id)
        convo = self.get_conversation(user_id=user_id, conversation_id=conversation_id)
        clean = self._validate_text(text)

        if not self.rate_limiter.allow(user_id):
            raise RateLimitError("too_many_requests")

        incoming_check = self.moderation.check(clean)
        if not incoming_check.ok:
            raise ModerationError(incoming_check.reason or "moderation_blocked")

        user_msg = self.repository.add_message(
            conversation_id=convo.id,
            message_id=new_id("msg"),
            role=Role.USER,
            text=clean,
            emotion=None,
        )

        try:
            ai = self.llm_provider.complete(persona=convo.avatar.persona_prompt, user_text=clean)
        except RuntimeError:
            if not self.llm_fallback_enabled:
                raise
            # If external AI provider is down/unreachable, keep call flow alive.
            ai = self.fallback_llm_provider.complete(persona=convo.avatar.persona_prompt, user_text=clean)
        outgoing_check = self.moderation.check(ai.text)
        if not outgoing_check.ok:
            raise ModerationError(outgoing_check.reason or "unsafe_assistant_output")

        if persist_assistant:
            assistant_msg = self.repository.add_message(
                conversation_id=convo.id,
                message_id=new_id("msg"),
                role=Role.ASSISTANT,
                text=ai.text,
                emotion=ai.emotion,
            )
            self.repository.trim_messages(
                conversation_id=convo.id,
                keep_last=self.config.memory_messages_limit,
            )
        else:
            assistant_msg = Message(
                id=new_id("msg"),
                role=Role.ASSISTANT,
                text=ai.text,
                emotion=ai.emotion,
                created_at=user_msg.created_at,
            )

        return TurnResponse(
            conversation_id=convo.id,
            user_message=user_msg,
            assistant_message=assistant_msg,
        )

    def transcribe_audio(self, *, audio_bytes: bytes, mime_type: str) -> str:
        text = self.stt_provider.transcribe(audio_bytes=audio_bytes, mime_type=mime_type).text
        return text.strip()

    def synthesize_audio(self, *, text: str, voice_id: str):
        clean = self._validate_text(text)
        return self.tts_provider.synthesize(text=clean, voice_id=voice_id)

    def ai_health(self) -> dict:
        try:
            probe = self.llm_provider.complete(persona="System", user_text="Reply with OK")
            ok = bool(probe.text.strip())
            return {
                "ok": ok,
                "provider": self.ai_provider_name,
                "fallbackEnabled": self.llm_fallback_enabled,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": self.ai_provider_name,
                "fallbackEnabled": self.llm_fallback_enabled,
                "error": str(exc),
            }

    def system_status(self) -> dict:
        return {
            "aiProvider": self.ai_provider_name,
            "ttsProvider": self.tts_provider_name,
            "llmFallbackEnabled": self.llm_fallback_enabled,
        }

    def _ensure_user(self, user_id: str) -> None:
        if self.repository.get_user(user_id) is None:
            raise NotFoundError("user_not_found")

    def _validate_text(self, text: str) -> str:
        clean = text.strip()
        if not clean:
            raise ValidationError("message_empty")
        if len(clean) > self.config.max_message_chars:
            raise ValidationError("message_too_long")
        return clean
