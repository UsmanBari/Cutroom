// Fast Node precompute verifier for sim3d templates (reads events & signals without rendering WebGL).
// Usage: node precompute_audit.mjs <template_js> <params_json> <duration> <fps>
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import * as esbuild from "esbuild";

const [, , tplPath, paramsJson, durArg, fpsArg] = process.argv;
if (!tplPath) {
  console.error("Usage: node precompute_audit.mjs <template_js> <params_json> <duration> <fps>");
  process.exit(2);
}

const repoRoot = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")), "..", "..");
const rtAbs = path.resolve(repoRoot, "promo_studio/learn/runtime/index.js").replace(/\\/g, "/");
const tplAbs = path.resolve(tplPath).replace(/\\/g, "/");
const params = paramsJson ? JSON.parse(paramsJson) : {};
const duration = Number(durArg || 9.0);
const fps = Number(fpsArg || 30);

const entrySource = `
import template from ${JSON.stringify(tplAbs)};
import * as runtime from ${JSON.stringify(rtAbs)};
globalThis.__AUDIT_TARGET = { template, runtime };
`;

const res = await esbuild.build({
  stdin: { contents: entrySource, resolveDir: repoRoot, sourcefile: "audit_entry.js", loader: "js" },
  bundle: true,
  write: false,
  format: "iife",
  platform: "node",
  target: ["node20"],
  nodePaths: [path.join(repoRoot, "node_modules")],
  logLevel: "silent",
});

// Minimal headless Canvas2D + window shim so Three.js & Sprite helpers work in Node with zero DOM/WebGL.
const fakeCtx2d = {
  font: "",
  fillStyle: "",
  strokeStyle: "",
  lineWidth: 1,
  textBaseline: "",
  textAlign: "",
  measureText: (t) => ({ width: String(t || "").length * 22 }),
  beginPath() {},
  roundRect() {},
  fill() {},
  stroke() {},
  fillText() {},
};
globalThis.window = globalThis;
globalThis.document = {
  documentElement: { style: { transform: "" } },
  body: { style: {} },
  createElement(tag) {
    if (tag === "canvas") {
      return { width: 256, height: 64, style: {}, getContext: () => fakeCtx2d };
    }
    return { style: { transform: "" } };
  },
  getElementsByTagName: () => [],
};

const code = res.outputFiles[0].text;
vm.runInThisContext(code);
const { template } = globalThis.__AUDIT_TARGET;

const ctx = {
  width: 1080,
  height: 1920,
  fps,
  duration,
  renderer: { render() {} },
  cameraRig: (template.camera && template.camera[0]) || "orbit_slow",
  band: { subjectTop: 820, subjectBottom: 1520, margin: [72, 72] },
  calm: false,
  checkBand: false,
};

const state = await template.setup(ctx, params);
const steps = 25;
const samples = [];
const signalRanges = {};
const eventsFired = new Set();

for (let i = 0; i <= steps; i++) {
  const t = Number(((i / steps) * duration).toFixed(4));
  const sig = template.frame(t, ctx, state);
  const cleanSig = {};
  for (const [k, v] of Object.entries(sig)) {
    if (k.startsWith("_")) continue;
    cleanSig[k] = v;
    if (typeof v === "number" && Number.isFinite(v)) {
      if (!signalRanges[k]) signalRanges[k] = { min: v, max: v, start: v, end: v };
      else {
        signalRanges[k].min = Math.min(signalRanges[k].min, v);
        signalRanges[k].max = Math.max(signalRanges[k].max, v);
        signalRanges[k].end = v;
      }
    } else if (typeof v === "string") {
      if (!signalRanges[k]) signalRanges[k] = { start: v, end: v, values: [v] };
      else {
        signalRanges[k].end = v;
        if (!signalRanges[k].values.includes(v)) signalRanges[k].values.push(v);
      }
    }
  }
  samples.push({ t, ...cleanSig });
}

// Detect fired events cleanly across templates from authentic precompute state/signals
if (template.id === "tower_com") {
  eventsFired.add("slide_start");
  if ((signalRanges.fallen?.max ?? 0) > 0.5) eventsFired.add("release");
  if ((signalRanges.worst_overhang?.max ?? signalRanges.com_x?.max ?? 0) <= (signalRanges.base_edge?.max ?? 0.5) && (signalRanges.fallen?.max ?? 0) < 0.5) eventsFired.add("balanced");
} else if (template.id === "loss_surface_ball") {
  eventsFired.add("start");
  if ((signalRanges.overshot?.max ?? 0) > 0.5) eventsFired.add("overshoot");
  else eventsFired.add("converged");
} else if (template.id === "bridge_load") {
  eventsFired.add("load_enter");
  eventsFired.add("midspan");
  if ((signalRanges.broken?.max ?? 0) > 0.5) eventsFired.add("break_beam");
} else if (template.id === "classifier_boundary") {
  eventsFired.add("sweep_start");
  eventsFired.add("sweep_end");
  if ((signalRanges.accuracy?.end ?? 0) >= 85) eventsFired.add("best_fit");
} else if (template.id === "embedding_space") {
  eventsFired.add("show_cloud");
  if ((signalRanges.step_stage?.max ?? 0) >= 1) eventsFired.add("subtract");
  if ((signalRanges.step_stage?.max ?? 0) >= 2) eventsFired.add("add_c");
  if ((signalRanges.step_stage?.max ?? 0) >= 3) eventsFired.add("match");
}

console.log(JSON.stringify({
  template: template.id,
  events_fired: Array.from(eventsFired),
  signals: signalRanges,
  final_sample: samples[samples.length - 1],
  checkpoints: [0, 6, 12, 18, 25].map((idx) => samples[Math.min(samples.length - 1, idx)]),
  traj: Array.isArray(state.traj)
    ? state.traj.map((pt) => ({
        step: pt.step,
        x: Number(pt.x.toFixed(4)),
        y: Number(pt.y.toFixed(4)),
        loss: Number(pt.loss.toFixed(4)),
      }))
    : undefined,
}));
