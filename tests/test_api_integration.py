import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

from avatar_ai.api import AvatarAPI
from avatar_ai.models import Avatar
from avatar_ai.persistent_service import PersistentChatService
from avatar_ai.persistence import SQLiteRepository


class APIRoutesIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        db_path = str(Path(cls.tmp.name) / "api.db")
        repo = SQLiteRepository(db_path)
        service = PersistentChatService(repository=repo)
        service.seed_avatars([
            Avatar(id="av_coach", name="Coach Ava", persona_prompt="Coach Ava", voice_id="alloy"),
        ])
        cls.app = AvatarAPI(service).app

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def _request(self, method: str, path: str, *, payload=None, headers=None):
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "CONTENT_LENGTH": str(len(body_bytes)),
            "CONTENT_TYPE": "application/json",
            "wsgi.input": io.BytesIO(body_bytes),
        }
        for key, value in (headers or {}).items():
            env_key = f"HTTP_{key.upper().replace('-', '_')}"
            environ[env_key] = value

        response_state = {}

        def start_response(status, response_headers):
            response_state["status"] = status
            response_state["headers"] = response_headers

        chunks = self.app(environ, start_response)
        raw = b"".join(chunks).decode("utf-8")
        status_code = int(response_state["status"].split()[0])
        return status_code, json.loads(raw)

    def _request_raw(self, method: str, path: str, *, query: str = "", headers=None):
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "CONTENT_LENGTH": "0",
            "wsgi.input": io.BytesIO(b""),
        }
        for key, value in (headers or {}).items():
            env_key = f"HTTP_{key.upper().replace('-', '_')}"
            environ[env_key] = value
        response_state = {}

        def start_response(status, response_headers):
            response_state["status"] = status
            response_state["headers"] = response_headers

        chunks = self.app(environ, start_response)
        raw = b"".join(chunks)
        status_code = int(response_state["status"].split()[0])
        return status_code, raw, dict(response_state["headers"])

    def test_full_chat_flow_and_voice_routes(self) -> None:
        status, user = self._request("POST", "/avatar-service/auth/signup", payload={"email": "api@example.com"})
        self.assertEqual(status, 201)
        user_id = user["id"]

        status, avatars = self._request("GET", "/avatar-service/avatars")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(avatars), 1)

        status, convo = self._request(
            "POST",
            "/avatar-service/conversations",
            payload={"avatarId": "av_coach"},
            headers={"X-User-Id": user_id},
        )
        self.assertEqual(status, 201)
        conversation_id = convo["id"]

        status, turn = self._request(
            "POST",
            f"/avatar-service/conversations/{conversation_id}/messages",
            payload={"text": "Can you help me focus?"},
            headers={"X-User-Id": user_id},
        )
        self.assertEqual(status, 201)
        self.assertEqual(turn["assistantMessage"]["role"], "assistant")

        status, convo_loaded = self._request(
            "GET",
            f"/avatar-service/conversations/{conversation_id}",
            headers={"X-User-Id": user_id},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(convo_loaded["messages"]), 2)

        audio_source = base64.b64encode(b"hello from audio").decode("ascii")
        status, stt = self._request(
            "POST",
            "/avatar-service/voice/stt",
            payload={"audioBase64": audio_source, "mimeType": "audio/wav"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(stt["text"], "hello from audio")

        status, tts = self._request(
            "POST",
            "/avatar-service/voice/tts",
            payload={"text": "hello world", "voiceId": "alloy"},
        )
        self.assertEqual(status, 200)
        decoded = base64.b64decode(tts["audioBase64"])
        self.assertIn(b"VOICE=alloy", decoded)

    def test_static_ui_assets_are_served(self) -> None:
        status, html, headers = self._request_raw("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn(b"AvatarTalk Call", html)

        status, css, headers = self._request_raw("GET", "/assets/styles.css")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/css; charset=utf-8")
        self.assertIn(b":root", css)

        status, js, headers = self._request_raw("GET", "/assets/app.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/javascript; charset=utf-8")
        self.assertIn(b"const state", js)

    def test_sse_streaming_route(self) -> None:
        status, user = self._request("POST", "/avatar-service/auth/signup", payload={"email": "sse@example.com"})
        self.assertEqual(status, 201)
        user_id = user["id"]

        status, convo = self._request(
            "POST",
            "/avatar-service/conversations",
            payload={"avatarId": "av_coach"},
            headers={"X-User-Id": user_id},
        )
        self.assertEqual(status, 201)

        text = quote("How should I begin?")
        query = f"userId={quote(user_id)}&conversationId={quote(convo['id'])}&text={text}"
        status, raw, headers = self._request_raw("GET", "/avatar-service/realtime/sse", query=query)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/event-stream")
        self.assertIn(b"event: assistant.delta", raw)
        self.assertIn(b"event: assistant.final", raw)

    def test_sse_auto_heals_stale_conversation_id(self) -> None:
        status, user = self._request("POST", "/avatar-service/auth/signup", payload={"email": "heal@example.com"})
        self.assertEqual(status, 201)
        user_id = user["id"]

        query = f"userId={quote(user_id)}&conversationId=cnv_missing123&text={quote('hello')}"
        status, raw, headers = self._request_raw("GET", "/avatar-service/realtime/sse", query=query)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/event-stream")
        self.assertIn(b"event: assistant.final", raw)

    def test_messages_auto_heals_stale_conversation_id(self) -> None:
        status, user = self._request("POST", "/avatar-service/auth/signup", payload={"email": "heal-msg@example.com"})
        self.assertEqual(status, 201)
        user_id = user["id"]

        status, payload = self._request(
            "POST",
            "/avatar-service/conversations/cnv_missing456/messages",
            payload={"text": "hello"},
            headers={"X-User-Id": user_id},
        )
        self.assertEqual(status, 201)
        self.assertIn("conversationId", payload)
        self.assertEqual(payload["assistantMessage"]["role"], "assistant")

    def test_voice_health_endpoint(self) -> None:
        status, payload = self._request("GET", "/avatar-service/voice/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertGreater(payload["bytes"], 0)
        self.assertIn(payload["mimeType"], {"audio/wav", "audio/aiff"})

    def test_ai_health_and_system_status_endpoints(self) -> None:
        status, payload = self._request("GET", "/avatar-service/ai/health")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertIn("provider", payload)

        status, payload = self._request("GET", "/avatar-service/system/status")
        self.assertEqual(status, 200)
        self.assertIn("aiProvider", payload)
        self.assertIn("ttsProvider", payload)


if __name__ == "__main__":
    unittest.main()
