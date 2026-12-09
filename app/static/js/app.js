import { apiFetch, getLLMSettings, llmHeaders, pollJob, readError, setPasscode, setPasscodeRequester } from "./api.js";
import { initBrands } from "./brands.js";
import { renderEditor } from "./editor.js";
import { initLibrary } from "./library.js";
import { initSettings } from "./settings.js";
import { estimateSceneTimings, renderLegend, renderStrip } from "./strip.js";

const state = {
  brands: [],
  voices: [],
  styles: [],
  health: { ok: true, llm: null, voice_model: true, passcode_required: false },
  brandId: "jugnu",
  duration: 45,
  format: "portrait",
  safeZone: "social",
  style: "clear",
  intensities: [],
  intensity: "standard",
  fps: "auto",
  voice: "af_heart",
  lastPlanLLM: { provider: "", model: "" },
  storyboard: null,
  selectedScene: 0,
  stripMode: "idle", // idle | planning | rendering | scrubber
  renderProgress: 0,
  stageLabel: "",
  queuePosition: 0,
  renderedVideoId: null,
  stopPoll: null,
};

const els = {
  views: {
    "/": document.getElementById("view-workspace"),
    "/library": document.getElementById("view-library"),
    "/brands": document.getElementById("view-brands"),
    "/settings": document.getElementById("view-settings"),
  },
  navLinks: document.querySelectorAll(".topnav a[data-nav]"),
  passcodeBtn: document.getElementById("passcode-btn"),
  passcodeDialog: document.getElementById("passcode-dialog"),
  passcodeForm: document.getElementById("passcode-form"),
  passcodeInput: document.getElementById("passcode-input"),
  passcodeCancel: document.getElementById("passcode-cancel"),
  healthBanner: document.getElementById("health-banner"),
  healthText: document.getElementById("health-text"),
  loadExampleBanner: document.getElementById("load-example-banner"),
  loadExampleLink: document.getElementById("load-example-link"),
  brandSelect: document.getElementById("brand-select"),
  contentInput: document.getElementById("content-input"),
  voiceSelect: document.getElementById("voice-select"),
  planForm: document.getElementById("plan-form"),
  planBtn: document.getElementById("plan-btn"),
  planError: document.getElementById("plan-error"),
  phoneFrame: document.getElementById("phone-frame"),
  previewVideo: document.getElementById("preview-video"),
  previewEmpty: document.getElementById("preview-empty"),
  previewMeta: document.getElementById("preview-meta"),
  previewTitle: document.getElementById("preview-title"),
  previewBadges: document.getElementById("preview-badges"),
  styleSeg: document.getElementById("style-seg"),
  styleDesc: document.getElementById("style-desc"),
  intensitySeg: document.getElementById("intensity-seg"),
  intensityDesc: document.getElementById("intensity-desc"),
  fpsSeg: document.getElementById("fps-seg"),
  fpsDesc: document.getElementById("fps-desc"),
  previewCopyBtn: document.getElementById("preview-copy-btn"),
  previewDownloadBtn: document.getElementById("preview-download-btn"),
  previewShareLink: document.getElementById("preview-share-link"),
  stripTrack: document.getElementById("strip-track"),
  stripRuler: document.getElementById("strip-ruler"),
  stripTotal: document.getElementById("strip-total"),
  stripStatus: document.getElementById("strip-status"),
  playhead: document.getElementById("playhead"),
  playheadLabel: document.getElementById("playhead-label"),
  stripLegend: document.getElementById("strip-legend"),
  editorTitle: document.getElementById("editor-title"),
  voiceMeter: document.getElementById("voice-meter"),
  editorBody: document.getElementById("editor-body"),
  makeVideoBtn: document.getElementById("make-video-btn"),
  renderError: document.getElementById("render-error"),
};

function requestPasscode() {
  return new Promise((resolve) => {
    els.passcodeInput.value = "";
    const cleanup = () => {
      els.passcodeForm.removeEventListener("submit", onSubmit);
      els.passcodeCancel.removeEventListener("click", onCancel);
    };
    const onSubmit = (ev) => {
      ev.preventDefault();
      const code = els.passcodeInput.value.trim();
      setPasscode(code);
      cleanup();
      els.passcodeDialog.close();
      resolve(code);
    };
    const onCancel = () => {
      cleanup();
      els.passcodeDialog.close();
      resolve("");
    };
    els.passcodeForm.addEventListener("submit", onSubmit);
    els.passcodeCancel.addEventListener("click", onCancel);
    els.passcodeDialog.showModal();
  });
}

setPasscodeRequester(requestPasscode);
els.passcodeBtn.addEventListener("click", () => requestPasscode());

function activeBrand() {
  return state.brands.find((b) => b.id === state.brandId) || state.brands[0] || null;
}

function setPreviewVideo({ url, format = "portrait", title = "", shareUrl = "", videoId = null, styleLabel = "", intensityLabel = "", llmProvider = "", llmModel = "" }) {
  els.phoneFrame.className = `phone-frame ${format}`;
  if (!url) {
    els.previewVideo.hidden = true;
    els.previewVideo.removeAttribute("src");
    els.previewEmpty.hidden = false;
    els.previewMeta.hidden = true;
    return;
  }
  els.previewEmpty.hidden = true;
  els.previewVideo.hidden = false;
  if (els.previewVideo.getAttribute("src") !== url) {
    els.previewVideo.src = url;
  }
  state.renderedVideoId = videoId;
  els.previewBadges.replaceChildren();
  if (styleLabel) {
    const pill = document.createElement("span");
    pill.className = "meta-pill";
    pill.textContent = `Style: ${styleLabel}`;
    els.previewBadges.appendChild(pill);
  }
  if (intensityLabel) {
    const pill = document.createElement("span");
    pill.className = "meta-pill";
    pill.textContent = `Intensity: ${intensityLabel}`;
    els.previewBadges.appendChild(pill);
  }
  if (llmProvider || llmModel) {
    const pill = document.createElement("span");
    pill.className = "meta-pill";
    pill.textContent = [llmProvider, llmModel].filter(Boolean).join(" / ");
    els.previewBadges.appendChild(pill);
  }
  if (shareUrl) {
    els.previewMeta.hidden = false;
    els.previewTitle.textContent = title || "Rendered video";
    els.previewDownloadBtn.href = url;
    els.previewDownloadBtn.download = `${videoId || "cutroom"}.mp4`;
    els.previewShareLink.href = shareUrl;
    els.previewShareLink.hidden = false;
    els.previewCopyBtn.hidden = false;
  } else {
    els.previewMeta.hidden = false;
    els.previewTitle.textContent = title || "Example preview";
    els.previewDownloadBtn.href = url;
    els.previewDownloadBtn.download = "jugnu-example.mp4";
    els.previewShareLink.hidden = true;
    els.previewCopyBtn.hidden = true;
  }
}

els.previewCopyBtn.addEventListener("click", async () => {
  const shareHref = els.previewShareLink.getAttribute("href");
  if (!shareHref || shareHref === "#") return;
  const abs = new URL(shareHref, window.location.origin).href;
  try {
    await navigator.clipboard.writeText(abs);
    els.previewCopyBtn.textContent = "Link copied";
    window.setTimeout(() => { els.previewCopyBtn.textContent = "Copy link"; }, 2000);
  } catch {
    window.prompt("Copy link:", abs);
  }
});

function refreshStrip({ reveal = false } = {}) {
  renderStrip({
    trackEl: els.stripTrack,
    rulerEl: els.stripRuler,
    totalEl: els.stripTotal,
    statusEl: els.stripStatus,
    playheadEl: els.playhead,
    playheadLabelEl: els.playheadLabel,
    storyboard: state.storyboard,
    selectedIndex: state.selectedScene,
    mode: state.stripMode,
    progress: state.renderProgress,
    stageLabel: state.stageLabel,
    queuePosition: state.queuePosition,
    reveal,
    targetDuration: state.duration,
    onSelect: (idx, t0) => {
      state.selectedScene = idx;
      if (!els.previewVideo.hidden && els.previewVideo.readyState >= 1) {
        els.previewVideo.currentTime = t0;
      }
      refreshStrip();
      refreshEditor();
    },
    onOpenEditor: (idx, t0) => {
      state.selectedScene = idx;
      if (!els.previewVideo.hidden && els.previewVideo.readyState >= 1) {
        els.previewVideo.currentTime = t0;
      }
      refreshStrip();
      refreshEditor({ focusFirst: true });
    },
  });
}

function refreshEditor({ focusFirst = false } = {}) {
  els.makeVideoBtn.disabled = !state.storyboard || state.stripMode === "planning" || state.stripMode === "rendering";
  renderEditor({
    container: els.editorBody,
    titleEl: els.editorTitle,
    voiceMeterEl: els.voiceMeter,
    storyboard: state.storyboard,
    sceneIndex: state.selectedScene,
    brand: activeBrand(),
    targetDuration: state.duration,
    focusFirst,
    onMutate: () => refreshStrip(),
  });
}

els.previewVideo.addEventListener("timeupdate", () => {
  if (!state.storyboard || state.stripMode === "planning" || state.stripMode === "rendering") return;
  const timings = estimateSceneTimings(state.storyboard.scenes || []);
  const total = timings.reduce((acc, s) => acc + s.dur, 0);
  if (total <= 0) return;
  state.stripMode = "scrubber";
  state.renderProgress = Math.max(0, Math.min(1, els.previewVideo.currentTime / total));
  els.playhead.className = "playhead is-visible";
  els.playhead.style.left = `${(state.renderProgress * 100).toFixed(2)}%`;
});

function setSegmentActive(attr, value) {
  const prop = attr.replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
  document.querySelectorAll(`.seg-btn[data-${attr}]`).forEach((btn) => {
    const active = btn.dataset[prop] === String(value);
    btn.classList.toggle("is-active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

document.querySelectorAll(".seg-btn[data-duration]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.duration = Number(btn.dataset.duration);
    setSegmentActive("duration", state.duration);
    refreshEditor();
  });
});

document.querySelectorAll(".seg-btn[data-format]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.format = btn.dataset.format;
    setSegmentActive("format", state.format);
    if (state.storyboard) state.storyboard.format = state.format;
    if (!state.renderedVideoId) {
      els.phoneFrame.className = `phone-frame ${state.format}`;
    }
  });
});

document.querySelectorAll(".seg-btn[data-safe-zone]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.safeZone = btn.dataset.safeZone;
    setSegmentActive("safe-zone", state.safeZone);
  });
});

els.brandSelect.addEventListener("change", () => {
  state.brandId = els.brandSelect.value;
  const b = activeBrand();
  if (b?.voice) {
    state.voice = b.voice;
    els.voiceSelect.value = b.voice;
  }
  refreshEditor();
});

els.voiceSelect.addEventListener("change", () => {
  state.voice = els.voiceSelect.value;
  if (state.storyboard) {
    state.storyboard.voice = state.voice;
  }
});

async function loadExamplePlan() {
  els.planError.hidden = true;
  els.renderError.hidden = true;
  const resp = await apiFetch("/api/example/jugnu");
  if (!resp.ok) {
    els.planError.textContent = await readError(resp);
    els.planError.hidden = false;
    return;
  }
  const ex = await resp.json();
  state.brandId = ex.brand_id;
  els.brandSelect.value = ex.brand_id;
  if (ex.content) {
    els.contentInput.value = ex.content;
  }
  state.storyboard = ex.storyboard;
  state.format = ex.storyboard.format || "portrait";
  state.voice = ex.storyboard.voice || "af_heart";
  els.voiceSelect.value = state.voice;
  setSegmentActive("format", state.format);
  state.selectedScene = 0;
  state.stripMode = "idle";
  refreshStrip({ reveal: true });
  refreshEditor();
  if (ex.video_url && !state.renderedVideoId) {
    setPreviewVideo({ url: ex.video_url, format: state.format, title: "Jugnu AI example" });
  }
}

els.loadExampleBanner.addEventListener("click", loadExamplePlan);
els.loadExampleLink.addEventListener("click", loadExamplePlan);

els.planForm.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  els.planError.hidden = true;
  els.renderError.hidden = true;

  const content = els.contentInput.value.trim();
  if (!content) {
    els.planError.textContent = "Paste some product notes above before planning.";
    els.planError.hidden = false;
    return;
  }
  if (!state.health.llm && !getLLMSettings().api_key) {
    els.planError.textContent = "The planner needs an AI key. Add GEMINI_API_KEY to .env or save your own key in Settings.";
    els.planError.hidden = false;
    return;
  }

  if (state.stopPoll) state.stopPoll();
  state.stripMode = "planning";
  state.queuePosition = 0;
  els.planBtn.disabled = true;
  refreshStrip();
  refreshEditor();

  const resp = await apiFetch("/api/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...llmHeaders() },
    body: JSON.stringify({
      brand_id: state.brandId,
      content,
      duration: state.duration,
      format: state.format,
      style: state.style,
      intensity: state.intensity,
      voice: state.voice,
    }),
  });

  if (!resp.ok) {
    els.planError.textContent = await readError(resp);
    els.planError.hidden = false;
    state.stripMode = "idle";
    els.planBtn.disabled = false;
    refreshStrip();
    refreshEditor();
    return;
  }

  const { job_id } = await resp.json();
  state.stopPoll = pollJob(job_id, (job) => {
    state.queuePosition = job.queue_position || 0;
    if (job.state === "done" && job.storyboard) {
      state.storyboard = job.storyboard;
      state.lastPlanLLM = { provider: job.llm_provider || "", model: job.llm_model || "" };
      state.selectedScene = 0;
      state.stripMode = "idle";
      els.planBtn.disabled = false;
      refreshStrip({ reveal: true });
      refreshEditor();
      if (state.lastPlanLLM.provider) {
        els.stripStatus.textContent = `Planned with ${[state.lastPlanLLM.provider, state.lastPlanLLM.model].filter(Boolean).join(" / ")}`;
      }
    } else if (job.state === "failed") {
      state.stripMode = "idle";
      els.planBtn.disabled = false;
      els.planError.textContent = job.error || "Planning failed.";
      els.planError.hidden = false;
      refreshStrip();
      refreshEditor();
    } else {
      refreshStrip();
    }
  });
});

els.makeVideoBtn.addEventListener("click", async () => {
  if (!state.storyboard) return;
  els.renderError.hidden = true;
  els.planError.hidden = true;

  if (!state.health.voice_model) {
    els.renderError.textContent = "Voice model is missing. Run scripts/download_models.ps1 and restart.";
    els.renderError.hidden = false;
    return;
  }

  state.storyboard.format = state.format;
  state.storyboard.style = state.style;
  state.storyboard.intensity = state.intensity;
  state.storyboard.voice = state.voice;

  if (state.stopPoll) state.stopPoll();
  els.makeVideoBtn.disabled = true;
  els.planBtn.disabled = true;

  const resp = await apiFetch("/api/render", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      brand_id: state.brandId,
      storyboard: state.storyboard,
      safe_zone: state.safeZone,
      style: state.style,
      intensity: state.intensity,
      fps: state.fps === "auto" ? null : Number(state.fps),
      llm_provider: state.lastPlanLLM.provider || state.health.llm || "",
      llm_model: state.lastPlanLLM.model || state.health.llm_model || "",
    }),
  });

  if (!resp.ok) {
    els.renderError.textContent = await readError(resp);
    els.renderError.hidden = false;
    els.makeVideoBtn.disabled = false;
    els.planBtn.disabled = false;
    return;
  }

  const { job_id } = await resp.json();
  state.stripMode = "rendering";
  state.renderProgress = 0.02;
  state.stageLabel = "Waiting in queue";
  state.queuePosition = 0;
  refreshStrip();

  state.stopPoll = pollJob(job_id, async (job) => {
    state.queuePosition = job.queue_position || 0;
    state.stageLabel = job.stage_label || job.state;
    state.renderProgress = Number(job.progress || 0);

    if (job.state === "done" && job.video_id) {
      state.stripMode = "scrubber";
      state.renderProgress = 0;
      els.makeVideoBtn.disabled = false;
      els.planBtn.disabled = false;
      const vidResp = await apiFetch(`/api/videos/${job.video_id}`);
      if (vidResp.ok) {
        const detail = await vidResp.json();
        setPreviewVideo({
          url: detail.video_url,
          format: detail.meta.format,
          title: detail.meta.title,
          shareUrl: detail.share_url,
          videoId: detail.meta.id,
          styleLabel: detail.meta.style_label || detail.meta.style || "",
          intensityLabel: detail.meta.intensity_label || "",
          llmProvider: detail.meta.llm_provider || "",
          llmModel: detail.meta.llm_model || "",
        });
      }
      refreshStrip();
      refreshEditor();
    } else if (job.state === "failed") {
      state.stripMode = "idle";
      els.makeVideoBtn.disabled = false;
      els.planBtn.disabled = false;
      els.renderError.textContent = job.error || "Rendering failed.";
      els.renderError.hidden = false;
      refreshStrip();
      refreshEditor();
    } else {
      refreshStrip();
    }
  });
});

const libraryCtrl = initLibrary({
  onOpenStoryboard: (detail) => {
    state.brandId = detail.meta.brand;
    els.brandSelect.value = state.brandId;
    state.storyboard = detail.storyboard;
    state.format = detail.meta.format || "portrait";
    setSegmentActive("format", state.format);
    state.safeZone = detail.meta.safe_zone || "social";
    setSegmentActive("safe-zone", state.safeZone);
    state.style = detail.meta.style || detail.storyboard?.style || "clear";
    updateStyleSelection();
    state.intensity = detail.meta.intensity || detail.storyboard?.intensity || "standard";
    updateIntensitySelection();
    state.selectedScene = 0;
    state.stripMode = "scrubber";
    state.renderProgress = 0;
    setPreviewVideo({
      url: detail.video_url,
      format: detail.meta.format,
      title: detail.meta.title,
      shareUrl: detail.share_url,
      videoId: detail.meta.id,
      styleLabel: detail.meta.style_label || detail.meta.style || "",
      intensityLabel: detail.meta.intensity_label || "",
      llmProvider: detail.meta.llm_provider || "",
      llmModel: detail.meta.llm_model || "",
    });
    navigate("/");
    refreshStrip();
    refreshEditor();
  },
});

const brandsCtrl = initBrands({
  getBrands: () => state.brands,
  getVoices: () => state.voices,
  onSaved: async (saved) => {
    await loadBrands();
    state.brandId = saved.id;
    els.brandSelect.value = saved.id;
  },
});

const settingsCtrl = initSettings({
  onChanged: () => {
    refreshHealthBanner();
  },
});

function navigate(path, push = true) {
  const clean = path === "/brands" || path === "/library" || path === "/settings" ? path : "/";
  if (push && window.location.pathname !== clean) {
    window.history.pushState({}, "", clean);
  }
  for (const [route, section] of Object.entries(els.views)) {
    section.hidden = route !== clean;
  }
  els.navLinks.forEach((a) => {
    a.classList.toggle("is-current", a.dataset.nav === clean);
  });
  if (clean === "/library") {
    libraryCtrl.refresh();
  } else if (clean === "/brands") {
    brandsCtrl.refresh(state.brandId);
  } else if (clean === "/settings") {
    settingsCtrl.refresh();
  }
}

document.addEventListener("click", (ev) => {
  const link = ev.target.closest("a[data-nav]");
  if (!link) return;
  if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
  ev.preventDefault();
  navigate(link.dataset.nav);
});

window.addEventListener("popstate", () => navigate(window.location.pathname, false));

async function loadBrands() {
  const resp = await apiFetch("/api/brands");
  if (!resp.ok) return;
  state.brands = await resp.json();
  els.brandSelect.replaceChildren();
  for (const b of state.brands) {
    const opt = document.createElement("option");
    opt.value = b.id;
    opt.textContent = b.name;
    els.brandSelect.appendChild(opt);
  }
  if (!state.brands.some((b) => b.id === state.brandId) && state.brands[0]) {
    state.brandId = state.brands[0].id;
  }
  els.brandSelect.value = state.brandId;
}

async function loadVoices() {
  const resp = await apiFetch("/api/voices");
  if (!resp.ok) return;
  state.voices = await resp.json();
  els.voiceSelect.replaceChildren();
  for (const v of state.voices) {
    const opt = document.createElement("option");
    opt.value = v.id;
    opt.textContent = v.label;
    els.voiceSelect.appendChild(opt);
  }
  els.voiceSelect.value = state.voice;
}

function updateStyleSelection() {
  const active = state.styles.find((s) => s.id === state.style) || state.styles[0];
  if (active) {
    state.style = active.id;
    els.styleDesc.textContent = active.description;
  }
  els.styleSeg.querySelectorAll(".seg-btn").forEach((btn) => {
    const on = btn.dataset.style === state.style;
    btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

async function loadStyles() {
  const resp = await apiFetch("/api/styles");
  if (!resp.ok) return;
  state.styles = await resp.json();
  els.styleSeg.replaceChildren();
  for (const s of state.styles) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "seg-btn";
    btn.dataset.style = s.id;
    btn.textContent = s.label;
    btn.setAttribute("aria-pressed", s.id === state.style ? "true" : "false");
    btn.addEventListener("click", () => {
      state.style = s.id;
      if (state.storyboard) state.storyboard.style = state.style;
      updateStyleSelection();
    });
    els.styleSeg.appendChild(btn);
  }
  updateStyleSelection();
}

function updateIntensitySelection() {
  const active = state.intensities.find((s) => s.id === state.intensity) || state.intensities[0];
  if (active) {
    state.intensity = active.id;
    els.intensityDesc.textContent = active.description;
  }
  els.intensitySeg.querySelectorAll(".seg-btn").forEach((btn) => {
    const on = btn.dataset.intensity === state.intensity;
    btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
  updateFpsNote();
}

function effectiveFps() {
  if (state.fps !== "auto") return Number(state.fps);
  const active = state.intensities.find((s) => s.id === state.intensity);
  return active ? active.fps : 30;
}

function updateFpsNote() {
  setSegmentActive("fps", state.fps);
  const fps = effectiveFps();
  els.fpsDesc.textContent = fps === 60
    ? "60 fps is smoother, but renders take about twice as long."
    : "30 fps. Auto uses 60 fps for cinematic.";
}

async function loadIntensities() {
  const resp = await apiFetch("/api/intensities");
  if (!resp.ok) return;
  state.intensities = await resp.json();
  els.intensitySeg.replaceChildren();
  for (const s of state.intensities) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "seg-btn";
    btn.dataset.intensity = s.id;
    btn.textContent = s.label;
    btn.setAttribute("aria-pressed", s.id === state.intensity ? "true" : "false");
    btn.addEventListener("click", () => {
      state.intensity = s.id;
      if (state.storyboard) state.storyboard.intensity = state.intensity;
      updateIntensitySelection();
    });
    els.intensitySeg.appendChild(btn);
  }
  updateIntensitySelection();
}

els.fpsSeg.querySelectorAll(".seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.fps = btn.dataset.fps;
    updateFpsNote();
  });
});

async function loadInitialPreview() {
  const videosResp = await apiFetch("/api/videos");
  if (videosResp.ok) {
    const list = await videosResp.json();
    if (list.length) {
      const latest = list[0];
      setPreviewVideo({
        url: latest.video_url,
        format: latest.format,
        title: latest.title,
        shareUrl: latest.share_url,
        videoId: latest.id,
        styleLabel: latest.style_label || latest.style || "",
        intensityLabel: latest.intensity_label || "",
        llmProvider: latest.llm_provider || "",
        llmModel: latest.llm_model || "",
      });
      return;
    }
  }
  const exResp = await apiFetch("/api/example/jugnu");
  if (exResp.ok) {
    const ex = await exResp.json();
    if (ex.video_url) {
      setPreviewVideo({ url: ex.video_url, format: "portrait", title: "Jugnu AI example" });
    }
  }
}

function refreshHealthBanner() {
  if (!state.health.llm && !getLLMSettings().api_key) {
    els.healthText.textContent = "The planner needs an AI key. Add GEMINI_API_KEY to .env or save your own key in Settings.";
    els.healthBanner.hidden = false;
  } else if (!state.health.voice_model) {
    els.healthText.textContent = "The Kokoro voice model is missing. Run scripts/download_models.ps1 and restart.";
    els.healthBanner.hidden = false;
  } else {
    els.healthBanner.hidden = true;
  }
}

async function boot() {
  renderLegend(els.stripLegend);

  const [healthResp] = await Promise.all([
    apiFetch("/api/health"),
    loadBrands(),
    loadVoices(),
    loadStyles(),
    loadIntensities(),
  ]);

  if (healthResp.ok) {
    state.health = await healthResp.json();
    els.passcodeBtn.hidden = !state.health.passcode_required;
    refreshHealthBanner();
  }

  await loadInitialPreview();
  refreshStrip();
  refreshEditor();
  navigate(window.location.pathname, false);
}

boot();
