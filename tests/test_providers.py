import json
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from avatar_ai.providers import OllamaChatProvider, SystemTTSProvider


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class OllamaChatProviderTests(unittest.TestCase):
    def test_complete_returns_text(self) -> None:
        provider = OllamaChatProvider(base_url="http://localhost:11434", model="llama3.2:3b")

        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse({"message": {"content": "hello there"}})):
            out = provider.complete(persona="Coach Ava", user_text="Hi")

        self.assertEqual(out.text, "hello there")
        self.assertEqual(out.emotion, "neutral")

    def test_complete_raises_on_empty_payload(self) -> None:
        provider = OllamaChatProvider()

        with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse({"message": {"content": ""}})):
            with self.assertRaises(RuntimeError):
                provider.complete(persona="Coach Ava", user_text="Hi")

    def test_complete_falls_back_to_generate_when_chat_404(self) -> None:
        provider = OllamaChatProvider(base_url="http://localhost:11434", model="llama3.2:3b")

        def fake_urlopen(req, timeout):
            del timeout
            url = req.full_url
            if url.endswith("/api/chat"):
                raise HTTPError(url=url, code=404, msg="Not Found", hdrs=None, fp=None)
            if url.endswith("/api/generate"):
                return _FakeHTTPResponse({"response": "fallback generate reply"})
            raise AssertionError(f"unexpected url {url}")

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            out = provider.complete(persona="Coach Ava", user_text="Hi")

        self.assertEqual(out.text, "fallback generate reply")
        self.assertEqual(out.emotion, "neutral")

    def test_complete_falls_back_to_openai_compatible_when_native_missing(self) -> None:
        provider = OllamaChatProvider(base_url="http://localhost:11434", model="llama3.2:3b")

        def fake_urlopen(req, timeout):
            del timeout
            url = req.full_url
            if url.endswith("/api/chat") or url.endswith("/api/generate"):
                raise HTTPError(url=url, code=404, msg="Not Found", hdrs=None, fp=None)
            if url.endswith("/v1/chat/completions"):
                return _FakeHTTPResponse({"choices": [{"message": {"content": "openai compat reply"}}]})
            raise AssertionError(f"unexpected url {url}")

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            out = provider.complete(persona="Coach Ava", user_text="Hi")

        self.assertEqual(out.text, "openai compat reply")
        self.assertEqual(out.emotion, "neutral")

    def test_base_url_normalization_strips_api_and_v1_suffix(self) -> None:
        self.assertEqual(OllamaChatProvider(base_url="http://localhost:11434/api").base_url, "http://localhost:11434")
        self.assertEqual(OllamaChatProvider(base_url="http://localhost:11434/v1").base_url, "http://localhost:11434")


class SystemTTSProviderTests(unittest.TestCase):
    def test_synthesize_returns_audio_bytes(self) -> None:
        provider = SystemTTSProvider()

        with tempfile.TemporaryDirectory() as tmp:
            out_aiff = os.path.join(tmp, "tts.aiff")
            out_wav = os.path.join(tmp, "tts.wav")

            def fake_run(cmd, check, capture_output, text):
                del check, capture_output, text
                if cmd[0] == "say":
                    path = cmd[4]
                    with open(path, "wb") as f:
                        f.write(b"FAKE_AIFF")
                elif cmd[0] == "afconvert":
                    path = cmd[-1]
                    with open(path, "wb") as f:
                        f.write(b"FAKE_WAV")

            with patch("subprocess.run", side_effect=fake_run):
                with patch("tempfile.NamedTemporaryFile") as named_tmp:
                    class _Tmp:
                        def __init__(self, name):
                            self.name = name
                        def __enter__(self):
                            return self
                        def __exit__(self, exc_type, exc, tb):
                            return False
                    named_tmp.side_effect = [_Tmp(out_aiff), _Tmp(out_wav)]
                    with patch("shutil.which", return_value="/usr/bin/afconvert"):
                        out = provider.synthesize(text="hello", voice_id="alloy")

        self.assertEqual(out.mime_type, "audio/wav")
        self.assertEqual(out.audio_bytes, b"FAKE_WAV")


if __name__ == "__main__":
    unittest.main()
