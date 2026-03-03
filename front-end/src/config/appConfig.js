export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/avatar-service").replace(/\/+$/, "");

export const TEACHER_NAME = "SP Sir";
export const AI_HEALTH_CACHE_MS = 180000;
export const RESPONSE_DELAY_MS = 5000;
export const STT_DUPLICATE_WINDOW_MS = 25000;
export const STT_FALLBACK_LANG = "en-IN";

export const STT_LANG_BY_RESPONSE_LANGUAGE = {
  english: "en-IN",
  hinglish: "en-IN",
  hindi: "hi-IN",
};

export const RESPONSE_LANGUAGE_OPTIONS = [
  { value: "english", label: "English" },
  { value: "hinglish", label: "Hinglish (Hindi + English)" },
  { value: "hindi", label: "Hindi" },
];
