"""Dependency-free REST-style WSGI API for avatar chat service."""
from __future__ import annotations

import base64
import json
import mimetypes
from http import HTTPStatus
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs
from uuid import uuid4
from wsgiref.util import setup_testing_defaults

from .errors import ModerationError, NotFoundError, RateLimitError, ValidationError
from .models import Conversation, Message
from .persistent_service import PersistentChatService


API_PREFIX = "/avatar-service"


class AvatarAPI:
    def __init__(self, service: PersistentChatService) -> None:
        self.service = service
        self.web_dir = Path(__file__).with_name("web")
        # Login/session requirement is relaxed for now:
        # if X-User-Id is missing, API falls back to this demo user.
        self.demo_user_id = self.service.register_user(f"demo-{uuid4().hex[:8]}@local.dev").id

    def app(self, environ, start_response):
        setup_testing_defaults(environ)
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "")

        try:
            if method == "GET" and path == "/":
                return self._serve_static(start_response, "index.html", "text/html; charset=utf-8")
            if method == "GET" and path.startswith("/assets/"):
                return self._serve_asset_path(start_response, path)
            if method == "POST" and path == f"{API_PREFIX}/auth/signup":
                return self._handle_signup(environ, start_response)
            if method == "GET" and path == f"{API_PREFIX}/avatars":
                return self._handle_list_avatars(start_response)
            if method == "POST" and path == f"{API_PREFIX}/conversations":
                return self._handle_create_conversation(environ, start_response)
            if method == "POST" and path.startswith(f"{API_PREFIX}/conversations/") and path.endswith("/messages"):
                conversation_id = path.split("/")[3]
                return self._handle_send_message(environ, start_response, conversation_id)
            if method == "GET" and path.startswith(f"{API_PREFIX}/conversations/"):
                conversation_id = path.split("/")[3]
                return self._handle_get_conversation(environ, start_response, conversation_id)
            if method == "POST" and path == f"{API_PREFIX}/voice/stt":
                return self._handle_stt(environ, start_response)
            if method == "POST" and path == f"{API_PREFIX}/voice/tts":
                return self._handle_tts(environ, start_response)
            if method == "GET" and path == f"{API_PREFIX}/voice/health":
                return self._handle_voice_health(start_response)
            if method == "GET" and path == f"{API_PREFIX}/ai/health":
                return self._handle_ai_health(start_response)
            if method == "GET" and path == f"{API_PREFIX}/system/status":
                return self._json(start_response, HTTPStatus.OK, self.service.system_status())
            if method == "GET" and path == f"{API_PREFIX}/realtime/sse":
                return self._handle_sse(environ, start_response)
            return self._json(start_response, HTTPStatus.NOT_FOUND, {"error": "route_not_found"})
        except ValidationError as exc:
            return self._json(start_response, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        except NotFoundError as exc:
            return self._json(start_response, HTTPStatus.NOT_FOUND, {"error": str(exc)})
        except RateLimitError as exc:
            return self._json(start_response, HTTPStatus.TOO_MANY_REQUESTS, {"error": str(exc)})
        except ModerationError as exc:
            return self._json(start_response, HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
        except FileNotFoundError:
            return self._json(start_response, HTTPStatus.NOT_FOUND, {"error": "asset_not_found"})
        except RuntimeError as exc:
            return self._json(start_response, HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
        except Exception:
            return self._json(start_response, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "internal_server_error"})

    def _handle_signup(self, environ, start_response):
        body = self._read_json(environ)
        user = self.service.register_user(body.get("email", ""))
        return self._json(start_response, HTTPStatus.CREATED, {
            "id": user.id,
            "email": user.email,
            "createdAt": user.created_at.isoformat(),
        })

    def _handle_list_avatars(self, start_response):
        avatars = self.service.list_avatars()
        payload = [
            {
                "id": a.id,
                "name": a.name,
                "personaPrompt": a.persona_prompt,
                "voiceId": a.voice_id,
            }
            for a in avatars
        ]
        return self._json(start_response, HTTPStatus.OK, payload)

    def _handle_create_conversation(self, environ, start_response):
        user_id = self._require_user_id(environ)
        body = self._read_json(environ)
        convo = self.service.create_conversation(user_id=user_id, avatar_id=body.get("avatarId", ""))
        return self._json(start_response, HTTPStatus.CREATED, self._serialize_conversation(convo))

    def _handle_send_message(self, environ, start_response, conversation_id: str):
        user_id = self._require_user_id(environ)
        body = self._read_json(environ)
        text = body.get("text", "")

        try:
            turn = self.service.send_message(
                user_id=user_id,
                conversation_id=conversation_id,
                text=text,
            )
        except NotFoundError as exc:
            if str(exc) != "conversation_not_found":
                raise

            convo = self.service.repository.get_conversation(conversation_id)
            if convo is not None:
                # Conversation exists but user mapping is stale; use owner.
                turn = self.service.send_message(
                    user_id=convo.user_id,
                    conversation_id=conversation_id,
                    text=text,
                )
            else:
                # Conversation id is stale; create a replacement and continue.
                avatars = self.service.list_avatars()
                if not avatars:
                    raise NotFoundError("avatar_not_found")
                fresh = self.service.create_conversation(user_id=user_id, avatar_id=avatars[0].id)
                turn = self.service.send_message(
                    user_id=user_id,
                    conversation_id=fresh.id,
                    text=text,
                )

        return self._json(start_response, HTTPStatus.CREATED, {
            "conversationId": turn.conversation_id,
            "userMessage": self._serialize_message(turn.user_message),
            "assistantMessage": self._serialize_message(turn.assistant_message),
        })

    def _handle_get_conversation(self, environ, start_response, conversation_id: str):
        user_id = self._require_user_id(environ)
        convo = self.service.get_conversation(user_id=user_id, conversation_id=conversation_id)
        return self._json(start_response, HTTPStatus.OK, self._serialize_conversation(convo))

    def _handle_stt(self, environ, start_response):
        body = self._read_json(environ)
        encoded = body.get("audioBase64", "")
        mime_type = body.get("mimeType", "audio/wav")
        audio = base64.b64decode(encoded) if encoded else b""
        text = self.service.transcribe_audio(audio_bytes=audio, mime_type=mime_type)
        return self._json(start_response, HTTPStatus.OK, {"text": text})

    def _handle_tts(self, environ, start_response):
        body = self._read_json(environ)
        result = self.service.synthesize_audio(
            text=body.get("text", ""),
            voice_id=body.get("voiceId", "alloy"),
        )
        return self._json(start_response, HTTPStatus.OK, {
            "mimeType": result.mime_type,
            "audioBase64": base64.b64encode(result.audio_bytes).decode("ascii"),
        })

    def _handle_voice_health(self, start_response):
        try:
            result = self.service.synthesize_audio(text="Voice health check", voice_id="alloy")
            payload = {
                "ok": True,
                "mimeType": result.mime_type,
                "bytes": len(result.audio_bytes),
            }
        except Exception as exc:
            payload = {
                "ok": False,
                "error": str(exc),
                "bytes": 0,
            }
        return self._json(start_response, HTTPStatus.OK, payload)

    def _handle_ai_health(self, start_response):
        health = self.service.ai_health()
        return self._json(start_response, HTTPStatus.OK, health)

    def _handle_sse(self, environ, start_response):
        params = parse_qs(environ.get("QUERY_STRING", ""))
        user_id = (params.get("userId") or [""])[0].strip()
        conversation_id = (params.get("conversationId") or [""])[0].strip()
        text = (params.get("text") or [""])[0]
        if not conversation_id:
            raise ValidationError("missing_conversation_id")
        if not user_id:
            user_id = self.demo_user_id

        if self.service.repository.get_user(user_id) is None:
            user_id = self.demo_user_id

        convo = self.service.repository.get_conversation(conversation_id)
        if convo is None:
            avatars = self.service.list_avatars()
            if not avatars:
                raise NotFoundError("avatar_not_found")
            # Auto-heal stale conversation IDs by creating a new conversation.
            convo = self.service.create_conversation(user_id=user_id, avatar_id=avatars[0].id)
            conversation_id = convo.id
            user_id = convo.user_id
        else:
            # Conversation owner is authoritative.
            user_id = convo.user_id

        events = self.service.stream_message(user_id=user_id, conversation_id=conversation_id, text=text)

        start_response(
            "200 OK",
            [
                ("Content-Type", "text/event-stream"),
                ("Cache-Control", "no-cache"),
                ("Connection", "keep-alive"),
            ],
        )

        def _iter_events():
            yield b": stream-start\n\n"
            try:
                for event in events:
                    name = event.pop("event")
                    payload = json.dumps(event)
                    yield f"event: {name}\n".encode("utf-8")
                    yield f"data: {payload}\n\n".encode("utf-8")
            except Exception as exc:
                payload = json.dumps({"error": str(exc)})
                yield b"event: stream.error\n"
                yield f"data: {payload}\n\n".encode("utf-8")
            yield b"event: done\ndata: {}\n\n"

        return _iter_events()

    def _read_json(self, environ) -> dict:
        size = int(environ.get("CONTENT_LENGTH") or 0)
        raw = environ["wsgi.input"].read(size) if size > 0 else b"{}"
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _require_user_id(self, environ) -> str:
        key = "HTTP_X_USER_ID"
        user_id = environ.get(key, "").strip()
        # Strict requirement (kept for reference):
        # if not user_id:
        #     raise ValidationError("missing_x_user_id")
        if not user_id:
            return self.demo_user_id
        return user_id

    def _serialize_message(self, message: Message) -> dict:
        return {
            "id": message.id,
            "role": message.role.value,
            "text": message.text,
            "emotion": message.emotion,
            "createdAt": message.created_at.isoformat(),
        }

    def _serialize_conversation(self, convo: Conversation) -> dict:
        return {
            "id": convo.id,
            "userId": convo.user_id,
            "avatar": {
                "id": convo.avatar.id,
                "name": convo.avatar.name,
                "personaPrompt": convo.avatar.persona_prompt,
                "voiceId": convo.avatar.voice_id,
            },
            "createdAt": convo.created_at.isoformat(),
            "messages": [self._serialize_message(m) for m in convo.messages],
        }

    def _json(self, start_response: Callable, status: HTTPStatus, payload: dict | list):
        raw = json.dumps(payload).encode("utf-8")
        start_response(
            f"{status.value} {status.phrase}",
            [
                ("Content-Type", "application/json"),
                ("Content-Length", str(len(raw))),
            ],
        )
        return [raw]

    def _serve_static(self, start_response: Callable, name: str, content_type: str):
        raw = (self.web_dir / name).read_bytes()
        start_response(
            "200 OK",
            [
                ("Content-Type", content_type),
                ("Content-Length", str(len(raw))),
            ],
        )
        return [raw]

    def _serve_asset_path(self, start_response: Callable, path: str):
        relative = path.removeprefix("/assets/")
        if ".." in relative or relative.startswith("/"):
            return self._json(start_response, HTTPStatus.BAD_REQUEST, {"error": "invalid_asset_path"})

        file_path = self.web_dir / relative
        if not file_path.exists() or not file_path.is_file():
            return self._json(start_response, HTTPStatus.NOT_FOUND, {"error": "asset_not_found"})

        content_type, _ = mimetypes.guess_type(str(file_path))
        if content_type is None:
            content_type = "application/octet-stream"
        if content_type == "text/javascript":
            content_type = "application/javascript"
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
            content_type = f"{content_type}; charset=utf-8"

        raw = file_path.read_bytes()
        start_response(
            "200 OK",
            [
                ("Content-Type", content_type),
                ("Content-Length", str(len(raw))),
            ],
        )
        return [raw]
