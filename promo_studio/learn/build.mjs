// Esbuild bundler for Cutroom Learn 3D scenes & KaTeX equation cards.
// Usage: node build.mjs <template_js> <out_js> [entry_mode]
// Produces one deterministic offline IIFE bundle resolving deps from repo node_modules.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..", "..");

const [, , tplPathArg, outPathArg, runnerFlag] = process.argv;
if (!tplPathArg || !outPathArg) {
  console.error("Usage: node build.mjs <template_js> <out_js>");
  process.exit(1);
}

const tplAbs = path.resolve(tplPathArg).replace(/\\/g, "/");
const rtAbs = path.resolve(__dirname, "runtime", "index.js").replace(/\\/g, "/");
const outAbs = path.resolve(outPathArg);
fs.mkdirSync(path.dirname(outAbs), { recursive: true });

// Virtual entry exposes template + runtime helpers + katex/THREE/RAPIER on window.CutroomLearn
const entrySource = `
import * as THREE from "three";
import RAPIER from "@dimforge/rapier3d-compat";
import katex from "katex";
import { gsap } from "gsap";
import * as runtime from ${JSON.stringify(rtAbs)};
import template from ${JSON.stringify(tplAbs)};

window.CutroomLearn = window.CutroomLearn || { runtime, templates: {}, katex, THREE, RAPIER, gsap };
window.CutroomLearn.runtime = runtime;
window.CutroomLearn.katex = katex;
window.CutroomLearn.THREE = THREE;
window.CutroomLearn.RAPIER = RAPIER;
if (template && template.id) {
  window.CutroomLearn.templates[template.id] = template;
}
export { template, runtime, katex, THREE, RAPIER, gsap };
`;

await esbuild.build({
  stdin: {
    contents: entrySource,
    resolveDir: repoRoot,
    sourcefile: "learn_entry.js",
    loader: "js",
  },
  bundle: true,
  format: "iife",
  platform: "browser",
  target: ["chrome120"],
  minify: runnerFlag === "--minify",
  nodePaths: [path.join(repoRoot, "node_modules")],
  outfile: outAbs,
  logLevel: "silent",
});
