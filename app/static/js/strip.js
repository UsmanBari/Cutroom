const MIN_DUR = {
  hook: 2.4,
  pain: 4.2,
  stat: 3.6,
  brand: 2.6,
  manim: 5.0,
  math2d: 6.0,
  screen: 4.6,
  features: 4.6,
  chart: 4.8,
  kinetic: 2.3,
  ui: 5.2,
  chaos: 4.2,
  statement: 3.2,
  sim3d: 6.0,
  eqcard: 4.2,
  split: 6.5,
  cta: 4.2,
};

const SCENE_LABELS = {
  hook: "Hook",
  pain: "Pain",
  stat: "Stat",
  brand: "Brand",
  manim: "Manim",
  math2d: "Math 2D",
  screen: "Screen",
  features: "Features",
  chart: "Chart",
  kinetic: "Kinetic",
  ui: "UI",
  chaos: "Chaos",
  statement: "Statement",
  sim3d: "Sim 3D",
  eqcard: "Equation",
  split: "Split 3D",
  cta: "CTA",
};

const SCENE_COLORS = {
  hook: "#3D5AFE",
  pain: "#C2410C",
  stat: "#0E7490",
  brand: "#16202C",
  manim: "#6D28D9",
  math2d: "#5B21B6",
  screen: "#2F855A",
  features: "#B7791F",
  chart: "#2B6CB0",
  kinetic: "#0F766E",
  ui: "#1D4ED8",
  chaos: "#B45309",
  statement: "#334155",
  sim3d: "#0369A1",
  eqcard: "#4338CA",
  split: "#0F766E",
  cta: "#BE185D",
};

export function estimateSceneTimings(scenes = []) {
  let t = 0;
  return scenes.map((sc, idx) => {
    const words = (sc.narration || "").trim() ? sc.narration.trim().split(/\s+/).length : 0;
    const vo = words / 2.6;
    const lead = idx === 0 ? 0.12 : 0.28;
    const gap = 0.42;
    const minDur = MIN_DUR[sc.type] || 3.5;
    let dur = Math.max(minDur, Number(sc.min_duration || 0), words ? lead + vo + gap : minDur);
    if (sc.type === "cta") dur += 1.3;
    const entry = { index: idx, t0: t, dur, words, vo };
    t += dur;
    return entry;
  });
}

export function estimateVoiceSeconds(scenes = []) {
  const timings = estimateSceneTimings(scenes);
  const total = timings.reduce((acc, s) => acc + s.dur, 0);
  const voWords = scenes.reduce((acc, s) => acc + ((s.narration || "").trim() ? s.narration.trim().split(/\s+/).length : 0), 0);
  const voOnly = voWords / 2.6 + 0.7 * scenes.length;
  return { total, voSeconds: Math.round(voOnly), timings };
}

export function formatTimecode(sec) {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function formatTemplateSummary(templateId, params = {}) {
  if (!templateId) return "";
  if (templateId === "tower_com") {
    const d = params.d_max ?? 0.3;
    return `tower_com · d up to ${Number(d).toFixed(2)}`;
  }
  if (templateId === "loss_surface_ball") {
    const eta = params.eta ?? 0.35;
    return `loss_surface_ball · eta ${eta}`;
  }
  if (templateId === "bridge_load") {
    return `bridge_load · load ${params.load_mass ?? 2.4}t`;
  }
  if (templateId === "classifier_boundary") {
    return `classifier_boundary · ${params.n_points ?? 24} pts`;
  }
  if (templateId === "embedding_space") {
    return `embedding_space · ${params.word_a || "king"} - ${params.word_b || "man"} + ${params.word_c || "woman"}`;
  }
  if (params.matrix) {
    return `${templateId} · [[${params.matrix[0].join(",")}],[${params.matrix[1].join(",")}]]`;
  }
  const pairs = Object.entries(params)
    .filter(([, v]) => v !== null && typeof v !== "object")
    .slice(0, 2)
    .map(([k, v]) => `${k} ${v}`);
  return pairs.length ? `${templateId} · ${pairs.join(", ")}` : templateId;
}

function scenePreviewText(sc) {
  switch (sc.type) {
    case "hook":
      return (sc.lines || []).join(" ");
    case "pain":
      return sc.title || (sc.items || []).join(", ");
    case "stat":
      return `${sc.prefix || ""}${sc.value ?? ""}${sc.suffix || ""} ${sc.label || ""}`.trim();
    case "brand":
      return `${sc.pre || ""} ${sc.tagline || ""}`.trim();
    case "manim":
      return sc.title || (sc.steps || []).join(" - ") || sc.brief || "";
    case "math2d":
      return formatTemplateSummary(sc.template, sc.params || {});
    case "sim3d":
      return formatTemplateSummary(sc.template, sc.params || {});
    case "split":
      return sc.sim ? formatTemplateSummary(sc.sim.template, sc.sim.params || {}) : "Split 3D";
    case "eqcard":
      return sc.title || sc.latex || "";
    case "kinetic":
      return sc.text || "";
    case "statement":
      return sc.text || "";
    case "ui":
      return sc.title || `${(sc.components || []).length} UI cards`;
    case "chaos":
      return sc.title || (sc.labels || []).slice(0, 3).join(", ");
    case "screen":
      return sc.headline || sc.callout || sc.asset || "";
    case "features":
      return sc.title || (sc.items || []).map((i) => i.title).join(", ");
    case "chart":
      return sc.headline || (sc.labels || []).join(", ");
    case "cta":
      return sc.headline || sc.button || sc.url || "";
    default:
      return sc.narration || "";
  }
}

export function renderLegend(container) {
  container.replaceChildren();
  for (const [type, label] of Object.entries(SCENE_LABELS)) {
    const item = document.createElement("span");
    item.className = "legend-item";
    const dot = document.createElement("span");
    dot.className = "legend-dot";
    dot.style.backgroundColor = SCENE_COLORS[type];
    const txt = document.createElement("span");
    txt.textContent = label;
    item.append(dot, txt);
    container.appendChild(item);
  }
}

export function renderStrip({
  trackEl,
  rulerEl,
  totalEl,
  statusEl,
  playheadEl,
  playheadLabelEl,
  storyboard,
  selectedIndex,
  mode = "idle",
  progress = 0,
  stageLabel = "",
  queuePosition = 0,
  reveal = false,
  targetDuration = 45,
  onSelect,
  onOpenEditor,
}) {
  trackEl.replaceChildren();
  rulerEl.replaceChildren();

  if (mode === "planning") {
    totalEl.textContent = formatTimecode(targetDuration);
    statusEl.textContent = queuePosition > 0 ? `Waiting in queue (position ${queuePosition})` : "Planning storyboard";
    statusEl.classList.add("is-live");

    const count = 7;
    for (let i = 0; i < count; i++) {
      const placeholder = document.createElement("div");
      placeholder.className = "strip-block is-empty";
      placeholder.style.flexGrow = "1";
      const lbl = document.createElement("span");
      lbl.className = "block-type";
      lbl.textContent = `Scene ${i + 1}`;
      placeholder.appendChild(lbl);
      trackEl.appendChild(placeholder);
    }

    drawRuler(rulerEl, targetDuration);
    playheadEl.className = "playhead is-sweeping";
    playheadLabelEl.textContent = "Planning";
    return;
  }

  const scenes = storyboard?.scenes || [];
  if (!scenes.length) {
    totalEl.textContent = "00:00";
    statusEl.textContent = "";
    statusEl.classList.remove("is-live");
    playheadEl.className = "playhead";
    playheadLabelEl.textContent = "";
    const empty = document.createElement("div");
    empty.className = "strip-block is-empty";
    empty.style.flexGrow = "1";
    const p = document.createElement("span");
    p.className = "block-preview";
    p.textContent = "Plan a video or open the Jugnu example plan to populate the storyboard strip.";
    empty.appendChild(p);
    trackEl.appendChild(empty);
    return;
  }

  const timings = estimateSceneTimings(scenes);
  const total = timings.reduce((acc, s) => acc + s.dur, 0);
  totalEl.textContent = formatTimecode(total);
  drawRuler(rulerEl, total);

  const buttons = [];
  scenes.forEach((sc, i) => {
    const t = timings[i];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "strip-block";
    btn.dataset.type = sc.type;
    btn.dataset.index = String(i);
    btn.style.flexGrow = t.dur.toFixed(2);
    btn.setAttribute("aria-label", `Scene ${i + 1}: ${SCENE_LABELS[sc.type] || sc.type}, ${t.dur.toFixed(1)} seconds`);

    if (i === selectedIndex) {
      btn.classList.add("is-selected");
      btn.setAttribute("aria-current", "true");
    }
    if (reveal) {
      btn.classList.add("is-revealing");
      const delay = scenes.length > 1 ? Math.round((i / (scenes.length - 1)) * 340) : 0;
      btn.style.setProperty("--reveal-delay", `${delay}ms`);
    }
    if (mode === "rendering") {
      const midFrac = (t.t0 + t.dur * 0.5) / Math.max(0.1, total);
      if (midFrac <= progress) {
        btn.classList.add("is-passed");
      }
    }

    const typeSpan = document.createElement("span");
    typeSpan.className = "block-type";
    typeSpan.textContent = SCENE_LABELS[sc.type] || sc.type;

    const previewSpan = document.createElement("span");
    previewSpan.className = "block-preview";
    previewSpan.textContent = scenePreviewText(sc);

    const durSpan = document.createElement("span");
    durSpan.className = "block-dur";
    durSpan.textContent = `${t.dur.toFixed(1)} s`;

    btn.append(typeSpan, previewSpan, durSpan);

    btn.addEventListener("click", () => {
      if (onSelect) onSelect(i, t.t0);
    });

    btn.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowRight" || ev.key === "ArrowDown") {
        ev.preventDefault();
        const next = buttons[Math.min(buttons.length - 1, i + 1)];
        if (next) next.focus();
      } else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const prev = buttons[Math.max(0, i - 1)];
        if (prev) prev.focus();
      } else if (ev.key === "Home") {
        ev.preventDefault();
        if (buttons[0]) buttons[0].focus();
      } else if (ev.key === "End") {
        ev.preventDefault();
        if (buttons[buttons.length - 1]) buttons[buttons.length - 1].focus();
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        if (onOpenEditor) onOpenEditor(i, t.t0);
      }
    });

    buttons.push(btn);
    trackEl.appendChild(btn);
  });

  if (mode === "rendering") {
    const pct = Math.max(0, Math.min(1, progress)) * 100;
    playheadEl.className = pct > 55 ? "playhead is-visible is-right" : "playhead is-visible";
    playheadEl.style.left = `${pct.toFixed(2)}%`;
    const qText = queuePosition > 0 ? `Queue position ${queuePosition}` : stageLabel;
    playheadLabelEl.textContent = qText;
    statusEl.textContent = qText;
    statusEl.classList.add("is-live");
  } else if (mode === "scrubber") {
    const pct = Math.max(0, Math.min(1, progress)) * 100;
    playheadEl.className = "playhead is-visible";
    playheadEl.style.left = `${pct.toFixed(2)}%`;
    playheadLabelEl.textContent = "";
    statusEl.textContent = "";
    statusEl.classList.remove("is-live");
  } else {
    playheadEl.className = "playhead";
    playheadEl.style.left = "0%";
    playheadLabelEl.textContent = "";
    statusEl.textContent = "";
    statusEl.classList.remove("is-live");
  }
}

function drawRuler(rulerEl, totalSeconds) {
  const total = Math.max(1, Math.ceil(totalSeconds));
  for (let s = 0; s <= total; s++) {
    const pct = (s / totalSeconds) * 100;
    if (pct > 100) continue;
    const isMajor = s % 5 === 0 || s === total;
    const tick = document.createElement("span");
    tick.className = isMajor ? "ruler-tick major" : "ruler-tick";
    tick.style.left = `${pct.toFixed(2)}%`;
    rulerEl.appendChild(tick);

    if (s % 5 === 0) {
      const label = document.createElement("span");
      label.className = s === 0 ? "ruler-label start" : pct > 94 ? "ruler-label end" : "ruler-label";
      label.style.left = `${pct.toFixed(2)}%`;
      label.textContent = formatTimecode(s);
      rulerEl.appendChild(label);
    }
  }
}
