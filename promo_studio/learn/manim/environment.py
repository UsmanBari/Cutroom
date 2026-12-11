"""LaTeX environment detection + crisp KaTeX fallback renderer for Manim math2d."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent.parent.parent
KATEX_SCRIPT = Path(__file__).resolve().parent / "_render_katex.mjs"
_WARNED = False


def tex_install_instructions() -> str:
    sys_name = platform.system().lower()
    if sys_name == "windows":
        return (
            "Install MiKTeX on Windows: `winget install MiKTeX.MiKTeX` "
            "(then ensure pdflatex.exe is on PATH and restart your shell)."
        )
    if sys_name == "darwin":
        return "Install MacTeX / BasicTeX: `brew install --cask mactex-no-gui` (or `basictex`)."
    return "Install TeX Live on Linux: `sudo apt-get install -y texlive-latex-base texlive-latex-extra dvipng dvisvgm`."


def check_latex(log: Callable[[str], None] = print, warn_once: bool = True) -> dict[str, object]:
    """Check whether latex or pdflatex is on PATH; return status + install hint."""
    global _WARNED
    latex_bin = shutil.which("latex")
    pdflatex_bin = shutil.which("pdflatex")
    has_tex = bool(latex_bin or pdflatex_bin)
    hint = tex_install_instructions()
    if not has_tex and (not warn_once or not _WARNED):
        _WARNED = True
        log(
            "[warn] LaTeX (`latex` / `pdflatex`) was not found on PATH; "
            f"falling back to local KaTeX MathTex renderer. {hint}"
        )
    return {
        "has_latex": has_tex,
        "latex": latex_bin,
        "pdflatex": pdflatex_bin,
        "mode": "latex" if has_tex else "katex_fallback",
        "install_hint": hint,
    }


def katex_asset_key(latex: str, color: str = "#F4F7FA", display: bool = True) -> str:
    payload = json.dumps({"v": 2, "latex": latex, "color": color, "display": display}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _crop_transparent_png(path: Path, pad: int = 2) -> None:
    try:
        from PIL import Image

        with Image.open(path) as im:
            rgba = im.convert("RGBA")
            bbox = rgba.getbbox()
            if bbox:
                x0 = max(0, bbox[0] - pad)
                y0 = max(0, bbox[1] - pad)
                x1 = min(rgba.width, bbox[2] + pad)
                y1 = min(rgba.height, bbox[3] + pad)
                rgba.crop((x0, y0, x1, y1)).save(path)
    except Exception:
        pass


def render_katex_batch(
    items: list[tuple[str, str, bool]],
    cache_dir: Path,
    log: Callable[[str], None] = print,
) -> dict[str, str]:
    """Render `(latex, color, display)` tuples to cached transparent PNGs via local KaTeX+Chrome.

    Returns mapping `{cache_key: absolute_png_path}`.
    """
    kdir = cache_dir / "katex_cache"
    kdir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, str] = {}
    jobs = []
    seen = set()
    for latex, color, display in items:
        key = katex_asset_key(latex, color, display)
        out = kdir / f"{key}.png"
        mapping[key] = str(out.resolve())
        if not out.exists() and key not in seen:
            seen.add(key)
            jobs.append({"latex": latex, "color": color, "display": display, "out": str(out.resolve())})

    if jobs:
        jobs_file = kdir / f"_batch_{os.getpid()}.json"
        jobs_file.write_text(json.dumps(jobs), encoding="utf-8")
        try:
            proc = subprocess.run(
                ["node", str(KATEX_SCRIPT), str(jobs_file)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout).strip()
                raise RuntimeError(f"KaTeX fallback renderer failed: {err}")
            for j in jobs:
                _crop_transparent_png(Path(j["out"]), pad=2)
            log(f"[math2d] rendered {len(jobs)} KaTeX formula asset(s)")
        finally:
            if jobs_file.exists():
                jobs_file.unlink()
    return mapping
