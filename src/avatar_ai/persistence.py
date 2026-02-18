"""SQLite persistence for users, avatars, conversations, and messages."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, List

from .models import Avatar, Conversation, Message, Role, User


@dataclass(frozen=True)
class PersistedTurn:
    user_message: Message
    assistant_message: Message


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


class SQLiteRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS avatars (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    persona_prompt TEXT NOT NULL,
                    voice_id TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    avatar_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id),
                    FOREIGN KEY(avatar_id) REFERENCES avatars(id)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    emotion TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id)
                );

                CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id);
                CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, created_at);
                """
            )

    def upsert_avatar(self, avatar: Avatar) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO avatars (id, name, persona_prompt, voice_id)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    persona_prompt=excluded.persona_prompt,
                    voice_id=excluded.voice_id
                """,
                (avatar.id, avatar.name, avatar.persona_prompt, avatar.voice_id),
            )

    def list_avatars(self) -> List[Avatar]:
        with self._conn() as conn:
            rows = conn.execute("SELECT id, name, persona_prompt, voice_id FROM avatars ORDER BY name").fetchall()
        return [Avatar(id=r["id"], name=r["name"], persona_prompt=r["persona_prompt"], voice_id=r["voice_id"]) for r in rows]

    def get_avatar(self, avatar_id: str) -> Avatar | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, name, persona_prompt, voice_id FROM avatars WHERE id = ?",
                (avatar_id,),
            ).fetchone()
        if row is None:
            return None
        return Avatar(id=row["id"], name=row["name"], persona_prompt=row["persona_prompt"], voice_id=row["voice_id"])

    def create_user(self, *, user_id: str, email: str) -> User:
        created_at = _now_iso()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO users (id, email, created_at) VALUES (?, ?, ?)",
                (user_id, email, created_at),
            )
        return User(id=user_id, email=email, created_at=_parse_iso(created_at))

    def get_user(self, user_id: str) -> User | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, email, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return None
        return User(id=row["id"], email=row["email"], created_at=_parse_iso(row["created_at"]))

    def create_conversation(self, *, conversation_id: str, user_id: str, avatar_id: str) -> Conversation:
        created_at = _now_iso()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO conversations (id, user_id, avatar_id, created_at) VALUES (?, ?, ?, ?)",
                (conversation_id, user_id, avatar_id, created_at),
            )
        avatar = self.get_avatar(avatar_id)
        assert avatar is not None
        return Conversation(id=conversation_id, user_id=user_id, avatar=avatar, created_at=_parse_iso(created_at), messages=[])

    def get_conversation(self, conversation_id: str) -> Conversation | None:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT c.id AS conversation_id, c.user_id, c.created_at,
                       a.id AS avatar_id, a.name, a.persona_prompt, a.voice_id
                FROM conversations c
                JOIN avatars a ON a.id = c.avatar_id
                WHERE c.id = ?
                """,
                (conversation_id,),
            ).fetchone()
            if row is None:
                return None
            messages = conn.execute(
                "SELECT id, role, text, emotion, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at",
                (conversation_id,),
            ).fetchall()

        avatar = Avatar(
            id=row["avatar_id"],
            name=row["name"],
            persona_prompt=row["persona_prompt"],
            voice_id=row["voice_id"],
        )
        conversation = Conversation(
            id=row["conversation_id"],
            user_id=row["user_id"],
            avatar=avatar,
            created_at=_parse_iso(row["created_at"]),
            messages=[
                Message(
                    id=m["id"],
                    role=Role(m["role"]),
                    text=m["text"],
                    emotion=m["emotion"],
                    created_at=_parse_iso(m["created_at"]),
                )
                for m in messages
            ],
        )
        return conversation

    def add_message(
        self,
        *,
        conversation_id: str,
        message_id: str,
        role: Role,
        text: str,
        emotion: str | None,
    ) -> Message:
        created_at = _now_iso()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, text, emotion, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (message_id, conversation_id, role.value, text, emotion, created_at),
            )
        return Message(
            id=message_id,
            role=role,
            text=text,
            emotion=emotion,
            created_at=_parse_iso(created_at),
        )

    def trim_messages(self, *, conversation_id: str, keep_last: int) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                DELETE FROM messages
                WHERE id IN (
                    SELECT id FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at DESC
                    LIMIT -1 OFFSET ?
                )
                """,
                (conversation_id, keep_last),
            )
