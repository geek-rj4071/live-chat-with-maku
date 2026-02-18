const state = {
  userId: "",
  conversationId: "",
  selectedAvatarId: "",
  selectedVoiceId: "alloy",
  selectedAvatarName: "Avatar",
  muted: false,
  callActive: false,
  mediaStream: null,
  speakingTimer: null,
  processingTurn: false,
  listeningActive: false,
  speechRecognition: null,
  pendingUserText: "",
  lastAssistantText: "",
  useBrowserStt: Boolean(window.SpeechRecognition || window.webkitSpeechRecognition),
  useSseStreaming: false,
  preferBrowserTts: false,
  currentMood: "neutral",
};
const API_BASE = "/avatar-service";

const ui = {
  signupForm: document.getElementById("signup-form"),
  emailInput: document.getElementById("email-input"),
  userId: document.getElementById("user-id"),
  conversationId: document.getElementById("conversation-id"),
  refreshAvatars: document.getElementById("refresh-avatars"),
  avatarGrid: document.getElementById("avatar-grid"),
  avatarTitle: document.getElementById("avatar-title"),
  callStatus: document.getElementById("call-status"),
  startCall: document.getElementById("start-call"),
  endCall: document.getElementById("end-call"),
  muteMic: document.getElementById("mute-mic"),
  testVoice: document.getElementById("test-voice"),
  holdToTalk: document.getElementById("hold-to-talk"),
  talkHint: document.getElementById("talk-hint"),
  localVideo: document.getElementById("local-video"),
  liveCaption: document.getElementById("live-caption"),
  audioPlayer: document.getElementById("audio-player"),
  avatarRig: document.getElementById("avatar-rig"),
  expressionChip: document.getElementById("expression-chip"),
  toast: document.getElementById("toast"),
};

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.userId) headers["X-User-Id"] = state.userId;

  const response = await fetch(path, { ...options, headers });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `Request failed (${response.status})`);
  return body;
}

function showToast(message) {
  ui.toast.textContent = message;
  ui.toast.classList.add("show");
  window.setTimeout(() => ui.toast.classList.remove("show"), 2200);
}

function setCallStatus(text) {
  ui.callStatus.textContent = text;
}

function setAvatarSpeaking(speaking) {
  ui.avatarRig.classList.toggle("speaking", speaking);
}

function setAvatarMood(mood) {
  const allowed = ["neutral", "thinking", "empathetic", "curious", "confident"];
  const next = allowed.includes(mood) ? mood : "neutral";
  state.currentMood = next;
  ui.avatarRig.classList.remove("mood-neutral", "mood-thinking", "mood-empathetic", "mood-curious", "mood-confident");
  ui.avatarRig.classList.add(`mood-${next}`);
  ui.expressionChip.textContent = next;
}

function inferMoodFromReply(text) {
  const t = text.toLowerCase();
  if (t.includes("i hear you") || t.includes("together") || t.includes("feel")) return "empathetic";
  if (t.includes("?") || t.includes("question")) return "curious";
  if (t.includes("let's") || t.includes("step") || t.includes("plan")) return "confident";
  return "neutral";
}

function pulseAvatarForAudio() {
  if (state.currentMood === "thinking") setAvatarMood("confident");
  setAvatarSpeaking(true);
  clearInterval(state.speakingTimer);
  state.speakingTimer = window.setInterval(() => {}, 120);
}

function stopAvatarPulse() {
  clearInterval(state.speakingTimer);
  state.speakingTimer = null;
  setAvatarSpeaking(false);
  if (state.currentMood !== "thinking") setAvatarMood("neutral");
}

function interruptAvatarPlayback() {
  window.speechSynthesis?.cancel();
  if (!ui.audioPlayer.paused) {
    ui.audioPlayer.pause();
    ui.audioPlayer.currentTime = 0;
  }
  stopAvatarPulse();
  setAvatarMood("curious");
}

function speakWithBrowserVoice(text) {
  return new Promise((resolve, reject) => {
    const synth = window.speechSynthesis;
    if (!synth) {
      reject(new Error("browser_tts_unavailable"));
      return;
    }
    synth.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1;
    utter.pitch = 1;
    utter.volume = 1;
    utter.onstart = () => {
      pulseAvatarForAudio();
    };
    utter.onend = () => {
      stopAvatarPulse();
      resolve();
    };
    utter.onerror = () => {
      stopAvatarPulse();
      reject(new Error("browser_tts_failed"));
    };
    synth.speak(utter);
  });
}

function getSpeechRecognitionCtor() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

async function signup(email) {
  const user = await api(`${API_BASE}/auth/signup`, {
    method: "POST",
    body: JSON.stringify({ email }),
  });
  state.userId = user.id;
  ui.userId.textContent = state.userId;
}

async function loadAvatars() {
  const avatars = await api(`${API_BASE}/avatars`, { method: "GET" });
  if (!avatars.length) return;

    if (!state.selectedAvatarId) {
    state.selectedAvatarId = avatars[0].id;
    state.selectedVoiceId = avatars[0].voiceId;
    state.selectedAvatarName = avatars[0].name;
    ui.avatarTitle.textContent = avatars[0].name;
    setAvatarMood("neutral");
  }

  ui.avatarGrid.innerHTML = "";
  avatars.forEach((avatar) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `avatar-card ${state.selectedAvatarId === avatar.id ? "active" : ""}`;
    card.innerHTML = `<div class="avatar-name">${avatar.name}</div><div class="avatar-meta">Voice: ${avatar.voiceId}</div>`;
    card.addEventListener("click", async () => {
      state.selectedAvatarId = avatar.id;
      state.selectedVoiceId = avatar.voiceId;
      state.selectedAvatarName = avatar.name;
      ui.avatarTitle.textContent = avatar.name;
      setAvatarMood("neutral");
      if (state.userId) await createConversation();
      await loadAvatars();
    });
    ui.avatarGrid.appendChild(card);
  });
}

async function createConversation() {
  const convo = await api(`${API_BASE}/conversations`, {
    method: "POST",
    body: JSON.stringify({ avatarId: state.selectedAvatarId }),
  });
  state.conversationId = convo.id;
  ui.conversationId.textContent = convo.id;
}

async function ensureCallContext() {
  if (!state.conversationId) await createConversation();
}

async function ensureGuestSession() {
  if (state.userId) return;
  const guestEmail = `guest-${Date.now()}@local.dev`;
  await signup(guestEmail);
}

async function ensureAiReady() {
  const status = await api(`${API_BASE}/system/status`, { method: "GET" });
  const aiHealth = await api(`${API_BASE}/ai/health`, { method: "GET" });
  if (!aiHealth.ok) {
    throw new Error(`AI unavailable (${status.aiProvider}): ${aiHealth.error || "unknown"}`);
  }
  setCallStatus(`ai:${status.aiProvider} / tts:${status.ttsProvider}`);
}

async function startCall() {
  await ensureCallContext();
  await ensureAiReady();
  if (state.callActive) return;

  state.mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: true });
  ui.localVideo.srcObject = state.mediaStream;
  state.callActive = true;
  setAvatarMood("neutral");
  showToast("Call started");

  if (!state.useBrowserStt) {
    ui.talkHint.textContent = "SpeechRecognition not supported in this browser";
    return;
  }

  await startContinuousListening();
}

function endCall() {
  state.callActive = false;
  stopContinuousListening();
  interruptAvatarPlayback();
  if (state.mediaStream) {
    state.mediaStream.getTracks().forEach((t) => t.stop());
    state.mediaStream = null;
  }
  ui.localVideo.srcObject = null;
  setCallStatus("ended");
  ui.talkHint.textContent = "Continuous listening is off";
}

async function synthesizeAndPlay(text) {
  if (state.muted || !text.trim()) {
    setAvatarSpeaking(false);
    return;
  }

  state.lastAssistantText = text;
  if (state.preferBrowserTts) {
    try {
      await speakWithBrowserVoice(text);
      return;
    } catch (err) {
      // continue
    }
  }

  try {
    const tts = await api(`${API_BASE}/voice/tts`, {
      method: "POST",
      body: JSON.stringify({ text, voiceId: state.selectedVoiceId || "alloy" }),
    });
    ui.audioPlayer.src = `data:${tts.mimeType};base64,${tts.audioBase64}`;
    pulseAvatarForAudio();
    await ui.audioPlayer.play();
  } catch (err) {
    await speakWithBrowserVoice(text);
  }
}

function isConversationOrUserError(errorMessage) {
  return errorMessage.includes("conversation_not_found") || errorMessage.includes("user_not_found");
}

async function sendTurnFallback(userText) {
  try {
    return await api(`${API_BASE}/conversations/${state.conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text: userText }),
    });
  } catch (err) {
    if (!isConversationOrUserError(String(err.message || err))) {
      throw err;
    }
    await ensureGuestSession();
    await createConversation();
    return api(`${API_BASE}/conversations/${state.conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text: userText }),
    });
  }
}

async function runTurn(userText) {
  const clean = userText.trim();
  if (!clean) return;

  if (state.processingTurn) {
    state.pendingUserText = clean;
    return;
  }

  state.processingTurn = true;
  setAvatarMood("thinking");
  ui.liveCaption.textContent = "Avatar is thinking...";

  try {
    const turn = await sendTurnFallback(clean);
    const finalText = turn.assistantMessage?.text || "";
    setAvatarMood(inferMoodFromReply(finalText));
    ui.liveCaption.textContent = "Avatar is speaking...";
    await synthesizeAndPlay(finalText);
    ui.liveCaption.textContent = "Voice-only mode: avatar responses are spoken.";
  } catch (err) {
    showToast(err.message);
  } finally {
    state.processingTurn = false;
    if (state.pendingUserText) {
      const queued = state.pendingUserText;
      state.pendingUserText = "";
      await runTurn(queued);
    }
  }
}

function isLikelyEcho(text) {
  const userText = text.toLowerCase().trim();
  const assistant = state.lastAssistantText.toLowerCase().trim();
  if (!assistant || userText.length < 8) return false;
  return assistant.includes(userText) || userText.includes(assistant.slice(0, 30));
}

function stopContinuousListening() {
  state.listeningActive = false;
  if (state.speechRecognition) {
    state.speechRecognition.onend = null;
    state.speechRecognition.onerror = null;
    state.speechRecognition.onresult = null;
    try {
      state.speechRecognition.stop();
    } catch (_err) {
      // no-op
    }
    state.speechRecognition = null;
  }
  ui.holdToTalk.classList.remove("recording");
  ui.holdToTalk.textContent = "Start Listening";
}

function startRecognitionSession() {
  const Ctor = getSpeechRecognitionCtor();
  if (!Ctor) {
    throw new Error("SpeechRecognition not supported");
  }

  const recognition = new Ctor();
  recognition.lang = "en-US";
  recognition.interimResults = true;
  recognition.continuous = true;

  recognition.onresult = (event) => {
    let finalText = "";
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const result = event.results[i];
      if (result.isFinal) {
        finalText += result[0].transcript;
      }
    }
    const text = finalText.trim();
    if (!text || state.muted || !state.callActive) return;

    if (isLikelyEcho(text)) {
      return;
    }

    // Full-duplex barge-in: user speech interrupts avatar output immediately.
    interruptAvatarPlayback();
    ui.talkHint.textContent = "you are speaking...";
    runTurn(text);
  };

  recognition.onerror = () => {
    if (!state.callActive || !state.listeningActive) return;
    ui.talkHint.textContent = "listening recovered";
  };

  recognition.onend = () => {
    if (!state.callActive || !state.listeningActive) return;
    // Keep continuous listening alive.
    startRecognitionSession();
  };

  state.speechRecognition = recognition;
  recognition.start();
}

async function startContinuousListening() {
  if (!state.callActive) {
    showToast("Start call first");
    return;
  }
  if (!state.useBrowserStt) {
    showToast("SpeechRecognition unavailable");
    return;
  }
  if (state.listeningActive) return;

  state.listeningActive = true;
  ui.holdToTalk.classList.add("recording");
  ui.holdToTalk.textContent = "Stop Listening";
  ui.talkHint.textContent = "continuous listening on";
  startRecognitionSession();
}

function toggleContinuousListening() {
  if (state.listeningActive) {
    stopContinuousListening();
    ui.talkHint.textContent = "Continuous listening is off";
    return;
  }
  startContinuousListening().catch((err) => {
    state.listeningActive = false;
    ui.holdToTalk.classList.remove("recording");
    ui.holdToTalk.textContent = "Start Listening";
    showToast(err.message);
  });
}

function toggleMute() {
  state.muted = !state.muted;
  ui.muteMic.textContent = state.muted ? "Unmute Mic" : "Mute Mic";
  if (state.mediaStream) {
    state.mediaStream.getAudioTracks().forEach((track) => {
      track.enabled = !state.muted;
    });
  }
}

ui.signupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await signup(ui.emailInput.value.trim());
    await createConversation();
    showToast("Session ready");
  } catch (err) {
    showToast(err.message);
  }
});

ui.refreshAvatars.addEventListener("click", async () => {
  try {
    await loadAvatars();
  } catch (err) {
    showToast(err.message);
  }
});

ui.startCall.addEventListener("click", async () => {
  try {
    await startCall();
  } catch (err) {
    showToast(err.message);
  }
});

ui.endCall.addEventListener("click", endCall);
ui.muteMic.addEventListener("click", toggleMute);
ui.holdToTalk.addEventListener("click", toggleContinuousListening);
ui.testVoice.addEventListener("click", async () => {
  try {
    await synthesizeAndPlay("Hello. Full duplex voice test is active.");
    showToast("Voice test played");
  } catch (err) {
    showToast(`Voice failed: ${err.message}`);
  }
});

ui.audioPlayer.addEventListener("ended", stopAvatarPulse);

(async function boot() {
  try {
    await ensureGuestSession();
    await loadAvatars();
    if (!state.conversationId && state.selectedAvatarId) {
      await createConversation();
    }
    await ensureAiReady();
    setAvatarMood("neutral");
  } catch (err) {
    showToast(`Boot failed: ${err.message}`);
  }
})();
