# Avatar AI Service

Voice-first AI avatar app with a stylized 3D character, continuous microphone listening (full-duplex style), and spoken avatar responses.

## Features
- 3D movie-style avatar renderer with live expression states
- Voice-only conversation flow (no text chat required in UI)
- Continuous listening mode with interruption (barge-in)
- Pluggable AI providers (`ollama`, `openai`, `deterministic`)
- Built-in TTS options (`system` via macOS `say`, or `mock`)
- SQLite persistence for users, conversations, and messages
- Safety checks, rate limiting, and automated tests

## Prerequisites
- OS: macOS (recommended for `TTS_PROVIDER=system`)
- Python: `3.11+` (tested on Python 3.14 in this repo)
- Browser: Chrome/Edge (best support for Web Speech API continuous recognition)
- Microphone + camera permissions allowed in browser

Optional but recommended for real AI responses:
- Ollama installed and running locally
- A pulled model (for example `llama3.2:3b`)

## Install
1. Clone repo and move into it:
```bash
git clone <your-repo-url>
cd expert
```
2. No Python package install is required for current stdlib-based backend.

## Quick Start (Recommended)
1. Start Ollama in another terminal:
```bash
ollama serve
```
2. Pull at least one model (once):
```bash
ollama pull llama3.2:3b
```
3. Start app server:
```bash
AI_PROVIDER=ollama OLLAMA_MODEL=llama3.2:3b TTS_PROVIDER=system LLM_FALLBACK_ENABLED=true PYTHONPATH=src python3 -m avatar_ai.server
```
4. Open:
- [http://127.0.0.1:8000](http://127.0.0.1:8000)

## Run Modes
### 1) Real AI (Ollama)
```bash
AI_PROVIDER=ollama OLLAMA_MODEL=llama3.2:3b TTS_PROVIDER=system PYTHONPATH=src python3 -m avatar_ai.server
```

### 2) Real AI (OpenAI)
```bash
OPENAI_API_KEY=<your_key> AI_PROVIDER=openai OPENAI_MODEL=gpt-4o-mini TTS_PROVIDER=system PYTHONPATH=src python3 -m avatar_ai.server
```

### 3) Offline deterministic mode
```bash
AI_PROVIDER=deterministic TTS_PROVIDER=system PYTHONPATH=src python3 -m avatar_ai.server
```

## Environment Variables
- `AI_PROVIDER`
  - `ollama` (default)
  - `openai`
  - `deterministic`
- `OLLAMA_BASE_URL` (default: `http://127.0.0.1:11434`)
- `OLLAMA_MODEL` (must match exactly what `ollama list` shows)
- `OPENAI_API_KEY` (required if `AI_PROVIDER=openai`)
- `OPENAI_MODEL` (default: `gpt-4o-mini`)
- `TTS_PROVIDER`
  - `system` (default, uses macOS `say` + WAV conversion)
  - `mock`
- `LLM_FALLBACK_ENABLED`
  - `true` (default): if AI provider fails, deterministic fallback is used
  - `false`: strict mode, fail fast when AI is unavailable

## How to Use the App
1. Click `Start Call`
2. Allow microphone/camera permissions
3. Click `Start Listening` (continuous mode)
4. Speak naturally
5. Avatar responds by voice
6. Speak again while avatar speaks to interrupt (barge-in)

## API Endpoints
- `POST /avatar-service/auth/signup`
- `GET /avatar-service/avatars`
- `POST /avatar-service/conversations`
- `GET /avatar-service/conversations/{conversationId}`
- `POST /avatar-service/conversations/{conversationId}/messages`
- `POST /avatar-service/voice/stt`
- `POST /avatar-service/voice/tts`
- `GET /avatar-service/voice/health`
- `GET /avatar-service/ai/health`
- `GET /avatar-service/system/status`
- `GET /avatar-service/realtime/sse` (optional path; default flow uses `/messages`)

## Health Checks
Check runtime status quickly:
```bash
curl -sS http://127.0.0.1:8000/avatar-service/system/status
curl -sS http://127.0.0.1:8000/avatar-service/ai/health
curl -sS http://127.0.0.1:8000/avatar-service/voice/health
```

Expected:
- `system/status` shows active providers
- `ai/health` returns `{"ok": true, ...}` for real AI readiness
- `voice/health` returns `{"ok": true, "bytes": >0, ...}`

## Troubleshooting
### `ollama_provider_error: ... connection refused`
- Ollama daemon is not running.
```bash
ollama serve
```

### `ollama_provider_error: {"error":"model '...' not found"}`
- Model tag mismatch. Use exact tag from `ollama list`.
```bash
ollama list
```
Then set `OLLAMA_MODEL` to an exact listed value.

### `ollama_provider_error: http_404`
- Ollama endpoint compatibility issue or base URL mismatch.
- Ensure `OLLAMA_BASE_URL=http://127.0.0.1:11434`

### No avatar voice
- Verify:
  - `TTS_PROVIDER=system`
  - macOS `say` command works
  - browser/tab is not muted
  - `GET /avatar-service/voice/health` returns `ok: true`

### Speech not recognized
- Use Chrome/Edge
- Confirm mic permission is granted
- Speak closer to mic and reduce speaker echo

## Testing
Run full test suite:
```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Notes
- Demo auth/session is relaxed: if no `X-User-Id` is provided, a demo user is used.
- UI avatar is built-in 3D rig; no external avatar media files are required.
