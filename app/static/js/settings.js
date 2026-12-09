import { apiFetch, getLLMSettings, readError, saveLLMSettings } from "./api.js";

export function initSettings({ onChanged }) {
  const form = document.getElementById("settings-form");
  const providerSel = document.getElementById("st-provider");
  const baseUrlWrap = document.getElementById("st-base-url-wrap");
  const baseUrlInp = document.getElementById("st-base-url");
  const modelInp = document.getElementById("st-model");
  const keyInp = document.getElementById("st-key");
  const keyStateEl = document.getElementById("st-key-state");
  const clearKeyBtn = document.getElementById("st-clear-key");
  const testBtn = document.getElementById("st-test-btn");
  const statusEl = document.getElementById("settings-status");
  const errEl = document.getElementById("settings-error");

  let defaults = {};

  function syncProviderUI(applyDefaultModel = false) {
    const prov = providerSel.value || "gemini";
    const def = defaults[prov] || {};
    baseUrlWrap.hidden = prov !== "openai";
    if (applyDefaultModel) {
      modelInp.value = def.model || "";
      baseUrlInp.value = def.base_url || "";
    }
  }

  function refreshKeyIndicator() {
    const saved = getLLMSettings();
    keyInp.value = "";
    if (saved.api_key) {
      keyStateEl.textContent = "A key is saved in this browser (hidden for security). Enter a new key above to replace it.";
      clearKeyBtn.hidden = false;
    } else {
      keyStateEl.textContent = "No browser key saved. Cutroom will use the server default from .env if configured.";
      clearKeyBtn.hidden = true;
    }
  }

  providerSel.addEventListener("change", () => {
    syncProviderUI(true);
  });

  clearKeyBtn.addEventListener("click", () => {
    const cur = getLLMSettings();
    saveLLMSettings({ ...cur, api_key: "" });
    refreshKeyIndicator();
    statusEl.textContent = "Saved browser key cleared.";
    statusEl.hidden = false;
    errEl.hidden = true;
    if (onChanged) onChanged();
  });

  testBtn.addEventListener("click", async () => {
    errEl.hidden = true;
    statusEl.hidden = true;
    const saved = getLLMSettings();
    const candidateKey = keyInp.value.trim() || saved.api_key || "";
    if (!candidateKey) {
      errEl.textContent = "Enter an API key first to test it.";
      errEl.hidden = false;
      return;
    }
    testBtn.disabled = true;
    testBtn.textContent = "Testing...";
    try {
      const resp = await apiFetch("/api/llm/test", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-LLM-Key": candidateKey,
        },
        body: JSON.stringify({
          provider: providerSel.value,
          model: modelInp.value.trim(),
          base_url: baseUrlInp.value.trim(),
        }),
      });
      if (!resp.ok) {
        errEl.textContent = await readError(resp);
        errEl.hidden = false;
        return;
      }
      const res = await resp.json();
      statusEl.textContent = `Key works (${res.provider}, ${res.model}).`;
      statusEl.hidden = false;
    } catch (err) {
      errEl.textContent = err.message || "Could not test key.";
      errEl.hidden = false;
    } finally {
      testBtn.disabled = false;
      testBtn.textContent = "Test key";
    }
  });

  form.addEventListener("submit", (ev) => {
    ev.preventDefault();
    errEl.hidden = true;
    statusEl.hidden = true;
    const prev = getLLMSettings();
    const nextKey = keyInp.value.trim() || prev.api_key || "";
    saveLLMSettings({
      provider: providerSel.value,
      model: modelInp.value.trim(),
      base_url: baseUrlInp.value.trim(),
      api_key: nextKey,
    });
    refreshKeyIndicator();
    statusEl.textContent = "Settings saved in this browser.";
    statusEl.hidden = false;
    if (onChanged) onChanged();
  });

  async function refresh() {
    errEl.hidden = true;
    statusEl.hidden = true;
    const resp = await apiFetch("/api/llm/defaults");
    if (resp.ok) {
      defaults = await resp.json();
      providerSel.replaceChildren();
      for (const [id, info] of Object.entries(defaults)) {
        const opt = document.createElement("option");
        opt.value = id;
        opt.textContent = info.label;
        providerSel.appendChild(opt);
      }
    }
    const saved = getLLMSettings();
    if (saved.provider && defaults[saved.provider]) {
      providerSel.value = saved.provider;
    } else if (defaults.gemini) {
      providerSel.value = "gemini";
    }
    const def = defaults[providerSel.value] || {};
    modelInp.value = saved.model || def.model || "";
    baseUrlInp.value = saved.base_url || def.base_url || "";
    syncProviderUI(false);
    refreshKeyIndicator();
  }

  return { refresh };
}
