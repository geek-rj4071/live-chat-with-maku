import { STT_FALLBACK_LANG, STT_LANG_BY_RESPONSE_LANGUAGE } from "../config/appConfig";

export function normalizeVoiceCommand(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^a-z\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function hasSirWakePrefix(text) {
  const raw = String(text || "").trim();
  if (!raw) return false;
  const normalized = raw
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (/^(?:sp\s*)?(?:sir|sirr|ser|sar|sirji|sir ji|sirjee)\b/.test(normalized)) {
    return true;
  }
  const devanagari = raw
    .replace(/[^\u0900-\u097f\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return /^(?:एस\s*पी\s*)?सर\b/u.test(devanagari);
}

export function stripSirWakePrefix(text) {
  const raw = String(text || "").trim();
  if (!raw) return "";
  const latinStripped = raw
    .replace(/^\s*(?:sp\s*)?(?:sir|sirr|ser|sar|sirji|sir\s*ji|sirjee)\b[\s,:-]*/i, "")
    .trim();
  if (latinStripped !== raw) return latinStripped;
  return raw.replace(/^\s*(?:एस\s*पी\s*)?सर\b[\s,:-]*/u, "").trim();
}

export function normalizeUtteranceForCompare(text) {
  return String(text || "")
    .toLowerCase()
    .replace(/[^a-z0-9\u0900-\u097f\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function resolveSttLanguage(responseLanguage) {
  const key = String(responseLanguage || "").toLowerCase().trim();
  return STT_LANG_BY_RESPONSE_LANGUAGE[key] || STT_FALLBACK_LANG;
}

export function isStopCommand(text) {
  const cmd = normalizeVoiceCommand(text);
  if (!cmd) return false;
  const words = cmd.split(" ").filter(Boolean);
  if (cmd === "stop" || cmd === "stop now" || cmd === "pause" || cmd === "mute" || cmd === "silence") {
    return true;
  }
  if (cmd.startsWith("stop ") && words.length <= 5) return true;
  if (cmd === "stop avatar" || cmd === "stop talking" || cmd === "be quiet") return true;
  if (words.length <= 7 && (words.includes("stop") || words.includes("pause") || words.includes("quiet"))) {
    return true;
  }
  return false;
}

export function inferMoodFromReply(text) {
  const t = String(text || "").toLowerCase();
  if (t.includes("i hear you") || t.includes("together") || t.includes("feel")) return "empathetic";
  if (t.includes("?") || t.includes("question")) return "curious";
  if (t.includes("let's") || t.includes("step") || t.includes("plan")) return "confident";
  return "neutral";
}

export function pickMaleBrowserVoice() {
  const synth = window.speechSynthesis;
  if (!synth) return null;
  const voices = synth.getVoices() || [];
  if (!voices.length) return null;
  const maleHints = [/alex/i, /daniel/i, /david/i, /thomas/i, /james/i, /male/i];
  const english = voices.filter((v) => String(v.lang || "").toLowerCase().startsWith("en"));
  const pool = english.length ? english : voices;
  return pool.find((v) => maleHints.some((hint) => hint.test(v.name))) || pool[0] || null;
}
