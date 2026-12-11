import { apiFetch, getLLMSettings, llmHeaders, pollJob, readError, setPasscode, setPasscodeRequester } from "./api.js";
import { initBrands } from "./brands.js";
import { renderEditor } from "./editor.js";
import { initLibrary } from "./library.js";
import { initSettings } from "./settings.js";
import { estimateSceneTimings, renderLegend, renderStrip } from "./strip.js";
import { initTemplatesGallery } from "./templates_gallery.js";

const state = {
  brands: [],
  voices: [],
  styles: [],
  learnTemplates: [],
  health: { ok: true, llm: null, voice_model: true, passcode_required: false },
  mode: "ad", // ad | lesson
  level: "beginner",
  brandId: "jugnu",
  duration: 45,
  format: "portrait",
  safeZone: "social",
  style: "clear",
  intensities: [],
  intensity: "standard",
  fps: "auto",
  voice: "blend_spark",
  lastPlanLLM: { provider: "", model: "" },
  lessonCheckLog: null,
  lessonPlannedDuration: 0,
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
    "/templates": document.getElementById("view-templates"),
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
  heroTitle: document.getElementById("hero-title"),
  adFields: document.getElementById("ad-fields"),
  lessonFields: document.getElementById("lesson-fields"),
  styleField: document.getElementById("style-field"),
  lessonTopic: document.getElementById("lesson-topic"),
  lessonNotes: document.getElementById("lesson-notes"),
  loadLessonExample: document.getElementById("load-lesson-example"),
  accuracyPanel: document.getElementById("accuracy-panel"),
  accuracyList: document.getElementById("accuracy-list"),
  verifyLessonBtn: document.getElementById("verify-lesson-btn"),
  brandSelect: document.getElementById("brand-select"),
  lessonLookSeg: document.getElementById("lesson-look-seg"),
  contentInput: document.getElementById("content-input"),
  voiceSelect: document.getElementById("voice-select"),
  voicePreviewBtn: document.getElementById("voice-preview-btn"),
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

function lessonHasFailedChecks() {
  if (state.mode !== "lesson" || !state.lessonCheckLog) return false;
  return !state.lessonCheckLog.ok && (state.lessonCheckLog.problems || []).length > 0;
}

function renderAccuracyPanel() {
  if (!els.accuracyPanel || !els.accuracyList) return;
  const show = state.mode === "lesson" && Boolean(state.storyboard);
  els.accuracyPanel.hidden = !show;
  if (!show) return;

  els.accuracyList.replaceChildren();
  const log = state.lessonCheckLog;
  if (!log) {
    const li = document.createElement("li");
    li.className = "acc-item";
    li.innerHTML = `<span class="acc-badge is-unchecked">unchecked</span><span>Click Re-verify to audit math & template truth</span>`;
    els.accuracyList.appendChild(li);
    return;
  }

  const rows = [];
  for (const p of log.problems || []) {
    rows.push({ kind: "failed", text: p });
  }
  for (const k of log.katex_checks || []) {
    if (k.ok) rows.push({ kind: "traced", text: `KaTeX: ${k.latex}` });
  }
  for (const s of log.sympy_checks || []) {
    if (s.checked && s.ok) rows.push({ kind: "traced", text: `SymPy: ${s.step}` });
    else if (!s.checked) rows.push({ kind: "unchecked", text: `SymPy (${s.note || "unchecked"}): ${s.step}` });
  }
  for (const t of log.precompute_traces || []) {
    if (t.events_fired) rows.push({ kind: "traced", text: `${t.template} events: ${t.events_fired.join(", ")}` });
    else if (t.summary) rows.push({ kind: "traced", text: `${t.template} computed` });
  }
  for (const n of log.number_trace || []) {
    if (n.status === "traced") rows.push({ kind: "traced", text: `${n.raw} <- ${n.source}` });
  }

  for (const r of rows.slice(0, 14)) {
    const li = document.createElement("li");
    li.className = "acc-item";
    const badge = document.createElement("span");
    badge.className = `acc-badge is-${r.kind}`;
    badge.textContent = r.kind;
    const txt = document.createElement("span");
    txt.textContent = r.text;
    li.append(badge, txt);
    els.accuracyList.appendChild(li);
  }
}

async function verifyCurrentLesson() {
  if (!state.storyboard || state.mode !== "lesson") return true;
  if (els.verifyLessonBtn) els.verifyLessonBtn.disabled = true;
  try {
    const resp = await apiFetch("/api/lesson/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        brand_id: state.brandId,
        topic: els.lessonTopic.value.trim() || state.storyboard.title || "",
        notes: els.lessonNotes.value.trim(),
        duration: state.lessonPlannedDuration || Math.max(18, Math.min(60, Math.round((state.storyboard.scenes || []).length * 6.5))),
        storyboard: state.storyboard,
      }),
    });
    if (resp.ok) {
      const data = await resp.json();
      state.lessonCheckLog = data.check_log;
      renderAccuracyPanel();
      els.makeVideoBtn.disabled = !state.storyboard || state.stripMode === "planning" || state.stripMode === "rendering" || lessonHasFailedChecks();
      return Boolean(data.ok);
    }
  } finally {
    if (els.verifyLessonBtn) els.verifyLessonBtn.disabled = false;
  }
  return false;
}

if (els.verifyLessonBtn) {
  els.verifyLessonBtn.addEventListener("click", verifyCurrentLesson);
}

function refreshEditor({ focusFirst = false } = {}) {
  els.makeVideoBtn.disabled = !state.storyboard || state.stripMode === "planning" || state.stripMode === "rendering" || lessonHasFailedChecks();
  renderAccuracyPanel();
  renderEditor({
    container: els.editorBody,
    titleEl: els.editorTitle,
    voiceMeterEl: els.voiceMeter,
    storyboard: state.storyboard,
    sceneIndex: state.selectedScene,
    brand: activeBrand(),
    targetDuration: state.duration,
    learnTemplates: state.learnTemplates,
    focusFirst,
    onMutate: () => refreshStrip(),
    onVerifyLesson: verifyCurrentLesson,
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

function setMode(nextMode) {
  state.mode = nextMode === "lesson" ? "lesson" : "ad";
  setSegmentActive("mode", state.mode);
  const isLesson = state.mode === "lesson";
  if (els.adFields) els.adFields.hidden = isLesson;
  if (els.lessonFields) els.lessonFields.hidden = !isLesson;
  if (els.styleField) els.styleField.hidden = isLesson;
  if (els.heroTitle) {
    els.heroTitle.textContent = isLesson
      ? "Turn a topic into a verified teaching short."
      : "Turn product notes into a short ad.";
  }
  if (els.planBtn) {
    els.planBtn.textContent = isLesson ? "Plan lesson" : "Plan video";
  }
  if (isLesson) {
    const preferred = state.brands.some((b) => b.id === "gradml") ? "gradml" : (state.brands.some((b) => b.id === "prism") ? "prism" : "kaelybr");
    if (state.brandId === "jugnu" && state.brands.some((b) => b.id === preferred)) {
      state.brandId = preferred;
      els.brandSelect.value = preferred;
      const b = activeBrand();
      if (b?.voice) {
        state.voice = b.voice;
        els.voiceSelect.value = b.voice;
      }
    }
    syncLessonLookSeg();
    if (state.intensity === "standard") {
      state.intensity = "cinematic";
      updateIntensitySelection();
    }
  }
  renderAccuracyPanel();
  els.makeVideoBtn.disabled = !state.storyboard || state.stripMode === "planning" || state.stripMode === "rendering" || lessonHasFailedChecks();
}

document.querySelectorAll(".seg-btn[data-mode]").forEach((btn) => {
  btn.addEventListener("click", () => setMode(btn.dataset.mode));
});

document.querySelectorAll(".seg-btn[data-level]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.level = btn.dataset.level;
    setSegmentActive("level", state.level);
  });
});

if (els.loadLessonExample) {
  els.loadLessonExample.addEventListener("click", async () => {
    setMode("lesson");
    els.lessonTopic.value = "When does a leaning tower fall?";
    els.lessonNotes.value = "Overhanging stacked blocks tilt when the centre of mass x-bar crosses the base edge at 0.5.";
    const tpl = state.learnTemplates.find((t) => t.id === "tower_com");
    if (tpl) {
      const snippet = tpl.example_storyboard || (tpl.examples && tpl.examples[0]?.scene);
      state.storyboard = {
        title: "When does a leaning tower fall?",
        format: "portrait",
        style: "clear",
        intensity: "cinematic",
        fps: 30,
        captions: true,
        chapter_hud: true,
        rail: ["LEAN", "SAFE", "FALL"],
        scenes: [
          {
            ...(snippet || { type: "sim3d", template: "tower_com", params: { n_blocks: 6, d_max: 0.30 } }),
            chapter: "tipping edge",
            hook_text: "When does a leaning tower fall?",
            narration: "Slide 6 blocks outward by 0.30 until average balance point x-bar crosses 0.5 and it falls.",
            min_duration: 8.2,
          },
          {
            type: "sim3d",
            template: "tower_com",
            chapter: "safe overhang",
            overlay_label: "// supported stack",
            overlay_latex: "\\bar{x} = 0.35 \\le 0.50",
            params: { n_blocks: 6, d_max: 0.14, slide_start: 0.25, slide_end: 3.4, release_at: 3.8 },
            camera: "orbit_slow",
            narration: "Keep the overhang step at 0.14 so x-bar stops at 0.35 inside the 0.5 base edge, and the tower stands firm.",
            min_duration: 7.0,
          },
          {
            type: "statement",
            chapter: "takeaway",
            text: "A tower stands while [$\\bar{x}$] stays above the base",
            highlight: "$\\bar{x}$",
            sub: "Once $\\bar{x} > 0.5$, gravity tips the stack.",
            narration: "A tower stays standing only while x-bar sits above its support base.",
            min_duration: 3.2,
          },
        ],
      };
      state.selectedScene = 0;
      state.lessonPlannedDuration = 0;
      state.stripMode = "idle";
      await verifyCurrentLesson();
      refreshStrip({ reveal: true });
      refreshEditor();
    }
  });
}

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

let previewAudio = null;
if (els.voicePreviewBtn) {
  els.voicePreviewBtn.addEventListener("click", async () => {
    const orig = els.voicePreviewBtn.textContent;
    els.voicePreviewBtn.disabled = true;
    els.voicePreviewBtn.textContent = "Playing…";
    try {
      const sampleText = state.mode === "lesson"
        ? "Watch how the balance point shifts right up to the edge—and then gravity takes over!"
        : "Turn rough product notes into a crisp, scroll-stopping studio video in seconds.";
      const resp = await apiFetch("/api/tts-preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: sampleText, voice: state.voice, speed: 1.12 }),
      });
      if (resp.ok) {
        const blob = await resp.blob();
        const url = URL.createObjectURL(blob);
        if (previewAudio) previewAudio.pause();
        previewAudio = new Audio(url);
        previewAudio.onended = () => {
          URL.revokeObjectURL(url);
          els.voicePreviewBtn.textContent = orig;
          els.voicePreviewBtn.disabled = false;
        };
        await previewAudio.play();
        return;
      }
    } catch {}
    els.voicePreviewBtn.textContent = orig;
    els.voicePreviewBtn.disabled = false;
  });
}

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

  const isLesson = state.mode === "lesson";
  const content = isLesson ? els.lessonTopic.value.trim() : els.contentInput.value.trim();
  if (!content) {
    els.planError.textContent = isLesson
      ? "Enter a teaching topic above before planning."
      : "Paste some product notes above before planning.";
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
  state.lessonCheckLog = null;
  els.planBtn.disabled = true;
  refreshStrip();
  refreshEditor();

  const endpoint = isLesson ? "/api/plan-lesson" : "/api/plan";
  const payload = isLesson
    ? {
        brand_id: state.brandId,
        topic: content,
        notes: els.lessonNotes.value.trim(),
        level: state.level,
        duration: state.duration,
        format: state.format,
        intensity: state.intensity,
        voice: state.voice,
      }
    : {
        brand_id: state.brandId,
        content,
        duration: state.duration,
        format: state.format,
        style: state.style,
        intensity: state.intensity,
        voice: state.voice,
      };

  const resp = await apiFetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...llmHeaders() },
    body: JSON.stringify(payload),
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
    state.stageLabel = job.stage_label || "";
    if (job.state === "done" && job.storyboard) {
      state.storyboard = job.storyboard;
      state.lessonCheckLog = job.check_log || null;
      state.lessonPlannedDuration = isLesson ? state.duration : 0;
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

  if (lessonHasFailedChecks()) {
    els.renderError.textContent = "Fix failed accuracy checks before rendering.";
    els.renderError.hidden = false;
    return;
  }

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
      mode: state.mode,
      topic: state.mode === "lesson" ? (els.lessonTopic.value.trim() || state.storyboard.title || "") : "",
      level: state.mode === "lesson" ? state.level : "",
      check_log: state.mode === "lesson" ? state.lessonCheckLog : null,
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
    if (detail.meta.mode === "lesson") {
      setMode("lesson");
      if (els.lessonTopic) els.lessonTopic.value = detail.meta.topic || detail.meta.title || "";
      state.lessonCheckLog = detail.meta.check_log || null;
    } else {
      setMode("ad");
    }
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

const templatesCtrl = initTemplatesGallery({
  onUseTemplate: async (tpl, starterSb) => {
    setMode("lesson");
    if (els.lessonTopic) els.lessonTopic.value = tpl.title || tpl.id;
    state.storyboard = starterSb;
    state.lessonPlannedDuration = 0;
    state.selectedScene = 1;
    state.stripMode = "idle";
    navigate("/");
    await verifyCurrentLesson();
    refreshStrip({ reveal: true });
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
  const clean = path === "/brands" || path === "/library" || path === "/settings" || path === "/templates" ? path : "/";
  if (push && window.location.pathname !== clean) {
    window.history.pushState({}, "", clean);
  }
  for (const [route, section] of Object.entries(els.views)) {
    section.hidden = route !== clean;
  }
  els.navLinks.forEach((a) => {
    a.classList.toggle("is-current", a.dataset.nav === clean);
  });
  if (clean === "/templates") {
    templatesCtrl.refresh();
  } else if (clean === "/library") {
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

function syncLessonLookSeg() {
  if (!els.lessonLookSeg) return;
  els.lessonLookSeg.querySelectorAll(".seg-btn").forEach((btn) => {
    const on = btn.dataset.look === state.brandId;
    btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

function buildLessonLookSeg() {
  if (!els.lessonLookSeg) return;
  els.lessonLookSeg.replaceChildren();
  const order = [
    { id: "gradml", label: "Graduate-ML Dark" },
    { id: "prism", label: "Prism Daylight" },
    { id: "aurora", label: "Aurora Pop" },
    { id: "sunset", label: "Solar Studio" },
    { id: "jugnu", label: "Clean Blue" },
    { id: "kaelybr", label: "Midnight Tech" },
  ];
  const items = [];
  for (const o of order) {
    const b = state.brands.find((x) => x.id === o.id);
    if (b) {
      items.push({ brand: b, label: o.label });
    }
  }
  if (!items.length) {
    for (const b of state.brands) items.push({ brand: b, label: b.name });
  }
  for (const { brand, label } of items) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "seg-btn";
    btn.dataset.look = brand.id;
    const sw = document.createElement("span");
    sw.className = "look-swatch";
    const bg = brand.colors?.bg || "#FFFDF7";
    const acc = brand.colors?.accent || brand.colors?.primary || "#2563EB";
    sw.style.background = `linear-gradient(135deg, ${bg} 48%, ${acc} 52%)`;
    btn.append(sw, document.createTextNode(label));
    btn.addEventListener("click", () => {
      state.brandId = brand.id;
      els.brandSelect.value = brand.id;
      if (brand.voice) {
        state.voice = brand.voice;
        els.voiceSelect.value = brand.voice;
        if (state.storyboard) state.storyboard.voice = state.voice;
      }
      syncLessonLookSeg();
    });
    els.lessonLookSeg.appendChild(btn);
  }
  syncLessonLookSeg();
}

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
  const active = activeBrand();
  if (active?.voice) {
    state.voice = active.voice;
  }
  buildLessonLookSeg();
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

async function loadLearnTemplates() {
  const resp = await apiFetch("/api/learn/templates");
  if (!resp.ok) return;
  state.learnTemplates = await resp.json();
}

async function boot() {
  renderLegend(els.stripLegend);

  const [healthResp] = await Promise.all([
    apiFetch("/api/health"),
    loadBrands(),
    loadVoices(),
    loadStyles(),
    loadIntensities(),
    loadLearnTemplates(),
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
