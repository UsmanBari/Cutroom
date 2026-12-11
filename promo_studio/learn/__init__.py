"""Cutroom Learn runtime bundler, asset packaging, and template helpers."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

LEARN_DIR = Path(__file__).resolve().parent
ROOT = LEARN_DIR.parent.parent
NODE_MODULES = ROOT / "node_modules"
TEMPLATES_DIR = LEARN_DIR / "templates"
RUNTIME_DIR = LEARN_DIR / "runtime"
BUILD_SCRIPT = LEARN_DIR / "build.mjs"


def bundle_hash(template_id: str) -> str:
    paths = [BUILD_SCRIPT] + sorted(RUNTIME_DIR.glob("*.js"))
    if template_id != "_core":
        tpl = TEMPLATES_DIR / f"{template_id}.js"
        if not tpl.exists():
            raise FileNotFoundError(f"Learn template not found: {tpl}")
        paths.append(tpl)
    h = hashlib.sha256()
    for p in paths:
        h.update(p.name.encode("utf-8"))
        h.update(p.read_bytes())
    return h.hexdigest()[:12]


def ensure_learn_bundle(template_id: str, cache_dir: Path, out_js: Path, log=print) -> Path:
    """Bundle template + runtime + three/rapier/katex into an offline IIFE, cached by content hash."""
    tpl_arg = "_core" if template_id == "_core" else str(TEMPLATES_DIR / f"{template_id}.js")
    digest = bundle_hash(template_id)
    cached_dir = cache_dir / "learn"
    cached_dir.mkdir(parents=True, exist_ok=True)
    cached = cached_dir / f"{template_id}_{digest}.js"
    if not cached.exists():
        log(f"[learn] bundling {template_id} ({digest})")
        cmd = ["node", str(BUILD_SCRIPT), tpl_arg, str(cached)]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if proc.returncode != 0 or not cached.exists():
            raise RuntimeError(f"Learn esbuild failed:\n{proc.stderr or proc.stdout}")
    out_js.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(cached, out_js)
    return out_js


def copy_katex(proj_katex_dir: Path) -> None:
    """Copy local KaTeX CSS and fonts into the HyperFrames project (zero CDN calls)."""
    src_dist = NODE_MODULES / "katex" / "dist"
    css = src_dist / "katex.min.css"
    fonts_src = src_dist / "fonts"
    if not css.exists():
        raise FileNotFoundError(f"KaTeX dist missing at {css}. Run npm install.")
    proj_katex_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(css, proj_katex_dir / "katex.min.css")
    if fonts_src.exists():
        fonts_dst = proj_katex_dir / "fonts"
        if fonts_dst.exists():
            shutil.rmtree(fonts_dst)
        shutil.copytree(fonts_src, fonts_dst)
