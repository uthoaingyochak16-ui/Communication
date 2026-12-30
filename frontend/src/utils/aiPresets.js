// AI providers the app can use (one key serves the AI chat, the Social auto-reply and the AI agent's tasks).
// `keyUrl`: where an admin gets an API key for that provider.
export const SERVICE_PRESETS = [
  {
    id: "anthropic", label: "Anthropic", provider: "anthropic", endpoint: "https://api.anthropic.com",
    models: [
      { id: "claude-haiku-4-5-20251001", label: "Claude Haiku 4.5 — দ্রুত (ডিফল্ট)" },
      { id: "claude-sonnet-4-5-20250929", label: "Claude Sonnet 4.5 — ভারসাম্যপূর্ণ" },
      { id: "claude-opus-4-1-20250805", label: "Claude Opus 4.1 — উচ্চ মান" },
    ],
  },
  {
    id: "openai", label: "OpenAI", provider: "openai_compatible", endpoint: "https://api.openai.com/v1",
    models: [
      { id: "gpt-5-nano", label: "GPT-5 Nano — দ্রুত (ডিফল্ট)" },
      { id: "gpt-5-mini", label: "GPT-5 Mini — ভারসাম্যপূর্ণ" },
      { id: "gpt-5.1", label: "GPT-5.1 — উচ্চ মান" },
    ],
  },
  {
    id: "gemini", label: "Google Gemini", provider: "gemini", endpoint: "https://generativelanguage.googleapis.com/v1beta",
    models: [
      { id: "gemini-3.1-flash-lite", label: "Gemini 3.1 Flash-Lite — দ্রুত (ডিফল্ট)" },
      { id: "gemini-3.5-flash", label: "Gemini 3.5 Flash — ভারসাম্যপূর্ণ" },
      { id: "gemini-3.1-pro-preview", label: "Gemini 3.1 Pro — উচ্চ মান (প্রিভিউ)" },
    ],
  },
  {
    id: "openrouter", label: "OpenRouter", provider: "openai_compatible", endpoint: "https://openrouter.ai/api/v1",
    models: [
      { id: "openai/gpt-5-nano", label: "GPT-5 Nano — দ্রুত (ডিফল্ট)" },
      { id: "anthropic/claude-sonnet-4.5", label: "Claude Sonnet 4.5 — ভারসাম্যপূর্ণ" },
      { id: "openai/gpt-5.1", label: "GPT-5.1 — উচ্চ মান" },
    ],
  },
  {
    id: "groq", label: "Groq", provider: "openai_compatible", endpoint: "https://api.groq.com/openai/v1",
    models: [
      { id: "openai/gpt-oss-20b", label: "GPT-OSS 20B — দ্রুত (ডিফল্ট)" },
      { id: "qwen/qwen3.6-27b", label: "Qwen 3.6 27B — ভারসাম্যপূর্ণ" },
      { id: "openai/gpt-oss-120b", label: "GPT-OSS 120B — উচ্চ মান" },
    ],
  },
  {
    id: "deepseek", label: "DeepSeek", provider: "openai_compatible", endpoint: "https://api.deepseek.com/v1",
    models: [
      { id: "deepseek-chat", label: "DeepSeek Chat — দ্রুত (ডিফল্ট)" },
      { id: "deepseek-reasoner", label: "DeepSeek Reasoner — উচ্চ মান" },
    ],
  },
  {
    id: "mistral", label: "Mistral", provider: "openai_compatible", endpoint: "https://api.mistral.ai/v1",
    models: [
      { id: "mistral-small-latest", label: "Mistral Small — দ্রুত (ডিফল্ট)" },
      { id: "mistral-medium-latest", label: "Mistral Medium — ভারসাম্যপূর্ণ" },
      { id: "mistral-large-latest", label: "Mistral Large — উচ্চ মান" },
    ],
  },
  {
    id: "together", label: "Together AI", provider: "openai_compatible", endpoint: "https://api.together.xyz/v1",
    models: [
      { id: "meta-llama/Llama-3.3-70B-Instruct-Turbo", label: "Llama 3.3 70B Turbo (ডিফল্ট)" },
      { id: "deepseek-ai/DeepSeek-R1", label: "DeepSeek R1 — যুক্তিনির্ভর" },
    ],
  },
  {
    id: "ollama", label: "Ollama (লোকাল)", provider: "openai_compatible", endpoint: "http://localhost:11434/v1",
    models: [
      { id: "llama3.2", label: "Llama 3.2 (ডিফল্ট)" },
      { id: "qwen3", label: "Qwen 3" },
      { id: "gemma3", label: "Gemma 3" },
    ],
  },
  { id: "custom", label: "কাস্টম API", provider: "openai_compatible", endpoint: "", models: [] },
];

export const KEY_URLS = {
  anthropic: "https://console.anthropic.com/settings/keys",
  openai: "https://platform.openai.com/api-keys",
  gemini: "https://aistudio.google.com/app/apikey",
  openrouter: "https://openrouter.ai/settings/keys",
  groq: "https://console.groq.com/keys",
  deepseek: "https://platform.deepseek.com/api_keys",
  mistral: "https://console.mistral.ai/api-keys",
  together: "https://api.together.ai/settings/api-keys",
};

/** The preset a saved config belongs to (by provider + endpoint), else the custom one. */
export function presetFor(config) {
  return SERVICE_PRESETS.find((p) => p.provider === config?.provider && p.endpoint === config?.endpoint)
    || SERVICE_PRESETS.find((p) => p.id === "custom");
}
