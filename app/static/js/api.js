const PASSCODE_KEY = "cutroom_passcode";
const LLM_SETTINGS_KEY = "cutroom_llm_settings";

let _passcodeRequester = null;

export function getLLMSettings() {
  try {
    const raw = window.localStorage.getItem(LLM_SETTINGS_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function saveLLMSettings(cfg) {
  window.localStorage.setItem(LLM_SETTINGS_KEY, JSON.stringify(cfg || {}));
}

export function llmHeaders() {
  const s = getLLMSettings();
  if (!s.api_key) return {};
  const h = {
    "X-LLM-Key": s.api_key,
    "X-LLM-Provider": s.provider || "gemini",
  };
  if (s.model) h["X-LLM-Model"] = s.model;
  if (s.base_url) h["X-LLM-Base-Url"] = s.base_url;
  return h;
}

export function setPasscodeRequester(fn) {
  _passcodeRequester = fn;
}

export function getPasscode() {
  return window.localStorage.getItem(PASSCODE_KEY) || "";
}

export function setPasscode(val) {
  if (val) {
    window.localStorage.setItem(PASSCODE_KEY, val);
  } else {
    window.localStorage.removeItem(PASSCODE_KEY);
  }
}

export async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const code = getPasscode();
  if (code) {
    headers.set("X-Passcode", code);
  }
  const resp = await fetch(url, { ...options, headers });
  if (resp.status === 401 && _passcodeRequester) {
    const entered = await _passcodeRequester();
    if (entered) {
      headers.set("X-Passcode", entered);
      return fetch(url, { ...options, headers });
    }
  }
  return resp;
}

export async function readError(resp) {
  try {
    const data = await resp.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail
        .map((e) => {
          const loc = Array.isArray(e.loc) ? e.loc.join(".") : "";
          return loc ? `${loc}: ${e.msg}` : e.msg;
        })
        .join("; ");
    }
    return JSON.stringify(data);
  } catch {
    return `Request failed (${resp.status})`;
  }
}

export function pollJob(jobId, onUpdate, intervalMs = 1000) {
  let cancelled = false;
  let timer = null;

  async function tick() {
    if (cancelled) return;
    try {
      const resp = await apiFetch(`/api/jobs/${jobId}`);
      if (!resp.ok) {
        onUpdate({ state: "failed", error: await readError(resp) });
        return;
      }
      const job = await resp.json();
      onUpdate(job);
      if (job.state === "done" || job.state === "failed") {
        return;
      }
    } catch (err) {
      onUpdate({ state: "failed", error: err.message || "Lost connection while polling job." });
      return;
    }
    if (!cancelled) {
      timer = window.setTimeout(tick, intervalMs);
    }
  }

  tick();
  return () => {
    cancelled = true;
    if (timer) window.clearTimeout(timer);
  };
}
