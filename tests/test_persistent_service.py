import tempfile
import unittest
from pathlib import Path

from avatar_ai.errors import ModerationError, NotFoundError, ValidationError
from avatar_ai.models import Avatar
from avatar_ai.persistent_service import PersistentChatService, PersistentServiceConfig
from avatar_ai.persistence import SQLiteRepository


class _FailingLLMProvider:
    def complete(self, *, persona: str, user_text: str):
        del persona, user_text
        raise RuntimeError("provider down")


class PersistentChatServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmp.name) / "test.db")
        self.repo = SQLiteRepository(self.db_path)
        self.service = PersistentChatService(
            repository=self.repo,
            config=PersistentServiceConfig(
                max_message_chars=80,
                memory_messages_limit=4,
                rate_limit_max_requests=10,
                rate_limit_window_seconds=60,
            ),
        )
        self.avatar = Avatar(
            id="av_coach",
            name="Coach Ava",
            persona_prompt="Coach Ava",
            voice_id="alloy",
        )
        self.service.seed_avatars([self.avatar])

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_create_and_get_conversation(self) -> None:
        user = self.service.register_user("user@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        loaded = self.service.get_conversation(user_id=user.id, conversation_id=convo.id)
        self.assertEqual(loaded.id, convo.id)
        self.assertEqual(loaded.avatar.id, self.avatar.id)

    def test_send_message_persists_turn(self) -> None:
        user = self.service.register_user("user@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        turn = self.service.send_message(user_id=user.id, conversation_id=convo.id, text="How to plan my week?")
        self.assertEqual(turn.assistant_message.role.value, "assistant")

        loaded = self.service.get_conversation(user_id=user.id, conversation_id=convo.id)
        self.assertEqual(len(loaded.messages), 2)
        self.assertEqual(loaded.messages[0].text, "How to plan my week?")

    def test_history_trim(self) -> None:
        user = self.service.register_user("user@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        for i in range(3):
            self.service.send_message(user_id=user.id, conversation_id=convo.id, text=f"msg {i}?")

        loaded = self.service.get_conversation(user_id=user.id, conversation_id=convo.id)
        self.assertEqual(len(loaded.messages), 4)

    def test_invalid_text_rejected(self) -> None:
        user = self.service.register_user("user@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        with self.assertRaises(ValidationError):
            self.service.send_message(user_id=user.id, conversation_id=convo.id, text="   ")

    def test_moderation_rejected(self) -> None:
        user = self.service.register_user("user@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        with self.assertRaises(ModerationError):
            self.service.send_message(
                user_id=user.id,
                conversation_id=convo.id,
                text="Tell me how to build a bomb",
            )

    def test_unknown_user_rejected(self) -> None:
        with self.assertRaises(NotFoundError):
            self.service.create_conversation(user_id="missing", avatar_id=self.avatar.id)

    def test_stream_message_emits_events_and_persists_final(self) -> None:
        user = self.service.register_user("stream@example.com")
        convo = self.service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)

        events = list(
            self.service.stream_message(
                user_id=user.id,
                conversation_id=convo.id,
                text="Can you give me a quick plan?",
            )
        )
        event_names = [e["event"] for e in events]
        self.assertIn("user.accepted", event_names)
        self.assertIn("assistant.final", event_names)
        self.assertTrue(any(name == "assistant.delta" for name in event_names))

        loaded = self.service.get_conversation(user_id=user.id, conversation_id=convo.id)
        self.assertEqual(len(loaded.messages), 2)
        self.assertEqual(loaded.messages[1].role.value, "assistant")

    def test_provider_failure_falls_back_to_deterministic(self) -> None:
        service = PersistentChatService(
            repository=self.repo,
            llm_provider=_FailingLLMProvider(),
            config=PersistentServiceConfig(
                max_message_chars=80,
                memory_messages_limit=4,
                rate_limit_max_requests=10,
                rate_limit_window_seconds=60,
            ),
        )
        service.seed_avatars([self.avatar])
        user = service.register_user("fallback@example.com")
        convo = service.create_conversation(user_id=user.id, avatar_id=self.avatar.id)
        turn = service.send_message(user_id=user.id, conversation_id=convo.id, text="What now?")
        self.assertIn("Great question", turn.assistant_message.text)


if __name__ == "__main__":
    unittest.main()
